"""Static menu tree and navigation for the LCD interface."""

from __future__ import annotations

from dataclasses import dataclass

from .hardware.interfaces import Button


@dataclass(frozen=True)
class MenuItem:
    label: str
    children: tuple[MenuItem, ...] = ()


def _section(label: str, *items: str | MenuItem) -> MenuItem:
    return MenuItem(label, tuple(MenuItem(item) if isinstance(item, str) else item for item in items))


ROOT = _section(
    "Remote Debugger",
    _section("Status", "Network mode: --", "IP address: --", "Probe: --", "Target: --", "GDB state: --"),
    _section(
        "Debugger",
        _section("Select probe", "ST-Link", "CMSIS-DAP", "Detected probe"),
        "Select MCU/target", "Start GDB server", "Stop GDB server", "Connection details",
    ),
    _section(
        "Network",
        _section("Wi-Fi", "Scan networks", "Connect", "Enter password", "Forget network"),
        _section("Access point", "Set name", "Set password", "Start", "Stop"),
        "Connection status",
    ),
    _section(
        "Flash from SD", "File (BIN/HEX)", "Select target", "Address (BIN only)",
        "Confirm and flash", "Progress/errors",
    ),
    _section("Web interface", "Enable", "Disable", "Access address", "Status"),
    _section("Device", "Diagnostics", "Restart", "Shut down"),
)


@dataclass(frozen=True)
class MenuView:
    menu: MenuItem
    selected: int = 0
    first_visible: int = 0


class MenuNavigation:
    def __init__(self, visible_rows: int):
        if visible_rows < 1:
            raise ValueError("A menu needs at least one visible row")
        self.visible_rows = visible_rows
        self._stack = [MenuView(ROOT)]

    @property
    def view(self) -> MenuView:
        return self._stack[-1]

    def handle(self, button: Button) -> bool:
        """Return whether the visible menu changed; leaf items never execute actions."""
        view = self.view
        if button == Button.LEFT and len(self._stack) > 1:
            self._stack.pop()
            return True
        if button == Button.CENTER:
            item = view.menu.children[view.selected]
            if item.children:
                self._stack.append(MenuView(item))
                return True
        if button in (Button.UP, Button.DOWN):
            step = -1 if button == Button.UP else 1
            selected = min(max(view.selected + step, 0), len(view.menu.children) - 1)
            if selected != view.selected:
                first = min(max(view.first_visible, selected - self.visible_rows + 1), selected)
                self._stack[-1] = MenuView(view.menu, selected, first)
                return True
        return False