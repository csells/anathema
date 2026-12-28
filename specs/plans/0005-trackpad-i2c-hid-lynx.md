# 0005 — Real trackpad on Lynx: Sensel I2C-HID precision touchpad

Status: **Active** — started 2026-12-27. Lynx is driven over a KVM with a USB mouse;
the laptop's own trackpad is not yet working under macOS. This plan brings up the real
built-in touchpad (and the companion Elan HID) so Lynx is usable as a laptop — an
explicit part of the lackos mission.

## The hardware (measured on Lynx, 2026-12-27)

- Touchpad: **`SNSL002D:00` — a Sensel I2C-HID device**, HID VID/PID **`2C2F:002D`**,
  input name "SNSL002D:00 2C2F:002D Touchpad", on a **Synopsys DesignWare (Intel LPSS)
  I2C** bus, using the standard **HID-over-I2C** (precision-touchpad) protocol.
- A second HID on I2C: **`ELAN901C:00`** (`04F3:413B`), an Elan device (likely the
  TrackPoint/clickpad buttons or a second collection).
- Keyboard is handled separately (`AnathemaPS2` / `AnathemaI2CHID`); this plan is the
  pointing device.

## Why it doesn't "just work"

The touchpad speaks HID-over-I2C through an Intel LPSS I2C controller. macOS has no
driver for the LPSS I2C host nor for a generic I2C-HID device on a PC, so both the I2C
controller and the HID transport are ours. The HID report side (multitouch → cursor,
gestures) is standard once reports arrive.

## What we already have (verify in milestone 1)

- `tools/m27/kext/AnathemaI2CHID` — an existing Anathema I2C-HID driver. Milestone 1
  establishes whether it already binds an LPSS I2C controller and an I2C-HID device, and
  how far it gets on `SNSL002D` / `ELAN901C` on Lynx.
- `AnathemaPS2` — the existing PS/2 HID path, for reference on the IOKit HID plumbing.

## Goal

The built-in touchpad moves the cursor and clicks under macOS on Lynx, with
precision-touchpad multitouch (two-finger scroll at minimum), observed on hardware
(hard line §2.4). The Elan companion HID is bound or knowingly deferred.

## Milestones

1. **Attach path audit.** Read `AnathemaI2CHID`: does it match an Intel LPSS I2C
   controller (ACPI/PCI), walk the ACPI I2C child devices, and implement the HID-over-I2C
   descriptor/report protocol? Identify the gap to binding `SNSL002D` on Lynx.
2. **I2C controller + device enumeration.** Bring up the LPSS I2C host and enumerate the
   `SNSL002D` device from ACPI (address, the HID descriptor register), reading its HID
   descriptor on hardware.
3. **Report delivery → IOHIDPointing.** Fetch input reports (interrupt or polled) and
   feed them through the IOKit HID stack so the cursor moves and clicks register.
4. **Precision-touchpad features.** Two-finger scroll and basic gestures; bind or defer
   the `ELAN901C` companion. Confirm usable as a laptop trackpad on the panel.

## Notes

- This needs Lynx boots and shares the one-lackos-at-a-time constraint with the GPU /
  CPU / Wi-Fi work; sequence the boot tests.
- No security relaxations expected.
