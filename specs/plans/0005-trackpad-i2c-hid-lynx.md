# 0005 — Real trackpad on Lynx: Sensel I2C-HID precision touchpad

Status: **Active — device attaches fully; contact/gesture needs physical presence,
reconciled 2026-12-29.** The built-in Sensel touchpad enumerates over I2C-HID and matches
all the way up to the multitouch device, with precision-touchpad geometry and five contact
slots. It produces no reports at rest, so actual finger contact and gestures must be
verified in person, and a startup pipeline assertion stays open until contact is observed.
See [Remainder](#remainder).

## The hardware (measured on Lynx)

- Touchpad: **`SNSL002D:00` — a Sensel I2C-HID device**, HID VID/PID **`2C2F:002D`**, on a
  Synopsys DesignWare (Intel LPSS) I2C bus, using the standard HID-over-I2C
  (precision-touchpad) protocol.
- A second HID on I2C: **`ELAN901C:00`** (`04F3:413B`) — likely the TrackPoint/clickpad
  buttons or a second collection.
- The keyboard is handled separately; this plan is the pointing device.

macOS has no driver for the LPSS I2C host nor for a generic I2C-HID device on a PC, so both
the I2C controller and the HID transport are ours. The HID report side (multitouch →
cursor, gestures) is standard once reports arrive.

## Goal

The built-in touchpad moves the cursor and clicks under macOS on Lynx, with
precision-touchpad multitouch (two-finger scroll at minimum), observed on hardware
(hard line §2.4). The Elan companion HID is bound or knowingly deferred.

## What was built (evidence)

- **`AnathemaI2CHID`** (drivers submodule) binds the LPSS I2C controller and enumerates the
  `SNSL002D` device from ACPI, reads its HID descriptor, and matches it through
  `AnathemaTrackpad` → `AppleMultitouchDevice`. The device reports precision-touchpad
  geometry (32767 × 32767) and **five contact slots**. This supersedes the earlier 0001
  state where `AppleUserHIDDrivers` crashed at launch — the trackpad now attaches cleanly.

## Milestones

1. **✅ Attach path audit** — `AnathemaI2CHID` matches the LPSS I2C controller, walks the
   ACPI I2C children and implements the HID-over-I2C descriptor/report protocol.
2. **✅ I2C controller + device enumeration** — the LPSS I2C host comes up and the
   `SNSL002D` device and its HID descriptor are read on hardware.
3. **🟡 Report delivery → multitouch** — the device matches `AppleMultitouchDevice` with
   five contact slots, but produces zero reports at rest; actual contact (finger down →
   report counters advance) needs a person at the laptop.
4. **❌ Precision-touchpad features** — two-finger scroll, gestures and pointer behavior
   need verification with real contact; bind or defer the `ELAN901C` companion.

## Remainder

- **Physical contact test (deferred to the operator).** With a finger on the pad, capture
  the touch-report counters before and after contact and confirm the cursor moves and
  clicks register. Do not infer that the pad works from the attach alone.
- **`HSTouchHIDService CreateTrackpadPipeline` startup assertion — OPEN.** This assertion
  fires at startup; it must **not** be treated as benign until real contact is observed and
  the pipeline is seen to deliver reports. Capture its context if it repeats under contact.
- **Gestures + the Elan companion** (milestone 4).
- **Survive sleep.** Pointer input after a wake is part of the integrated sleep validation
  in [0007](0007-low-power-sleep.md).

## Notes

Needs Lynx boots and shares the one-macOS-at-a-time constraint; the contact test is a
physical-presence item, so it is sequenced with the other deferred physical checks. No
security relaxations expected.
