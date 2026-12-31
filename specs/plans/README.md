# Plans

Forward-looking work plans. Live status of the whole project stays in
[PROGRESS.md](../../PROGRESS.md); a plan is the slower-moving "how we get there" for one
effort. Archive a finished plan under `archive/` with a status line that says when it
finished and where any remainder went.

These plans are the ThinkPad P1 Gen 7 ("Lynx") line of work: boot (0001, done), then the
"faked, should be real" items from the hardware inventory — GPU present (0002), CPU power
management (0003), Wi-Fi (0004), trackpad (0005), sound (0006) — and low-power sleep
(0007). Each replaces an expedient stand-in with a real driver for Lynx's actual hardware.
They share one constraint: on-hardware bring-up needs Lynx boots, and Lynx runs one macOS
instance at a time, so the hardware test cycles serialize.

## Active

| Plan | Purpose | Status |
|---|---|---|
| [0002 — GPU acceleration (Meteor Lake Xe-LPG)](0002-gpu-acceleration-lynx-meteor-lake.md) | Drive the integrated GPU (`8086:7d55`) to a GPU-composited Metal desktop. | Private driver demonstrated page flips and Metal 16/16. App coverage, cadence and sleep open |
| [0003 — Real CPU power management (Meteor Lake)](0003-cpu-power-management-meteor-lake.md) | Native Intel HWP / Speed Shift + turbo on the Core Ultra 7 165H. | HWP enabled + validated 16/16; topology + resume-reapply open |
| [0004 — Real Wi-Fi: Intel BE200 (Wi-Fi 7)](0004-wifi-intel-be200-lynx.md) | Bring up the real Wi-Fi card (`8086:272b`), retiring the USB dongle. | Attaches, firmware ALIVE; scan/associate open |
| [0005 — Real trackpad: Sensel I2C-HID](0005-trackpad-i2c-hid-lynx.md) | The built-in `SNSL002D` precision touchpad. | Attaches but reported no input during a physical test |
| [0006 — Real sound: ALC287 + TI TAS2781](0006-audio-alc287-tas2781-lynx.md) | HDA + ALC287 for jack/mic, TAS2781 I2C amp for speakers. | Engines appear; playback/speakers/mic open |
| [0007 — Lid, idle timeout and low-power sleep](0007-low-power-sleep.md) | Lid / idle-timeout suspend and resume via low-power S0 (the firmware offers no ACPI S3). | Lid transitions and display timeout observed. System suspend and wake open |

## Archived

| Plan | Outcome |
|---|---|
| [0001 — Boot macOS 27.3 on Lynx (Core Ultra 7 165H)](archive/0001-boot-macos-on-lynx-core-ultra.md) | Finished 2026-12-29 — macOS 27.3 installs to the internal SSD and boots to a usable Finder desktop on all 16 cores; device support carried to 0002–0007. |
