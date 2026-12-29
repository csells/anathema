# 0001 — Boot macOS 27.3 on Lynx (Core Ultra 7 165H)

Status: **Finished (with remainder) — 2026-12-29.** The core goal is met: macOS 27.3
(26C62) installs to the ThinkPad P1 Gen 7's internal SSD and boots from it to a usable
Finder desktop on all 16 cores. The device-support milestone (M5) spun out into the
active plans [0002](../0002-gpu-acceleration-lynx-meteor-lake.md) (GPU),
[0003](../0003-cpu-power-management-meteor-lake.md) (CPU power management),
[0004](../0004-wifi-intel-be200-lynx.md) (Wi-Fi), [0005](../0005-trackpad-i2c-hid-lynx.md)
(trackpad), [0006](../0006-audio-alc287-tas2781-lynx.md) (sound) and
[0007](../0007-low-power-sleep.md) (sleep); those carry the remainder. The remaining
0001-specific items are in [Remainder](#remainder-open-work-carried-forward).

## Goal

Get a real macOS 27.3 (26C62) desktop booting on **Lynx** — a Lenovo ThinkPad P1
Gen 7, Intel Core Ultra 7 165H (Meteor Lake) — installed to its internal SSD, using the
anathema loader, and upstream the Core Ultra loader changes so any Core Ultra PC
benefits.

## What was achieved (evidence)

- **Kernel starts on Core Ultra.** The loader rewrites the MADT so Apple's kernel counts
  the x2APIC-only processors, applies a topology shim so a 16-core / 22-thread chip does
  not trip `x86_validate_topology`, and works around Meteor Lake xHCI 64-bit MMIO. See
  the loader-change table below.
- **Root mounts, userspace begins.** The APFS root on the internal SSD mounts,
  `/sbin/launchd` runs as pid 1, daemons start.
- **Login window, then desktop.** Login window with a live clock; the account password
  unlocks; Finder, menu bar and Dock draw. Later work took this to a GPU-composited
  desktop on all 16 cores with no kernel panic (see 0002 and 0003).
- **Installed to the internal SSD and boots from it.** 27.3 lives on the internal NVMe
  (ESP + APFS); no external stick is needed to boot.

The two experimental build switches this needed — `M27_FBMEM` (hand the boot GPU the GOP
framebuffer as device memory; now the `AnathemaFBMem` kext, bounded to the P1 Intel
console) and `M27_NODGPUFB` (keep a framebuffer off the outputless NVIDIA dGPU) — are in
the pipeline, and the `_LID → Return(One)` DSDT patch is in the loader
(`crates/anathema-xboot/src/acpi.rs`, `patch_lid_open`, marker `xlidopen`).

## Loader changes (the upstreamable Core Ultra fixes)

| Change | Why |
|---|---|
| List x2APIC-only processors as Local APIC MADT entries | Firmware lists CPUs only as MADT x2APIC (type 9); Apple's kernel counts only Local APIC (type 0) and panics `max_cpus_from_firmware not yet initialized` before IOKit. The loader rewrites the MADT behind a new XSDT. |
| Start Intel CPUs whose cores differ in thread count | 16 cores / 22 threads trips `x86_validate_topology`. The loader applies a Haswell CPUID spoof + flat topology (this relaxes MDS/TAA setup — a disclosed security relaxation; see below). |
| xHCI 64-bit register reads/writes as two 32-bit halves on Intel | Meteor Lake xHCI controllers mishandle 64-bit MMIO. |
| Halt and reset Intel xHCIs before the kernel starts | Hand the controller to the kernel in a known state. |
| Force `_LID` to `Return (One)` in the DSDT (marker `xlidopen`) | A PC laptop's `_LID` reads the Embedded Controller, for which no ACPI region handler is installed, so it aborts; macOS then treats the lid as closed and disables the only (internal) display, and WindowServer aborts before login. `acpi::patch_lid_open`. No security relaxation. Plan [0007](../0007-low-power-sleep.md) replaces this with a real EC/lid path. |

## Milestones (acceptance = booted it and saw it)

1. **✅ Kernel starts on Core Ultra.**
2. **✅ Root device mounts / userspace begins.** APFS root mounts, launchd runs, daemons
   start.
3. **✅ Login window, then desktop.** Login window with a live clock; password unlocks;
   Finder, menu bar and Dock draw.
4. **✅ Installed to the internal SSD and boots from it** (with remainder). 27.3 is
   installed to the internal NVMe and boots from it. The desktop-side arming is hands-off
   (a boot-time launch daemon). The firmware boot order is deliberately left
   "other-OS first" so a panic falls back to a recovery OS and out-of-band recovery stays
   available; macOS is selected with a one-shot `BootNext`. Flipping the default boot
   entry to macOS-first for a true power-on-to-desktop path is a minor remainder, gated on
   recovery being otherwise assured.
5. **➡️ Device support — carried to 0002–0007.** Keyboard (USB over the management KVM
   reached the desktop; built-in keys tracked with the trackpad work), trackpad (0005),
   Wi-Fi (0004), accelerated graphics (0002), CPU power management (0003), sound (0006),
   and sleep/wake (0007).

## Remainder (open work carried forward)

- **Fold or disclose the security-relaxing collection patches.** Reaching the desktop
  historically needed out-of-band byte patches to the deployed kext collection (a keystore
  session-uid check and the ACM enrollment gates). Their presence on the current boot
  needs independent confirmation; the current disclosures live in PROGRESS.md. Replace any
  remaining hand patch with an in-tree, disclosed mechanism (a verified-byte loader patch
  or the trust-cache / keystore work) so a built collection reaches the desktop with no
  hand patch. → tracked in PROGRESS.md security disclosures.
- **`AnathemaFBMem` generality.** The booted build bounds the helper to the P1 Intel
  console and the measured console base/geometry (publishing exactly `pitch × height`,
  36864000 bytes for 3840 × 2400). Reading the framebuffer base and geometry from the
  loader's GOP record for every PC, rather than the P1 console, is future generalization.
- **Flip the default boot entry to macOS-first** for a hands-off power-on-to-desktop,
  once recovery is otherwise assured (see milestone 4).
- **Built-in keyboard vs. the USB/KVM keyboard**: confirm the laptop's own keys with the
  trackpad work (0005).

## Security relaxations (hard line §2.5)

- **MDS/TAA setup skipped** on Intel processors the kernel does not know (a side effect of
  the Haswell CPUID spoof + flat topology) — disclosed here and in PROGRESS.md.
- **Collection byte patches (historical, out-of-band).** A keystore session-uid check and
  the ACM enrollment gates were forced to pass on earlier boots. Their presence on the
  current boot needs independent confirmation; disclosed in PROGRESS.md. They must be
  disclosed wherever they land in the tree.
- **`_LID → Return(One)` — no security relaxation.** It only reports the lid as open;
  stated in the code and commit. Superseded by a real EC/lid path in 0007.

## Upstreaming

The MADT, topology and xHCI loader changes are general Core Ultra fixes; they boot the
kernel on any Core Ultra PC (❌ in PROGRESS.md before this work). Keep the MDS/TAA
relaxation disclosed in the commit and in PROGRESS.md when upstreaming.
