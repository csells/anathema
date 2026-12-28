# 0006 — Real sound on Lynx: Realtek ALC287 + TI TAS2781 smart amp

Status: **Active** — started 2026-12-27. Audio on Lynx is untested/unimplemented under
macOS. This plan brings up real sound output (and input), which on this ThinkPad means
driving both the HD-audio codec and the separate I2C smart amplifier that feeds the
speakers.

## The hardware (measured on Lynx, 2026-12-27)

- HD-audio controller: **Intel Meteor Lake-P HD Audio Controller `8086:7e28`** (rev 20).
- Codecs on the HDA link:
  - **Realtek ALC287** (`0x10ec0287`), Lenovo subsystem `0x17aa2234` — headphone jack,
    internal mic, and amp routing/control.
  - **Intel Meteor Lake HDMI** audio (`8086:281d`) — HDMI/DP audio out.
- **TI TAS2781 smart amplifier** on I2C (`TIAS2781:00`) — drives the internal
  **speakers**. This is the modern ThinkPad pattern: the HDA codec handles jack/mic, but
  the speakers are amplified by a separate I2C amp that must be configured (and often
  loaded with a DSP/RCA calibration profile) for any speaker output at all.

## Why it doesn't "just work"

macOS 27 has no driver for the Meteor Lake HDA controller, and even a working HDA codec
driver produces **no speaker sound** without the TAS2781 amp being brought up over I2C.
So there are two devices: the HDA path (controller + ALC287 codec, reusing the community
layout-ID/verb approach) and the TAS2781 I2C amp (power, I2C config, calibration).

## What we already have (verify in milestone 1)

- `tools/m27/kext/AnathemaHDA` (+ `azalia` codec code) and `tools/m27/kext/AnathemaALC`
  — existing Anathema HD-audio driver + Realtek codec support. Milestone 1 establishes
  what codecs/controllers they bind and whether ALC287 + the `7e28` controller are
  covered.
- The LPSS I2C bring-up from plan [0005](0005-trackpad-i2c-hid-lynx.md) is shared
  infrastructure the TAS2781 amp needs.

## Goal

Headphone-jack output and internal-speaker output both work under macOS on Lynx
(and the internal mic), observed on hardware (hard line §2.4) — real audio, not a silent
or HDMI-only stand-in.

## Milestones

1. **HDA + codec audit.** Read `AnathemaHDA`/`AnathemaALC`: do they bind the `7e28`
   controller and the ALC287 codec, enumerate widgets, and expose an output? Identify the
   gap on Lynx. Confirm whether speaker pins route to the TAS2781 (no direct codec amp).
2. **Headphone-jack output via ALC287.** Bring up the HDA controller + ALC287 to get PCM
   out the headphone jack (the path that does not need the external amp), observed on
   hardware with jack detection.
3. **TAS2781 I2C amp → speakers.** Bring up the TAS2781 over the LPSS I2C bus: power,
   I2C register config, and any required calibration/DSP profile, so internal-speaker
   output works. Firmware/RCA profiles (if any) are fetched, never committed (hard
   line §2.2).
4. **Input + mixing.** Internal mic capture and the usual output switching
   (jack vs speakers), plus HDMI audio as a bonus if cheap.

## Notes

- Shares the one-lackos-at-a-time boot constraint; sequence against GPU / CPU / Wi-Fi /
  trackpad boots.
- No security relaxations expected.
