# 0007 — Lid, idle timeout and low-power sleep on the ThinkPad P1 Gen 7

**Active · 2026-12-31** · macOS 27.3 (26C62), Core Ultra 7 165H.
Track hardware results in [PROGRESS](../../PROGRESS.md) and keep the
[repeatable P1 checks](../../tools/m27/p1/README.md) alongside the code.

## What the user should see

When configured to sleep, closing the lid or reaching the user's idle
timeout suspends work and reduces battery drain. Opening the lid or using
a supported wake source restores the same session. Respect the user's
lock policy, separate AC and battery settings, intentional wake requests,
external display policy and disabled timers. Preserve manual Sleep too.
A display going dark proves only a display transition.

## Starting point

- The firmware defines ACPI S3 only if `S0ID` is zero. On the tested P1,
  ACPICA returned `AE_NOT_FOUND` for S3 and advertised low-power S0.
  Fedora exposed only `s2idle`. Keep the existing S3 path for hardware
  that implements it. On this configuration target suspend-to-idle with
  measured low-power S0 residency. Neither a name in AML nor the FADT
  capability flag proves entry.
- The recovery setup uses `xlidopen`, making `_LID` always return open.
  The real method uses the embedded controller. The baseline omits the
  laptop drivers and automatic sleep timers were disabled during tests.
- The boot framebuffer inherits IONDRVFramebuffer's doze-only policy.
  It retained `kIOPMPreventSystemSleep` with the panel asleep. Five
  display wakes passed on the console build. No system wake was verified.
  Leave the guard intact until a driver owns power-down and restoration.

## Implementation status

- A staged build now selects the lid and EC independently of the rest of
  the laptop drivers. Observation mode suppresses power notifications.
  Policy mode delivers confirmed changes to the root domain. Failed reads
  and one-off changes cannot trigger sleep. The drivers stop polling on a
  power-down callback and refresh readings on resume.
- The P1 booted the observer first with the lid override, then without it.
  The embedded controller reported a successful read, the unmasked lid
  reported open, and the internal display and desktop remained available.
  Both boots passed 16 CPU readbacks and all 16 Metal frames. In a physical
  test the unmasked sensor recorded open, closed, then open with one event
  in each direction and zero errors. The first closed and reopened samples
  were 18 seconds apart. The desktop was visible on reopening. The GPU
  timeout counter had already advanced once while open and held at one
  through the cycle and the subsequent Metal probe.
- On a second boot the policy driver delivered both physical lid changes
  to macOS. The root clamshell state followed the sensor. Display power
  stayed at 4 across all 347 samples, including the closed interval.
  WindowServer survived with zero GPU timeouts and the desktop visible
  on reopening. The kernel sleep and wake timestamps and HWP resumes
  stayed at zero. The panel matched AppleDisplay, the root reported
  `AppleClamshellCausesSleep = No`, and the framebuffer still prevented
  system sleep.
- After adding power callbacks the awake lid service showed active
  polling and zero resumes. With only internal display recognition
  enabled on the next boot, the P1 panel matched AnathemaInternalDisplay
  under the same framebuffer. The root domain changed
  `AppleClamshellCausesSleep` from No to Yes. Both boots passed the
  unmasked loader, 16 HWP readbacks and 16 exact Metal frames. The
  framebuffer retained the system sleep guard. The physical cycle above
  predates this change. Test a close and reopen on the recognized panel
  before drawing conclusions about lid-triggered power changes.
- The opt-in low-power probe checks the Intel and Microsoft function masks
  and reads the P1's 8197 Hz system counter on demand. The host parser
  accepted the physical machine's LPIT and skipped its separate CPU
  counter. See the [measurement procedure](../../tools/m27/p1/README.md#low-power-s0-measurements).
- On AC with one-minute display and two-minute system timers the P1
  reported display states 4, 2, 0 and 4 at 0, 76, 151 and 215 seconds.
  The last sample followed restoration and a deliberate wake. The profiles
  matched afterward. The system counter stayed at zero, kernel sleep and
  wake timestamps were unchanged and no HWP resume occurred. Framebuffer
  ticks advanced between samples. The display manager alone cannot
  establish panel power.
- A separate display-only test held both the framebuffer and display
  manager at state 1. The software refresh count rose by 734 over a
  nominal 12 seconds. With only the private graphics timer changed,
  the count held at 8333 for 12 seconds and rose to 8544 then 8674 after
  wake. WindowServer survived, GPU timeouts stayed at zero and Metal
  passed again. This removes a periodic callback. It does not stop or
  measure hardware scanout, establish DMA quiescence or prove system
  sleep. Kernel sleep and wake timestamps stayed at zero.
- The metrics build now reports enabled device constraints on the P1
  and the lid wake descriptor. The firmware table associates the lid with
  GPE 0x17 and uses a separate EC query event at 0x6e. The live lid
  returned GPE 23 (0x17), deepest S-state 4 and a present `_PSW`.
  This describes a possible wake source. The probe leaves wake masks and
  device power states unchanged. Polling while awake cannot verify wake delivery.
- The first target parser rejected the firmware inventory. ACPICA uses
  padded identifiers for the first ten CPU entries. The revised parser
  preserved those identifiers and returned 46 enabled targets in 120 rows.
  The loader, Metal and 16 HWP readbacks passed on this boot.
- The integrated AC timeout run with the recognized panel, private
  graphics change and firmware probe sampled states 4 → 2 → 0 → 4.
  The framebuffer reached state 1, paused its timer, then returned to
  state 2 on a deliberate wake. Ticks were 22521, 27057, 27057 and
  27335. The middle reads were 71 seconds apart. The GPU timeout count
  was already one and stayed there. Metal passed after wake. HWP and lid
  resume counts, system residency and kernel timestamps stayed at zero.
  Stored profiles matched byte for byte. The separate active-settings
  snapshot before this run was missing from the archive. The independent
  doze check passed. The earlier control has the complete timer record.
- **Five awake boots passed.** A native page-flip control was followed
  by one change per boot for USB Ethernet, ACPI wake routing diagnostics,
  I2C input and standby profile matching. Every boot passed bidirectional
  1 GiB checks over the wired link, a keyboard event, 16 CPU readbacks
  and 16 exact Metal frames. The recorded GPU timeout totals were
  1, 0, 1, 0 and 0. These are separate boots, so the totals cannot be
  interpreted as changes during a test. Sleep and wake timestamps stayed
  at zero. The control has no separate lid driver snapshot.
- The final boot matched the 46 enabled constraints. The Sensel trackpad
  used polling and the ELAN touchscreen used IRQ 38. Both registered
  for power management with zero power errors and zero restore cycles.
  Neither recorded a physical report in the sample. Graphics separately
  passed short [GPU D3hot cycles](0002-gpu-acceleration-lynx-meteor-lake.md). Display
  power-down and restoration still require their own tests.

## Firmware requirements on the tested P1

| Reported target | Enabled descriptors | What to verify |
|---|---|---|
| D0 | 22 processor entries | Reconcile firmware enumeration with the 16 online CPUs and the idle path. |
| D0 with function byte 0x81 | HDAS, HECI and RP01 through RP11 | Check each device owner and the required function state. |
| D3 | GFX0, GNA0, I2C0, I2C1, I2C4, RP12, TDM0, TRP0, TRP1, TXHC and XHCI | Drain work and verify power-down, wake routing and restoration for each active device. |

The table describes entry requirements. No device state transition was
measured by reading this inventory. The wired recovery adapter and test
keyboard share XHCI. Confirm independent recovery and restore that path
before relying on USB for any wake test.

**Platform sleep remains open.** The current ACPI platform expert only
implements S3 entry. Its S3 wake-device and RTC setup is skipped on
this firmware. A working lid sensor alone cannot wake a suspended CPU.
Integrate a low-power S0 path with independent wake handling before
advertising system sleep to IOPM.

### Standby notifications and rollback

The platform driver compares the P1 firmware masks, all 46 enabled
device constraints and the LPIT counter mapping against the captured
profile. [Check the profile](../../tools/m27/p1/README.md#input-power-and-standby-profile)
on the staged build. A match identifies a known set of requirements.
Each device owner still has to confirm the actual state.

The host tests exercise the P1 PEPD sequence from the firmware methods
and the [Linux ACPI suspend-to-idle implementation](https://github.com/torvalds/linux/blob/master/drivers/acpi/x86/s2idle.c).
Intel revision 1 functions 3 and 5 surround Microsoft revision 0
function 7 on entry. Exit runs 6, 8 and 4 in that order. Recheck pending
wake and device readiness before each step and before the CPU wait.
Even an AML error can follow a partial EC update, so include the failed
step in rollback. Attempt every remaining exit and device restore after
an error. A failed cleanup blocks the next attempt.

Only profile matching runs in the driver today. Keep the notification
sequence disconnected from display doze. System entry still needs a
serialized IOPM path, armed and tested wake interrupts, device handoff
and an atomic final check for wake events at CPU idle.

### USB power and wake delivery

Graphics work starts with native Intel page flips, followed by GPU
power-down and picture restoration in the private stack. Keep Wi-Fi work
after those stages. Test USB changes separately on a known graphics
baseline and keep the framebuffer sleep guard until restoration is proven.

The new AnathemaURE power callbacks stop transmit, cancel link polling,
drain both pipes and verify all four receive slots and 32 transmit slots
have returned. A completion schedules refill on the controller work loop.
On resume the driver restores the chip and filters when the interface
is enabled. An administrative disable cancels any queued restart. Check
the [adapter counters and routes](../../tools/m27/p1/README.md#usb-power-and-wake-routes)
on hardware. A failed drain blocks qualification for system sleep.
IOPM acknowledgment alone cannot establish that a device is ready.

- XHCI at 00:14.0 carries both the keyboard used for remote tests and
  the sole wired adapter. Its wake descriptor requires GPE 109 and the
  EC power resource PUBS. Record the resource owner and state before
  changing wake policy.
- TXHC at 00:0d.0 selected GPE 128, deepest S-state 4, `_S0W` 4
  and a present `_PR3`. XHCI reported GPE 109, deepest S-state 3,
  `_S0W` 3 and no `_PR3`. Neither route had runtime dispatch enabled.
  TXHC had no attached device. Verify transfers there separately.
- The lid and sleep button share GPE 23. The firmware event method reads
  the EC and sends Device Wake to the selected device. With ACPI events
  enabled the driver records a sequence number at that device. Verify
  delivery separately from the lid polling path. Preserve polling when
  notification setup fails.

The awake P1 passed route inspection, wired transfers and USB keyboard input.
Power transitions and wake delivery remain untested.
AppleUSBXHCIPCI owns the controllers. Measure D3 and D0 across the actual
driver transitions, coordinate shared wake resources, and restore the
previous masks on cancellation. Never force PCI power states behind the
driver. The current route inspection leaves the wake masks unchanged.

The platform expert currently substitutes D0 when it cannot evaluate
`_PSC` and returns success even when a `_PSx` call fails. Neither result
can demonstrate controller power state. The optional
[PCI trace](../../tools/m27/p1/README.md#observe-usb-controller-transitions)
records power requests and readbacks separately for the two P1 USB
controllers. It passed host and loader checks. Confirm the actual access
path before relying on it and leave inaccessible device states unknown.

The P1 firmware lists PUBS for both XHCI D0 and wake. Its XHCI
`_DSW` body is empty. Calling it cannot establish that wake was armed.
TXHC lists D3C for D0 and D3. The Thunderbolt DMA engines and root
ports can reference the same resource. The opt-in trace now checks
the evaluated packages by ACPI handle after the EC handler connects.
Record the EC hub bit and the separate firmware D3C latch before any
transition. The latch cannot prove physical power. Keep shared resources
on until every owner has drained work and wake requirements are met.
On the P1 the opt-in trace matched all seven D3C references and both
controller power registers at offset 0x74. The control boot with tracing
disabled exposed neither set of properties. Both captures were made
while awake. A second capture spanning a real transition is still needed.

### Device dependencies for the wake test

Fedora enumeration identified these device paths. Capture each device’s
state before sleep. Verify the parent controller or bridge has returned
before its children resume transfers.

- [Input](0005-trackpad-i2c-hid-lynx.md) uses `I2C0.TPD0` for the Sensel
  trackpad and `I2C1.TPL1` for the ELAN901C touchscreen. AnathemaI2CHID
  now stops polling and interrupts, drains transfers, puts children to
  sleep and disables the controller. Wake checks controller access and
  resets the devices before restarting input. A failed restore leaves
  polling paused. The transfer tests passed on the host. Verify the
  [driver counters](../../tools/m27/p1/README.md#input-power-and-standby-profile)
  and fresh physical reports from each attached device on the P1.
- [Audio](0006-audio-alc287-tas2781-lynx.md) spans two power domains.
  The Realtek ALC287 uses HDA, while its two TAS2781 amplifiers share
  `I2C4.TAS` at 0x38 and 0x3f. The HDA function requirement alone cannot
  verify speaker recovery. AnathemaTAS registers for power callbacks
  only after successful firmware setup. Record the waiting-for-firmware
  state separately. Once operational, check mute before I2C4 power loss
  and restore both amplifiers before resuming playback.
- [Wi-Fi](0004-wifi-intel-be200-lynx.md) is the BE200 at `RP08.PXSX`.
  The D0 requirement with function byte 0x81 applies to the upstream
  RP08 bridge. The inventory has no separate entry for the endpoint.
  Check bridge and PCIe link recovery first, then card firmware health,
  scanning, association and traffic. Compare against a working connection
  on the same build before claiming reconnect.

## Implementation and validation sequence

1. **Observe the unmodified lid.** Load the EC and lid services with a
   reporting-only policy first. Keep hardware access serialized and bounded.
   Distinguish an unknown reading from open and closed. Test boot while open,
   closed, a failed read, contact bounce and a transition after wake. Verify
   actual sensor changes with the physical lid before enabling lid policy.
   Keep a separate recovery boot with `xlidopen` and wired access.
2. **Connect policy and wake.** Route stable changes through IOPM. Exercise
   a short user idle timeout, a disabled timeout and activity that cancels
   entry. Check lid, input, power button and a scheduled alarm individually.
   Confirm an armed wake source before quiescing. Abort entry on a pending
   wake, a failed prerequisite or a device that cannot resume. Restore any
   settings changed by tests.
3. **Implement low-power S0.** Check the running firmware's low-power idle
   interface, supported operations and device constraints. Coordinate with
   the root domain to quiesce user work and drivers. Stop display work,
   DMA, timers and polling that prevent deep idle. Retain wake-capable
   interrupts. Pair entry and exit notifications, unwind partial entry and
   account for elapsed time. Do not synthesize S3, skip device acknowledgments
   or remove the boot framebuffer guard just to make a sleep request succeed.
   Keep third-party graphics work in the separate private archive.
4. **Prove residency and recovery.** Record the same boot and session IDs,
   power source, entry reason, acknowledgment and wake events, independent
   platform residency counters and battery energy before and after. Compare
   against equal-length awake and display-only idle controls under the same
   load. Separate USB recovery power from battery-only measurements. Reject
   counter resets, reboots, immediate wakes and missing measurements.
5. **Exercise the integrated stack.** Repeat lid and timeout cycles on AC
   and battery, then a longer closed-lid drain test after short cycles prove
   safe. Require 16 CPUs and fresh HWP readbacks, restored display and
   keyboard, physical pointer input, wired recovery, wireless reconnect and
   traffic, audio state and a repeat of the Metal test. Record timeout
   deltas, thermal behavior and wake latency. Distinguish a pre-existing
   missing device function from a new resume regression.

## Evidence and stop conditions

Keep source revisions, artifact hashes, actual settings, recovery path and
one variable per boot in the private test record. Stop and roll back on a
lost display, input or recovery path, unbounded retry, hang or unexpected
power transition. Do not log network identifiers or credentials. Report
unsupported hardware and incomplete tests explicitly. Completion requires
both real triggers, sustained low-power residency, reduced measured drain
and successful wake on the physical machine.
