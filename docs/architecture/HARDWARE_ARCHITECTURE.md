# Hardware architecture

INTERFACE introduces a local hardware-inventory boundary separate from the Arduino script
catalog and documentation-only Research Vault. `scarab.hardware` contains transport-neutral
observation value objects and platform adapters; SQLAlchemy entities live under
`scarab.models.hardware`; database operations and UI integration are composed by services.

## Persistence

The additive `0004_interface` migration creates `board_profiles`, `hardware_inventory`,
`hardware_connection_events`, and `hardware_diagnostic_sessions`. `app_settings` remains the
single preference store. No hardware observation contains an executable script or a Research
Vault relationship. Inventory persistence intentionally omits USB serial numbers. Bundled
board profiles are read-only both in the profile service and through SQLite update/delete
triggers.

## Discovery

The discovery service returns immutable snapshots from an injected backend. macOS reads the
local `system_profiler SPUSBDataType` JSON response with a bounded timeout; Linux reads
`/sys/bus/usb/devices`; Windows queries present USB PnP devices through the built-in,
non-interactive PowerShell interface with a timeout. PySerial 3.5's `list_ports` reports
serial-port metadata on macOS, Windows, and Linux; enumeration does not open ports, and the
application model deliberately omits serial-number descriptors. The package is BSD-3-Clause
and supports Python 3.12 on these operating systems. Its latest stable release is old, which
is recorded as a maintenance risk.

Platform-reported descriptor strings are length-bounded and stripped of NUL characters.
Missing metadata remains `None`; invalid numeric identifiers are ignored. Board-family
suggestions use descriptor text and never infer identity from VID/PID alone. Even a likely
text match is a suggestion, not proof; a profile is only assigned by an explicit user action.

`HardwareInventoryService` matches repeated observations by the platform observation key,
not by USB IDs. Identical VID/PID pairs remain distinct, disconnected devices remain in the
inventory, and unchanged observations do not create repeat connection events. Hardware audit
events contain action summaries but omit device identifiers, port names, and serial output.
Simulation is isolated from physical inventory during disconnect reconciliation. Mixed-source
snapshots and cross-source identity collisions reject the whole transaction. New connection
history omits port names and physical locations. History can be disabled for future
transitions without deleting or rewriting existing local history.
Custom profiles cannot be archived while an inventory record still references them.

## Identity and trust

Operating-system descriptors are untrusted observations, not proof of authenticity. Vendor and
product IDs are evidence only; identity confidence must be explicit, and identical devices are
not merged automatically. Bundled profile specifications distinguish manufacturer documentation
from uncertain board-variant details.

## Monitoring and observation

The Hardware workspace shows local inventory, connection history, profile assignments, and
metadata-only diagnostics. Inventory and history page at 100 rows plus one lookahead; SQL
applies filters and stable ordering before paging. History search joins the associated inventory
row. The inspector remains pinned by identity, including unsaved edits, while paging. Pages
reflect live changes rather than a frozen snapshot, so a rescan can move a row to another page.
Automatic polling and startup scans default to off; users can opt
into periodic discovery in Settings. Scan workers are cancellable at safe checkpoints and
persist only observations and transition summaries. Metadata diagnostics read saved inventory
fields and do not open or query the device.
Desktop notifications are separately opt-in and off by default. They require a tray that
supports messages, omit simulated scans, and show only a generic changed-record count at most
once per ten seconds. OS permission and delivery are not guaranteed. Discovery cancellation is
cooperative and cannot interrupt an in-flight platform call.

Serial-port enumeration is not a port connection. For receive-only observation, the user must
select a port from the latest successful non-simulated scan and explicitly confirm opening it.
Eligibility is checked again after confirmation. The session has a read
timeout, disables DTR/RTS before opening where supported, sends no bytes, stores no serial output,
and bounds both queued input and the on-screen text buffer. Opening a port may still cause
driver or device side effects, including a reset; this warning is shown before the session.
If the bounded worker buffer fills, the session stops with a visible error instead of silently
discarding earlier output. The user-selected port association is transient and is not inferred
from matching VID/PID values.

## Boundaries

- Discovery enumerates devices and serial-port metadata without opening a port.
- No source-repository-to-device route exists.
- There is no firmware compiler, uploader, HID control, arbitrary serial transmission, or
  remote device service.
- Receive-only observation requires explicit user action and remains subject to device/driver
  side effects when a serial port is opened.
- Device-provided text is untrusted and must be bounded and displayed as plain text.

## Troubleshooting

- **No devices appear:** confirm the device is connected, run Scan now, and check whether the
  operating system exposes USB metadata. SCARAB does not claim that a missing device is broken.
- **Permission or discovery error:** review the error shown beside Scan now and the operating
  system's device-access permissions. Discovery has bounded platform-command timeouts.
- **Serial port is unavailable:** rerun discovery, choose a port from the current enumerated
  list, and verify that another application is not holding it. Opening the port is a separate,
  explicit action; a failed receive-only session is reported without retrying automatically.
- **Profile mismatch:** identity suggestions are descriptive only. Assign or edit a custom
  profile explicitly; bundled profiles remain read-only.

See the v0.4.0 implementation report for platform coverage, verification state, and
cross-platform limitations.
