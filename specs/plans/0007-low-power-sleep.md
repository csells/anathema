# 0007 — Lid, idle timeout and low-power sleep on the ThinkPad P1 Gen 7

**Active · 2026-12-29** · macOS 27.3 (26C62), Core Ultra 7 165H.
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
  system sleep. Check the built-in panel match separately.
- The opt-in low-power probe checks the Intel and Microsoft function masks
  and reads the P1's 8197 Hz system counter on demand. The host parser
  accepted the physical machine's LPIT and skipped its separate CPU
  counter. See the [measurement procedure](../../tools/m27/p1/README.md#low-power-s0-measurements).
- On AC with one-minute display and two-minute system timers the P1
  reported display states 4, 2, 0 and 4 at 0, 76, 151 and 215 seconds.
  The last sample followed restoration and a deliberate wake. The profiles
  matched afterward. The system counter stayed at zero, kernel sleep and
  wake timestamps were unchanged and no HWP resume occurred. Framebuffer
  ticks advanced between samples. Check the rate during a held low state
  separately. The display manager alone cannot establish panel power.
- The metrics build now reports enabled device constraints on the P1
  and the lid wake descriptor. The firmware table associates the lid with
  GPE 0x17 and uses a separate EC query event at 0x6e. Verify the runtime
  descriptor and path to the interrupt handler. Polling while awake
  cannot verify wake delivery. The probe leaves wake masks and device
  power states unchanged.
- Platform sleep remains open. The current ACPI platform expert only
  implements S3 entry. Its S3 wake-device and RTC setup is skipped on
  this firmware. A working lid sensor alone cannot wake a suspended CPU.
  Integrate a low-power S0 path with independent wake handling before
  advertising system sleep to IOPM.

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
