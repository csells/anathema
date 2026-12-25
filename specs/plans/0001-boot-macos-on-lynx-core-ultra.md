# 0001 — Boot macOS 27.3 on Lynx (Core Ultra 7 165H)

Status: **Active** — started 2026-12-25. Milestone 1 reached (kernel starts); the
live blocker is milestone 2 ("Still waiting for root device"). Loader fixes live on
branch `agent/core-ultra-boot`, not yet merged to `main`.

## Goal

Get a real macOS 27.3 (26C62) desktop booting on **Lynx** — a Lenovo ThinkPad P1
Gen 7, Intel Core Ultra 7 165H (Meteor Lake) — installed to its empty internal SSD,
using the anathema loader. Then upstream the Core Ultra loader changes so any Core
Ultra PC benefits. Core Ultra is ❌ in [PROGRESS.md](../../PROGRESS.md) today; this
plan is the first machine to change that.

## Where we are

- **Kernel starts (done this session).** With the loader changes below, Lynx reaches
  `Still waiting for root device` with all 22 processors running, Apple's NVMe driver
  up on both SSDs, and APFS/USB enumerated. Verified from the loader's warm-reset
  report plus a 132 KB kernel log pulled off the stick.
- **Not yet:** the root volume is not mounted, so boot stops before userspace. No
  login window, no desktop. Built-in keyboard/touchpad, Wi-Fi, accelerated graphics,
  and battery/EC are all unaddressed.

## Environment and control (how work happens)

See memory `lynx-autonomous-access` for the operational detail. In short: Lynx runs a
disposable Fedora on `nvme0n1`; `nvme1n1` (476.9 GB) is **empty** and is the macOS
target; Secure Boot is **off**. Control is autonomous:

- **SSH** `claude@192.168.4.77` (key, passwordless sudo) whenever Fedora runs — used to
  build, stage, write images, and trigger `sudo reboot`/`poweroff`.
- **AMT** (192.168.4.35, pre-OS only — it shares the one Wi-Fi radio, so it vanishes
  once Fedora owns the NIC) for firmware/boot-menu and power. AMT's redirection can see
  the internal panel, which firmware/GRUB render to; the GL-RM10 KVM's HDMI capture
  cannot (it only lights up after the OS GPU driver starts).

## Loader changes already made (branch `agent/core-ultra-boot`)

These are what got the kernel to start; they are the first deliverables to upstream.

| Change | Commit | Why |
|---|---|---|
| List x2APIC-only processors as Local APIC MADT entries | `0a47b26c` | Firmware lists CPUs only as MADT x2APIC (type 9); Apple's kernel counts only Local APIC (type 0) and panics `max_cpus_from_firmware not yet initialized` before IOKit. Loader rewrites the MADT behind a new XSDT. |
| Start Intel CPUs whose cores differ in thread count | `443ea822` | 16 cores / 22 threads trips `x86_validate_topology`. Loader applies a Haswell spoof + flat topology (relaxes MDS/TAA setup — a disclosed security relaxation). |
| xHCI 64-bit register reads/writes as two 32-bit halves on Intel | `7b67d06c`, `96beef4c` | Meteor Lake xHCI controllers mishandle 64-bit MMIO. |
| Halt and reset Intel xHCIs before the kernel starts | `ae222d36` | Hand the controller to the kernel in a known state. |

## Milestones (acceptance = booted it and saw it)

1. **✅ Kernel starts on Core Ultra.** Evidence: commits above; warm-reset report +
   kernel log on the stick; `docs/hardware.md` row.
2. **Root device mounts / userspace begins.** Boot a real 27.3 root on Lynx and get
   past `Still waiting for root device` into launchd. Acceptance: see launchd/early
   boot past root, captured from a console or log.
3. **Login window, then desktop.** Reach the macOS login window, log in, and see
   Finder + Dock. Acceptance: a screenshot of the login window and of the desktop.
4. **Installed to `nvme1n1`.** macOS 27.3 installed to the internal SSD and booting
   from it without the installer stick. Acceptance: a cold boot from `nvme1n1` to the
   desktop with the stick removed.
5. **(Stretch) Device support.** Built-in keyboard/touchpad, Wi-Fi, accelerated
   graphics, and battery/EC. Each tracked as its own row in PROGRESS.md when it works.

## Approach

Driving toward milestone 2→4. **No pre-built 27.3 root exists to reuse** (checked the
Mac-mini build host and all thread storage; the staged `*lynx*.img` are ESP-only test
sticks). Per Chris (2026-12-25): build it from scratch, autonomously, and deliver Wi-Fi
and the trackpad too — see memory `lynx-macos-mission`.

- **Build a 27.3 root via the Linux pipeline** (`docs/m27-linux.md`, `TAHOE=none`,
  `INSTALL=host`). Needs an x86_64 Linux host with `/dev/kvm` and ~170 GB free. Plan:
  use **Lynx's own Fedora** as the builder (Core Ultra CPU, ~928 GB free on `nvme0n1`,
  KVM, root via SSH) and land the output where it can be written to `nvme1n1`.
  - Inputs: KDK 26C60 (have `kdk.dmg`) + macOS 26C62 `SharedSupport.dmg` (`M27_DMG=apple`
    fetches from Apple). Pins in `pipeline/builds.conf`.
  - **Hybrid step:** step 40 (m27aot AOT recompile) needs an `aot_rt` runtime built with
    the **macOS SDK** — build it on the Mac mini (`m27aot --build-rt`) and pass via
    `AOT_RT_OBJS`/`$WORK/prebuilt/rt`. Everything else runs on the Linux host.
  - Stages: `00-preflight → 05 → 10 → 20 → 30 → 40 → 50 → 81 → 82 → 70`, then write the
    GPT target (`82`'s `pipe273.target.qcow2`) + loader ESP (`70`) onto `nvme1n1`.
- **Boot it on Lynx** with my Core Ultra loader on the ESP. Drive the boot via AMT
  (pre-OS) after `sudo reboot`. This replaces the earlier "reuse a stick as KVM virtual
  media" idea, which is unavailable (no built stick).
- **Diagnose "Still waiting for root device."** The kernel + NVMe + APFS are up, so the
  likely causes are: `boot-uuid`/`root-matching` not resolving to the APFS volume, a
  trust-cache/signature gate, or the APFS volume role/mount. Use the loader's report
  and `anxlog` to narrow it; compare against a known-good machine's boot args. This is
  the crux of the plan and gets its own diagnosis loop.
- **Reach the GUI, then install to disk.** Once userspace boots, the shipped installer
  stops at the login window; log in (or build with `M27_AUTOLOGIN=1`) and run
  `M27Installer.app` → `install-to-disk.sh` targeting `nvme1n1`. Note the installer app
  needs a working GUI session; if graphics do not come up on Core Ultra, fall back to a
  headless install path (script the `install-to-disk.sh` steps over SSH-into-macOS or
  from the installer's recovery shell) rather than blocking on the GUI.

## Risks and unknowns

- **Root-device gate may need a loader or trust-cache change**, not just args — the real
  work of milestone 2.
- **No accelerated graphics on Meteor Lake iGPU (`8086:7d55`)** may block the GUI
  installer; headless install is the fallback.
- **Built-in input and Wi-Fi don't work yet**, so first logins rely on USB input over
  the KVM and on AMT/SSH for control, not on the laptop's own devices.
- **Battery/EC:** the ACPI EC region has no handler, so expect battery/AC/hotkey errors;
  cosmetic for booting, but worth a driver later.

## Upstreaming

The branch `agent/core-ultra-boot` changes (MADT, topology, xHCI) are general Core Ultra
fixes. Once milestone 2+ confirms they are on the right track, open a PR to `main` so
other Core Ultra testers (currently ❌) can boot. Keep the MDS/TAA relaxation disclosed
in the commit and in PROGRESS.md.
