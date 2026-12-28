# Plans

Forward-looking work plans. Live status of the whole project stays in
[PROGRESS.md](../../PROGRESS.md); a plan is the slower-moving "how we get there"
for one effort. Archive a finished plan under `archive/` with a status line
that says when it finished and where any remainder went.

## Active

| Plan | Purpose |
|---|---|
| [0001 — Boot macOS 27.3 on Lynx (Core Ultra 7 165H)](0001-boot-macos-on-lynx-core-ultra.md) | Take the ThinkPad P1 Gen 7 from "kernel starts" to an installed, booting macOS 27.3, and upstream the Core Ultra loader fixes. |
| [0002 — GPU acceleration for macOS 27 on Lynx (Meteor Lake Xe-LPG)](0002-gpu-acceleration-lynx-meteor-lake.md) | Drive Lynx's integrated GPU (`8086:7d55`) to a GPU-composited Metal desktop: i915-route Xe-LPG kernel bring-up and the WindowServer compositor-crash fix, reusing our own Metal layer. |
| [0003 — Real CPU power management on Lynx (Meteor Lake)](0003-cpu-power-management-meteor-lake.md) | Replace the Haswell CPUID spoof's dead power management with native Intel HWP / Speed Shift + turbo on the Core Ultra 7 165H, so "full performance" means real frequency scaling. |
| [0004 — Real Wi-Fi on Lynx: Intel BE200 (Gale Peak, Wi-Fi 7)](0004-wifi-intel-be200-lynx.md) | Bring up Lynx's real Wi-Fi card (`8086:272b`, discrete PCIe, not CNVi) so macOS has native wireless, retiring the USB RTL8153 dongle stand-in. |
| [0005 — Real trackpad on Lynx: Sensel I2C-HID touchpad](0005-trackpad-i2c-hid-lynx.md) | Bring up the built-in `SNSL002D` HID-over-I2C precision touchpad (and the Elan companion) so Lynx is usable as a laptop, not just over a KVM mouse. |
| [0006 — Real sound on Lynx: Realtek ALC287 + TI TAS2781 amp](0006-audio-alc287-tas2781-lynx.md) | Real audio out/in: the Meteor Lake HDA controller + ALC287 codec for the jack/mic, and the TAS2781 I2C smart amp for the internal speakers. |

These five are the "faked, should be real" items from the hardware inventory
(2026-12-27): GPU present (0002), CPU power management (0003), Wi-Fi (0004), trackpad
(0005) and sound (0006). Each replaces an expedient stand-in with a real driver for
Lynx's actual hardware. They share one constraint: driver bring-up needs Lynx boots,
and Lynx runs one macOS instance at a time, so the on-hardware test cycles serialize.

## Archived

_(none yet)_
