import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event, get_ident
from unittest.mock import Mock

from remote_debugger.hardware import HAT_SIZES
from remote_debugger.hardware.display import LumaDisplay
from remote_debugger.hardware.interfaces import Button as Key, Input
from remote_debugger.ui.controls import Button
from remote_debugger.ui.events import ButtonPress, Command, Direct, FocusGained, Notification
from remote_debugger.ui.loop import UILoop
from remote_debugger.ui.menu import MenuScreen
from remote_debugger.ui.stack import UIManager
from remote_debugger.ui.widget import Container


class FakeInput(Input):
    def __init__(self, *keys):
        self.keys = list(keys)
        self.waiting = Event()
        self.woken = Event()

    def poll(self, *, wait, timeout=None):
        if wait and not self.keys:
            self.waiting.set()
            if not self.woken.wait(2):
                raise AssertionError("No wakeup from worker")
        self.woken.clear()
        ready, self.keys = self.keys, []
        return ready

    def wake(self):
        self.woken.set()


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.device = Mock(size=(128, 128), mode="RGB")
        self.display = LumaDisplay(self.device)

    def test_idle_post_wakes_and_runs_handler_on_owner_thread(self):
        root = Container()
        buttons = FakeInput()
        loop = UILoop(UIManager(self.display, root), buttons)
        address = root.attachment
        seen = []
        root.onEvent = lambda event: seen.append((event.value, get_ident()))

        def post():
            self.assertTrue(buttons.waiting.wait(2))
            loop.post(Direct("status", "ready"), address)

        with ThreadPoolExecutor(max_workers=1) as executor:
            worker = executor.submit(post)
            self.assertTrue(loop.step())
            worker.result()
            with self.assertRaises(RuntimeError):
                executor.submit(loop.ui.press, Key.UP).result()
        self.assertEqual(seen, [("ready", get_ident())])
        self.device.display.assert_called_once()

    def test_fifo_sources_alternate_and_followups_finish_before_next_input(self):
        root = Container()
        buttons = FakeInput(Key.UP, Key.DOWN, Key.LEFT, None)
        loop = UILoop(UIManager(self.display, root), buttons)
        seen = []

        def record(event):
            seen.append(event.key if isinstance(event, ButtonPress) else event.name)
            if isinstance(event, Command):
                loop.ui.sendTo(root, Direct("followup"))
            return True

        root.onEvent = record
        loop.post(Command("command"))
        loop.post(Notification("notification"))
        loop.post(Direct("direct"), root.attachment)
        loop.run()
        self.assertEqual(seen, [Key.UP, "command", "followup", Key.DOWN,
                                "notification", Key.LEFT, "direct"])
        with self.assertRaises(TypeError):
            loop.post(Direct("update"), root)

    def test_covered_status_changes_only_on_return(self):
        label = Button("status", "Old")
        home = MenuScreen("Status", [label])
        ui = UIManager(self.display, home)
        loop = UILoop(ui, FakeInput())
        modal = Container()
        ui.push(home, modal)
        loop.post(Direct("label", "New"), label.attachment)
        loop.step()
        self.assertEqual(label.label, "New")
        self.assertEqual(self.device.display.call_count, 2)
        ui.pop(modal)
        self.assertEqual(label.caption, "New")
        self.assertEqual(self.device.display.call_count, 3)

    def test_idle_marquee_respects_display_scale_and_pauses_at_both_ends(self):
        for hat, scale, override in [('1.44', 1, None), ('1.3', 2, None),
                                     ('1.44', 2, 2), ('1.3', 1, 1)]:
            with self.subTest(hat=hat, override=override):
                self.check_marquee(HAT_SIZES[hat], scale, override)

    def check_marquee(self, size, scale, override):
        now = 0.0
        row = Button('long', 'W' * 30)
        device = Mock(size=size, mode='RGB')
        ui = UIManager(LumaDisplay(device), MenuScreen('Menu', [row]),
                   clock=lambda: now, ui_scale=override)
        buttons = Mock(spec=Input)
        buttons.poll.return_value = []
        loop = UILoop(ui, buttons)
        end = row._overflow
        self.assertGreater(end, 2 * scale)
        initial = device.display.call_args.args[0]
        loop.step()
        buttons.poll.assert_called_with(wait=True, timeout=1.0)
        device.display.assert_called_once()
        now = 0.99
        loop.step()
        device.display.assert_called_once()
        now = 1.0
        loop.step()
        buttons.poll.assert_called_with(wait=True, timeout=0.0)
        self.assertEqual(row._scroll_offset, scale)
        self.assertAlmostEqual(ui._animation_delay(), 0.05)
        first = device.display.call_args.args[0]
        now += 1.0  # Late turns still move just one step.
        loop.step()
        second = device.display.call_args.args[0]
        left, top = row.label_x, row.rect.y
        right, bottom = left + row._label_width, top + row.rect.height
        self.assertEqual(initial.crop((left + scale, top, right, bottom)),
                         first.crop((left, top, right - scale, bottom)))
        self.assertNotEqual(first, second)
        self.assertEqual(first.crop((left + scale, top, right, bottom)),
                         second.crop((left, top, right - scale, bottom)))
        self.assertEqual(first.crop((0, top, left, bottom)), second.crop((0, top, left, bottom)))
        self.assertEqual(first.crop((right, top, size[0], bottom)),
                         second.crop((right, top, size[0], bottom)))
        self.assertEqual(row._scroll_offset, 2 * scale)
        for offset in [*range(3 * scale, end, scale), end]:
            now += 1.0
            loop.step()
            self.assertEqual(row._scroll_offset, offset)
        frames = device.display.call_count
        now += 0.5
        loop.step()
        self.assertEqual(device.display.call_count, frames)
        now += 0.5
        for offset in [*range(end - scale, 0, -scale), 0]:
            loop.step()
            self.assertEqual(row._scroll_offset, offset)
            if offset:
                now += 1.0
        self.assertEqual(ui._animation_delay(), 1.0)
        now += 1.0
        loop.step()
        self.assertEqual(row._scroll_offset, scale)

    def test_scan_replies_bound_at_request_and_never_coalesce_completions(self):
        actions = []
        home, form = Container(), Container()
        ui = UIManager(self.display, home, actions.append)
        loop = UILoop(ui, FakeInput())
        ui.push(home, form)
        operation = ui.requestOperation(form, "scan")
        self.assertEqual(actions[0].operation, operation)
        ui.pop(form)
        ui.push(home, form)
        form.onEvent = Mock(return_value=True)
        loop.post(Direct("result", "old", operation))
        loop.step()
        form.onEvent.assert_not_called()
        current = ui.requestOperation(form, "scan")
        other = ui.requestOperation(form, "status")
        for event in (Direct("progress", 25, current), Direct("done", [], current),
                      Direct("failed", None, other)):
            loop.post(event)
        for _ in range(3):
            loop.step()
        self.assertEqual([args[0].name for args, _ in form.onEvent.call_args_list],
                         ["progress", "done", "failed"])

    def test_focus_loop_overflow_finishes_transition_and_preserves_external_work(self):
        a, b = Container(focusable=True), Container(focusable=True)
        home = Container([a, b])
        ui = UIManager(self.display, home, limit=4)
        loop = UILoop(ui, FakeInput())
        seen = []

        def claim(event):
            if isinstance(event, (FocusGained, Direct)):
                seen.append(ui.focused)
                ui.requestFocus(home, b if ui.focused is a else a)
            return True

        a.onEvent = b.onEvent = claim
        home.onEvent = Mock(return_value=True)
        loop.post(Direct("start", "private-value"), a.attachment)
        loop.post(Direct("after"), home.attachment)
        with self.assertLogs("remote_debugger.ui.stack", level="ERROR") as logs:
            loop.step()
        self.assertNotIn("private-value", str(logs.output))
        self.assertEqual(seen, [a, b, a, b, a])
        self.assertIs(ui.focused, a)
        self.assertEqual(self.device.display.call_count, 2)
        loop.step()
        home.onEvent.assert_called_once_with(Direct("after"))

    def test_startup_requests_settle_before_only_initial_frame(self):
        a, b = Container(focusable=True), Container(focusable=True)
        root = Container([a, b])
        a.onEvent = lambda event: a.ui.requestFocus(a, b) if isinstance(event, FocusGained) else False
        ui = UIManager(self.display, root)
        self.assertIs(ui.focused, b)
        self.device.display.assert_called_once()