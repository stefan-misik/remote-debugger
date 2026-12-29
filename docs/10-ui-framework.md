# UI Framework

## Screens and navigation

The UI controller owns a stack rooted at the home screen. Only the top screen
receives button presses and renders; drawing receives the display object and
uses its dimensions. Covered screens keep their local state. Each screen can
access its immediate parent, or `None` at the root. Screens request a push or
pop rather than mutating the stack. Going back from the root does nothing.

The controller settles navigation and events before redrawing. It draws only
after a stack change or a visible state change.

## Events and application logic

A screen can emit a named event with a value, addressed to its immediate parent
or the application. Events do not bubble automatically. When a screen closes
and emits an event, the controller captures the recipient before the pop and
delivers the event after the pop. The parent can handle it locally or forward
a separate event to the application.

Screens own presentation and drafts. The application owns operations such as
connecting to Wi-Fi, starting the debugger, and saving settings. It can deliver
an update to a specific screen on the UI loop between button presses. Updates
to covered screens do not draw them or change navigation; updates to closed
screens are ignored. Format validation is an editor concern; operation failures
are application results, not simulated button presses.

## Menu screen

A menu has a title and an ordered list of items, each with a unique ID within
that menu and a label. An item can open another screen or emit an action event.
Placeholder items do neither. Menus with no items show an empty state.

Items may also have a colored icon. Menus with icons reserve a shared gutter so
labels line up even when some items have no icon. Icons are drawn at native
resolution without relying on fonts or image assets.

**Up/Down** move without wrapping, **Center** activates, and **Left** goes back.
The list scrolls to keep the selection in view. An optional scrollbar appears
only when there are more items than visible rows; disabling it does not disable
scrolling. Returning from a child restores the parent's selection and scroll
position. Row count is based on the display dimensions; navigation is the same
on both HAT sizes and in the emulator.

## Value editors

Editors are opened as child screens and edit a local draft. **Left/Right** move
the cursor, **Up/Down** cycle the character or digit, and **Key 1 / Key 2**
insert or delete where supported. **Center** confirms and returns a value to the
configured destination. Invalid drafts stay open and show a validation message.
**Key 3** closes the editor without emitting a value.

| Editor | Value and validation |
|---|---|
| Text | Single-line text with a configurable alphabet and length limit. |
| Integer | Signed base-10 whole number with optional minimum and maximum. |
| IPv4 address | Four three-digit octets, each 0–255. No insertion or deletion; confirmation returns dotted decimal without padding. |
| Password | The draft is always masked. Up/Down choose a separate candidate, Key 1 inserts it and hides it, and Key 2 deletes. The picker never reads an existing draft character. Passwords must not be logged or included in errors or summaries. |

The current device menu uses the framework for navigation. Its action items
remain placeholders; the reusable editors and application event routing are
available for wiring up as those operations are implemented.