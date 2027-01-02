# UI Framework

**Proposal for the rewrite.** A stack controls navigation. Each stack entry is
a root `Widget` (a screen) with its own tree of child widgets.

| Design question | Decision |
|---|---|
| Is the previous screen a parent? | No. `parent` means containment only. Store the result recipient separately. |
| Can an unused key activate a covered menu? | No. Button routing ends at the active root. |
| Does consuming an event force a redraw? | No. A widget can block a key without changing any pixels. |

Inspired by [KOReader](https://github.com/koreader/koreader): widget containers,
consumable events and deferred repaint. For this button-driven LCD, use one
focus path and one opaque, full-screen root at a time.

## MVC boundary

The framework is the **View**. Widgets display data supplied by the
application and own only presentation state, such as focus, selection,
scroll offsets and unconfirmed drafts. They handle local interaction and
report user intent or confirmed values; they do not fetch or subscribe to
model data or run application operations.

The application/controller owns the model and device operations. It creates
screens, supplies their initial data and decides what data to update as the
model changes. It posts those updates to the UI loop rather than mutating
widgets from a worker thread.

## Widget

`Widget` is an abstract base class. A leaf has no children. A container owns
an ordered list of children. A widget belongs to one tree at most; no cycles,
shared children or duplicate stack entries.

| Contract | Responsibility |
|---|---|
| `layout(rect)` | Store geometry, update layout-dependent state and assign child rectangles. |
| `paintTo(canvas, rect)` | Draw within the assigned rectangle using the completed layout. |
| `handleEvent(event)` | Framework entry point. Visit eligible children before the widget itself. |
| `onEvent(event) → bool` | Local handler only. Return `True` if consumed, `False` otherwise. |
| `invalidate()` | Request a repaint after a visible change. Repeated requests coalesce. |
| `invalidateLayout()` | Request layout and repaint when geometry or content size changes. |

The UI manager selects the receiving roots. `handleEvent()` routes within
each tree. Widget authors implement `onEvent()`, not the traversal.

## Tree membership

Attachment means membership in a managed tree, not visibility. The manager
tracks a fresh attachment identity for each widget every time it joins a
managed tree. Removing a subtree ends the attachment of every widget in it.
Covering a root does not end any attachments: the tree keeps its selection,
scroll position and drafts, and can still receive updates.

Attachment and screen activation are internal manager state, not widget
events. Widgets still receive `FocusGained` and `FocusLost` for presentation.

## Navigation and focus

The application supplies the home root and new roots on request. Only the top
root is active. In the table below, activating a root means making it the
active root, not notifying it. The manager completes each transition,
including direct focus and result delivery, before processing any requests
made by handlers.

| Request | Order of operations |
|---|---|
| Startup | Attach home, activate it, lay it out and send `FocusGained` to its initial target. |
| Push | Remember the old target and send `FocusLost`. Attach and activate the new root, lay it out, then send `FocusGained` to its initial target. |
| Pop | Send `FocusLost` and detach the top tree. Activate the uncovered root, refresh its layout if needed, then send `FocusGained` to its restored or fallback target. |
| Pop with result | Capture the recipient before popping. Deliver the result directly after focus is restored, before processing the next request. |
| Pop home | Do nothing. Only the application can exit. |

### Focus rules

- The active tree has one focus target. A focusable widget is eligible only
	if it and all its ancestors are visible and enabled. The root stays visible
	and enabled and serves as the fallback when no descendant qualifies.
- Restore the remembered descendant if still eligible. Otherwise, as at
	startup, choose the first eligible descendant in depth-first list order.
	Forget a removed target even if the same widget is attached again.
- If a change would disqualify the active target (e.g. removing it or hiding
	an ancestor), send `FocusLost` before the change. Apply the change, then
	choose a new target and send `FocusGained`. If the root holds fallback focus,
	move focus to the first eligible descendant when one becomes available.
	Covered trees defer focus restoration until activation.
- Containers decide which buttons move focus and may request a specific
	eligible target. Ignore invalid or unchanged requests. For a move, send
	`FocusLost` before `FocusGained`. Invalidate both targets automatically.
- Focus is not selection. A menu can keep focus while **Up/Down** change its
	selected row. A form can instead use those buttons to move between fields
	when the focused field declines the press.

## Event routing

An event has a kind and an optional payload. Its kind determines the route;
an unhandled event never switches routes.

### UI manager: choose recipients

| Operation | Recipients, in order | Stop rule |
|---|---|---|
| `sendEvent(ButtonPress)` | Top root only, along its focus path | First `True` or end of path. |
| `sendEvent(command)` | Top tree, then covered trees that explicitly accept this command, newest first | First `True` across all eligible trees. |
| `broadcastEvent(notification)` | All attached trees, newest first, e.g. `SettingsChanged` | Visit every widget once, ignoring return values. |
| `sendTo(target, event)` | One widget's `onEvent()` only, e.g. results or progress | Never propagate. Drop if the original attachment has ended. |
| Application action | Application only, e.g. `ConnectWiFi` | No widget traversal. |

Only non-input commands can opt into stack search. Covered roots opt in by
command kind, not by default. Never broadcast buttons, replies or secrets.
For example, if the active tree declines `RefreshStatus`, skip any covered
roots that did not opt in. Stop at the first accepting tree that consumes it.
Handling a command does not give a covered tree focus or navigation rights.

### Widget tree: children first

- **Button:** each container delegates only to the child on the focus path.
	The focus target tries `onEvent()` first, then its parent, up to the root.
	Skip siblings and hidden or disabled branches.
- **Command:** visit visible, enabled children in list order, recursively,
	then the container. A child returning `True` skips remaining siblings,
	ancestors and lower roots.
- **Notification:** use the same child-first order, including hidden and
	disabled widgets. A notification reports a fact, not a request for action.
- **Direct delivery:** bypass `handleEvent()`. To notify another widget by
	reference, queue a new event with `sendTo()`; never re-dispatch the original.

**Example:** A password editor contains a focused text field. **Left** is
consumed by the field, even at the start of the text. The field declines
**Center**, so the editor validates and consumes it. On success the editor
pops and sends the value directly to the Wi-Fi form. The form never receives
the original press.

## UI loop and event queue

Only the UI loop modifies widgets. Settle startup requests and present the
first frame before waiting for input. Each subsequent turn works as follows:

1. Take one external event. Buttons and application updates both wake the
	loop. Keep FIFO order within each source and alternate when both are ready.
2. Keep the route fixed until traversal ends, including for broadcasts. Queue
	tree edits, eligibility changes, navigation, focus requests and follow-up
	events in a single FIFO for this turn. Handlers never dispatch recursively.
3. Drain that FIFO before taking another external event. Requests generated
	while draining go to the tail. Complete each transition, including focus
	repair and any pop result, as one operation. Reject navigation and focus
	requests unless the sender belongs to the active tree both when queued
	and when applied.
4. Refresh layout if needed and present at most one complete frame of the
	active root. Skip drawing if nothing visible changed.

Bound the number of deferred requests per turn to catch loops such as two
fields repeatedly claiming focus from `FocusGained`. On overflow, finish the
current transition, discard the remaining follow-ups for that turn and report
a framework error without payloads. Preserve pending external events.

### Application updates

The application/controller supplies updated view data, for example by posting
a new status label to a specific widget. It may also broadcast notifications
that are useful to multiple views, without widget subscriptions. Workers run
slow operations outside the UI loop and never call widget methods.

Address a queued direct update to the target's current attachment. For an
operation reply, capture that identity when the operation is requested, not
when it finishes. Drop the update if the attachment has ended, even if the
same widget has since rejoined a managed tree.

For operations that can supersede one another, include an operation ID in
requests, progress and results. The recipient ignores superseded IDs. For
example, starting a second Wi-Fi scan makes late results from the first scan
irrelevant. Pending progress for the same operation may be replaced by newer
progress; never coalesce completion or failure events.

## Layout and painting

Use the display size: **128×128** or **240×240** pixels, including in the
[emulator](../README.md#button-controls). A `rect = (x, y, width, height)`
uses absolute pixels from the top left, excluding the right and bottom edges.

1. **Layout:** Start with the full display rectangle. Each container calls
	`layout(rect)` on its visible children with their assigned rectangles.
	Compute row counts, scroll offsets and cursor positions here, not in paint.
2. **Paint:** The manager supplies one canvas. Paint each background before
	its children, in child list order. Clip drawing to the intersection of the
	assigned rectangle and all ancestor bounds. Skip hidden widgets and empty
	clips. Painting must not change state, dispatch events or access devices.
3. **Present:** Only the manager sends the completed frame to the display.

Track layout and repaint requests per root. Tree edits, visibility changes
and changes affecting fit or scrolling require `invalidateLayout()`. A change
such as a highlight within the current viewport needs only `invalidate()`.
Coalesce requests; refresh dirty layout before the next handler that depends
on geometry or before painting, whichever comes first. Covered roots keep
their pending changes without triggering a frame. Always repaint a newly
activated root, even if it was clean when covered.

## Menus and editors

| Widget | Controls and behavior |
|---|---|
| Menu | **Up/Down** move without wrapping. **Center** opens a root or sends an action. **Left** pops. |
| Editor | **Left/Right** move the cursor. **Up/Down** cycle choices. **Key 1/2** insert/delete where supported. **Center** confirms. **Key 3** pops without returning a value. |

Menus have a title and ordered items with stable, menu-local IDs and labels.
Align optional icons in a shared gutter. Fit rows to the available height,
keep the selection visible and show an optional scrollbar only on overflow.
Show an empty state for no items. Activating a placeholder does nothing.

Editors own a draft. Invalid input keeps the editor open with an inline error.
The application reports operation failures separately from format errors.

| Editor | Rules |
|---|---|
| Text | Single line, configurable alphabet and length limit. |
| Integer | Signed decimal, optional minimum and maximum. |
| Hexadecimal | Eight fixed digits behind `0x`, for an unsigned 32-bit value. No insert/delete. |
| IPv4 | Four fixed three-digit fields, each 0–255. No insert/delete. Return unpadded dotted decimal. |
| Password | Always mask the draft. Cycle a separate candidate; **Key 1** inserts and hides it. Never seed the picker from the draft or include secrets in logs, event traces or errors. |

### Dialogs

| Dialog | Behavior |
|---|---|
| Text | Wrapped text. **Up/Down** scroll. **Center**, **Left** or **Key 3** closes. |
| Confirmation | Text with a question. **Center** returns the given result. **Left** or **Key 3** cancels. |
| Operation | Requests one application operation when it first gains focus, then shows its progress and outcome. Leaving early does not cancel the operation. |

### Small display rules

- Choose legible font and icon sizes for each display. Derive row height
	from the taller of the font and icon plus padding. Measure text in pixels
	after reserving space for icons, indicators and any scrollbar.
- Shorten overflowing titles with an ellipsis. An unselected overflowing button
	label fades at the right edge of its text area instead of showing an ellipsis.
	A selected overflowing label is clipped in place for one second, then scrolls
	back and forth every 50 ms (one pixel at 1× scale, two at 2×), pausing for
	one second at each end.
	If shortened captions make choices indistinguishable, also show the selected
	label in a wrapping detail area.
- Keep input focus separate from presentation; don't draw a focus outline.
	Mark selection with a filled row, even without focus, and disabled items
	with a muted style and a non-color cue.
- Scroll long drafts horizontally to keep the cursor and insertion point in
	view, including at the end. Measure password text using mask glyphs only.
- Wrap inline validation errors and reserve space for the field and cursor.
	Provide a shorter message if the full explanation does not fit. Never clip
	the corrective instruction or include a password in it.

## Acceptance examples

| Scenario | Expected behavior |
|---|---|
| A broadcast handler requests removal of a focused field that has not yet been visited. | The field receives the notification once, then `FocusLost` before removal. The replacement receives `FocusGained` before the next button. |
| The controller posts a new status label to a covered screen. | The widget displays the supplied value when the screen returns. It never subscribes to model updates, and no frame is presented while the screen is covered. |
| A modal declines a button and a `RefreshStatus` command. | The button stops at the modal. Only opted-in covered trees see the command, newest first, until consumed. Updating a covered status label presents no frame. |
| An editor confirms and the recipient changes several labels. | Focus returns before the result arrives. Only one frame is presented, with the new labels. |
| A form is popped and the same instance reopened before a scan completes. | The old reply is dropped even if the form has not started another scan. |
| A long draft fails validation on either display size. | The cursor and corrective message remain visible together. Painting twice with unchanged state produces identical pixels and no new requests. |