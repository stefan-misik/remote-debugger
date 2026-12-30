import unittest
from unittest.mock import Mock

from PIL import Image

from remote_debugger.hardware.display import LumaDisplay
from remote_debugger.hardware.interfaces import Button as Key
from remote_debugger.ui.events import (Action, ButtonPress, Command, Direct, FocusGained,
                                       FocusLost, Notification)
from remote_debugger.ui.stack import UIManager, paint
from remote_debugger.ui.widget import Container, Rect, Widget


class Node(Container):
    def __init__(self, name, log, *children, **options):
        super().__init__(children, **options)
        self.name = name
        self.log = log
        self.handle = lambda event: False

    def onEvent(self, event):
        self.log.append((self.name, type(event)))
        return self.handle(event)


class StackTests(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.device = Mock(size=(128, 128), mode="RGB")
        self.display = LumaDisplay(self.device)
        self.a = Node("a", self.log, focusable=True)
        self.b = Node("b", self.log, focusable=True)
        self.box = Node("box", self.log, self.a)
        self.home = Node("home", self.log, self.box, self.b, covered_commands=["refresh"])
        self.ui = UIManager(self.display, self.home)
        self.assertEqual(self.log, [("a", FocusGained)])
        self.log.clear()

    def test_containment_and_stack_are_independent(self):
        self.assertIs(self.a.parent, self.box)
        with self.assertRaises(ValueError):
            self.home.add(self.a)
        with self.assertRaises(ValueError):
            self.ui.push(self.home, self.home)
        with self.assertRaises(ValueError):
            self.ui.push(self.home, self.a)
        with self.assertRaises(ValueError):
            self.home.enabled = False
        detached = Container([Container()])
        with self.assertRaises(ValueError):
            detached.children[0].add(detached)
        self.ui.pop(self.home)
        self.assertEqual(self.log, [])
        self.assertEqual(self.device.display.call_count, 1)

    def test_focus_path_consumption_and_fallback_repair(self):
        self.box.handle = lambda event: True
        self.assertFalse(self.ui.press(Key.LEFT))
        self.assertEqual(self.log, [("a", ButtonPress), ("box", ButtonPress)])
        self.log.clear()
        self.a.handle = lambda event: self.assertTrue(self.box.visible)
        self.box.visible = False
        self.ui.requestFocus(self.home, self.a)
        self.b.enabled = False
        self.box.visible = True
        self.assertEqual(self.log, [("a", FocusLost), ("b", FocusGained), ("b", FocusLost),
                                    ("home", FocusGained), ("home", FocusLost), ("a", FocusGained)])

    def test_broadcast_finishes_before_removal_and_direct_followup(self):
        first = self.a.attachment
        self.ui.requestFocus(self.home, self.b)
        self.log.clear()

        def edit(event):
            if isinstance(event, Notification):
                self.home.remove(self.b)
                self.ui.sendTo(self.b, Direct("stale"))
                self.assertIs(self.b.parent, self.home)
            return True

        self.a.handle = edit
        self.ui.broadcastEvent(Notification("changed"))
        self.assertEqual(self.log, [("a", Notification), ("box", Notification),
                                    ("b", Notification), ("home", Notification),
                                    ("b", FocusLost), ("a", FocusGained)])
        self.assertIsNone(self.b.attachment)
        self.assertIs(self.a.attachment, first)
        self.assertEqual(self.device.display.call_count, 3)

    def test_covered_routes_and_hidden_branches(self):
        self.box.visible = False
        self.b.enabled = False
        opt = Node("opt", self.log, covered_commands=["refresh"])
        skip = Node("skip", self.log)
        modal = Node("modal", self.log)
        for root in (opt, skip, modal):
            self.ui.push(self.ui.top, root)
            self.assertIsNone(root.parent)
        self.log.clear()

        def update(event):
            if isinstance(event, Command):
                self.ui.pop(opt)
                opt.invalidate()
                return True
            return False

        opt.handle = update
        self.assertFalse(self.ui.press(Key.CENTER))
        self.assertFalse(self.ui.sendEvent(Command("refresh")))
        self.assertEqual(self.log, [("modal", ButtonPress), ("modal", Command), ("opt", Command)])
        self.assertIs(self.ui.top, modal)
        self.log.clear()
        opt.handle = lambda event: False
        self.ui.sendEvent(Command("refresh"))
        self.assertEqual(self.log, [(n, Command) for n in ("modal", "opt", "home")])
        self.log.clear()
        self.ui.broadcastEvent(Notification("settings"))
        self.assertEqual(self.log, [(n, Notification) for n in
                                    ("modal", "skip", "opt", "a", "box", "b", "home")])
        for event in (Direct("password", "private"), ButtonPress(Key.UP), Action("save")):
            with self.assertRaises(TypeError):
                self.ui.broadcastEvent(event)

    def test_restore_before_direct_result_and_queued_followups(self):
        modal = Node("modal", self.log)
        self.ui.push(self.a, modal, recipient=self.box)
        self.log.clear()

        def restore(event):
            if isinstance(event, FocusGained):
                self.ui.sendTo(self.b, Direct("later"))
            return False

        self.a.handle = restore
        self.box.handle = lambda event: self.box.invalidateLayout()
        self.ui.pop(modal, Direct("ok"))
        self.assertEqual(self.log, [("modal", FocusLost), ("a", FocusGained),
                                    ("box", Direct), ("b", Direct)])
        self.assertEqual(self.device.display.call_count, 3)

    def test_navigation_and_focus_require_active_sender_at_both_boundaries(self):
        modal = Node("modal", self.log)

        def push_twice(event):
            if isinstance(event, ButtonPress):
                self.ui.push(self.a, modal)
                self.ui.push(self.a, Container())
                self.ui.requestFocus(self.a, self.b)
            return True

        self.a.handle = push_twice
        self.ui.press(Key.CENTER)
        self.assertIs(self.ui.top, modal)
        modal.handle = lambda event: self.ui.pop(modal) if isinstance(event, Notification) else False
        self.home.handle = lambda event: self.ui.push(self.home, Container())
        self.ui.broadcastEvent(Notification("changed"))
        self.assertIs(self.ui.top, self.home)
        self.assertIs(self.ui.focused, self.a)

    def test_covered_removal_forgets_remembered_target_and_old_recipient(self):
        self.ui.requestFocus(self.home, self.b)
        modal = Container()
        self.ui.push(self.b, modal, recipient=self.b)
        before = self.b.attachment
        self.log.clear()
        self.home.remove(self.b)
        self.home.add(self.b)
        self.assertIsNot(before, self.b.attachment)
        self.assertEqual(self.log, [])
        self.ui.pop(modal, Direct("stale"))
        self.assertEqual(self.log, [("a", FocusGained)])

    def test_operation_replies_expire_on_supersession_or_reattach(self):
        old = self.ui.requestOperation(self.a, "scan")
        new = self.ui.requestOperation(self.a, "scan")
        self.ui.sendTo(old.recipient, Direct("progress", 5, old))
        self.ui.sendTo(new.recipient, Direct("done", [], new))
        self.assertEqual(self.log, [("a", Direct)])
        self.home.remove(self.box)
        self.home.add(self.box)
        self.log.clear()
        self.ui.sendTo(new.recipient, Direct("done", [], new))
        self.ui.sendTo(self.a, Direct("done", [], new))
        self.assertEqual(self.log, [])

    def test_clipping_includes_ancestors_and_only_visible_nonempty_children(self):
        class Fill(Widget):
            def paintTo(self, canvas, rect):
                canvas.rectangle((0, 0, 127, 127), fill="red")

        a, b = Fill(), Fill(visible=False)
        parent = Container([a, b])
        root = Container([parent, Fill()])
        root.layout(Rect(0, 0, 128, 128))
        parent.layout(Rect(3, 4, 7, 8))
        a.layout(Rect(7, 6, 14, 16))
        b.layout(Rect(0, 0, 128, 128))
        root.children[-1].layout(Rect(0, 0, 0, 1))
        frame = Image.new("RGB", (128, 128))
        paint(root, frame)
        self.assertEqual(frame.getbbox(), (7, 6, 10, 12))