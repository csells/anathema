# 0006 — Real sound on Lynx: Realtek ALC287 + TI TAS2781 smart amp

Status: **Active — HDA/codec engines appear, no verified playback, reconciled 2026-12-29.**
The HD-audio path brings up ALC287 engines and controls; the TAS2781 speaker amp is
waiting on its firmware, and no playback or microphone capture has been tested yet. See
[Remainder](#remainder).

## The hardware (measured on Lynx)

- HD-audio controller: **Intel Meteor Lake-P HD Audio Controller `8086:7e28`**.
- Codecs on the HDA link:
  - **Realtek ALC287** (`0x10ec0287`), Lenovo subsystem `0x17aa2234` — headphone jack,
    internal mic, amp routing/control.
  - **Intel Meteor Lake HDMI** audio (`8086:281d`) — HDMI/DP audio out.
- **TI TAS2781 smart amplifier** on I2C (`TIAS2781:00`) — drives the internal **speakers**.
  This is the modern ThinkPad pattern: the HDA codec handles jack/mic, but the speakers are
  amplified by a separate I2C amp that must be configured (often with a DSP/calibration
  profile) for any speaker output.

macOS 27 has no driver for the Meteor Lake HDA controller, and even a working codec driver
produces no speaker sound without the TAS2781 brought up over I2C. So there are two
devices: the HDA path (controller + ALC287 codec) and the TAS2781 I2C amp.

## Goal

Headphone-jack output and internal-speaker output both work under macOS on Lynx (and the
internal mic), observed on hardware (hard line §2.4) — real audio, not a silent or
HDMI-only stand-in.

## What was built (evidence)

- **`AnathemaHDA` / `AnathemaALC`** (drivers submodule) bind the `7e28` controller and the
  ALC287 codec; audio engines and controls appear on hardware.
- **`AnathemaTAS`** (drivers submodule) is present for the TAS2781 amp but is waiting on
  its firmware/calibration profile.

## Milestones

1. **🟡 HDA + codec audit** — `AnathemaHDA`/`AnathemaALC` bind the `7e28` controller and
   ALC287; engines and controls appear. Confirm whether the speaker pins route to the
   TAS2781 (no direct codec amp).
2. **❌ Headphone-jack output via ALC287** — PCM out the headphone jack (the path that does
   not need the external amp), with jack detection; not yet tested (no playback verified).
3. **❌ TAS2781 I2C amp → speakers** — power, I2C register config and any required
   calibration/DSP profile over the LPSS I2C bus (shared with 0005). Firmware/profiles are
   fetched, never committed (hard line §2.2). `AnathemaTAS` is waiting on firmware.
4. **❌ Input + mixing** — internal mic capture (needs the Intel DSP), output switching
   (jack vs speakers), HDMI audio as a bonus.

## Remainder

- **Verify real playback** out the headphone jack, then internal-speaker output via the
  TAS2781, then mic capture — all on hardware, none yet tested (milestones 2–4).
- **TAS2781 firmware/calibration** acquisition and bring-up (milestone 3).
- **Survive sleep.** Audio state after a wake is part of the integrated sleep validation in
  [0007](0007-low-power-sleep.md).

## Notes

Shares the LPSS I2C bring-up with [0005](0005-trackpad-i2c-hid-lynx.md) and the
one-macOS-at-a-time boot constraint. No security relaxations expected.
