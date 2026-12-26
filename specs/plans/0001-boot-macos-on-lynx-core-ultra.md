# 0001 — Boot macOS 27.3 on Lynx (Core Ultra 7 165H)

Status: **Active** — started 2026-12-25; the **macOS 27.3 desktop now comes up on
Lynx** (2026-12-26). Milestones 1–3 reached and 4 substantially: the 27.3 root is
installed to the internal 512 GB SSD (Samsung MZVL8512, `nvme0n1`: ESP `p1`, APFS
`p2`), boots from that internal disk, mounts its APFS root, runs launchd, reaches the
**login window with a live clock**, accepts the account password, and draws the **full
Finder desktop** (wallpaper, menu bar, Dock) — seen over AMT video across two boots and
again after a lock/unlock. Evidence: AMT screenshots this session; `boot.log` +
`kernel-prev.log` on the ESP (pulled over the stable Fedora SSH, see memory
`lynx-autonomous-access`); `AnathemaFBMem` deviceMemory lines in the kernel log.

**What it took, and what is NOT yet solved** — the desktop needs, on top of the merged
loader work: (a) a `_LID → Return(One)` DSDT patch in the loader (this branch) so the
internal panel is not disabled; (b) two experimental build switches, `M27_FBMEM=1`
(give the boot GPU the GOP framebuffer as deviceMemory) and `M27_NODGPUFB=1` (keep a
framebuffer off the outputless NVIDIA dGPU), both in step 70 on this branch; and (c)
**three out-of-band binary patches to `xkc.bin` that relax security checks** — a
keystore session-uid check and the ACM isTRM/isHIDRM enrollment gates (see
[Security relaxations](#security-relaxations) and the Remainder). Those three patches
are applied to the deployed collection by hand and are **not in the repo**. The desktop
at the login window drew **single-core (`cpus=1`) and very slow** (≈2 min to unlock,
beach-balls on menus); the `cpus=` cap has since been **removed and macOS boots to the
login window on all 16 cores with no kernel panic** (2026-12-26), though a logged-in
multi-core desktop under load is not yet confirmed. **Wi-Fi and the built-in trackpad do
not work**; stability over time, sleep and a hands-off cold boot are untested. Loader
changes live on `agent/core-ultra-boot`, not yet merged to `main`.

## Goal

Get a real macOS 27.3 (26C62) desktop booting on **Lynx** — a Lenovo ThinkPad P1
Gen 7, Intel Core Ultra 7 165H (Meteor Lake) — installed to its empty internal SSD,
using the anathema loader. Then upstream the Core Ultra loader changes so any Core
Ultra PC benefits. Core Ultra is ❌ in [PROGRESS.md](../../PROGRESS.md) today; this
plan is the first machine to change that.

## Where we are

- **Desktop reached.** macOS 27.3 boots from the internal SSD to the Finder desktop,
  on all the steps between: kernel start (22 processors), APFS root mount, launchd,
  daemons, login window, password, desktop. Verified over AMT video.
- **Disks (note vs the original plan).** macOS landed on `nvme0n1` (the 512 GB Samsung
  MZVL8512): `p1` ESP, `p2` APFS. Fedora now lives on `nvme1n1` (the 1 TB Samsung 990
  PRO). The two NVMe nodes can swap names between boots — identify by model. The ESP
  carries the loader, `xkc.bin`, boot args (`xargs.txt`) and the `xlidopen`/`xnosmt`
  markers; BootOrder is Fedora-first, so macOS is reached by `efibootmgr -n <macOS>`
  then reboot, and any later reset returns to Fedora.
- **Still broken / untested:** slow software compositing; multi-core now reaches the
  login window (all 16 cores, no panic) but a usable logged-in desktop under load is
  unconfirmed; Wi-Fi (Intel **BE200**,
  `8086:272b`, Wi-Fi 7 — newer than our Intel driver covers); the built-in trackpad
  (I2C ELAN901C `04f3:413b` + Sensel SNSL002D `2c2f:002d` — the kexts match, but
  `AppleUserHIDDrivers` crashes at launch); graphics acceleration (software
  compositing only); battery/EC; sleep; long-run stability; a hands-off cold boot.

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
| Force `_LID` to `Return (One)` in the DSDT (marker `\anathema\xlidopen`) | this branch | A PC laptop's `_LID` reads the Embedded Controller, for which we install no ACPI region handler, so it aborts; macOS then treats the lid as closed and disables the only (internal) display, and WindowServer aborts before login. `acpi::patch_lid_open`, called from `main.rs`. No security relaxation. |

## Milestones (acceptance = booted it and saw it)

1. **✅ Kernel starts on Core Ultra.** Evidence: commits below; warm-reset report +
   kernel log on the stick; `docs/hardware.md` row.
2. **✅ Root device mounts / userspace begins.** APFS root on `nvme0n1p2` mounts,
   `/sbin/launchd` runs as pid 1, daemons start. Evidence: `boot.log` + `kernel-prev.log`.
3. **✅ Login window, then desktop.** Login window with a live clock; the account
   password unlocks; Finder, menu bar and Dock draw. Evidence: AMT screenshots this
   session (two boots + a lock/unlock). Needed the `_LID`, `M27_FBMEM` and
   `M27_NODGPUFB` changes on this branch plus the three out-of-band `xkc.bin` patches.
4. **🟡 Installed to the internal SSD.** 27.3 is installed to `nvme0n1` and boots from
   that internal disk (no stick). **Not yet** a hands-off cold boot: BootOrder is
   Fedora-first, so macOS is selected with `efibootmgr -n` then reboot. Acceptance
   still open: a cold boot straight to the desktop with no Fedora-side trigger.
5. **Device support (open).** Each tracked as its own PROGRESS.md row when it works.
   - **Keyboard:** 🟡 PS/2 keyboard + TrackPoint kexts attach (`AnathemaPS2`); typing
     over the KVM reached the desktop, built-in keys not separately confirmed.
   - **Trackpad:** ❌ I2C kexts match (`AnathemaI2CHID`: ELAN901C, Sensel SNSL002D) but
     `AppleUserHIDDrivers` crashes at launch (SIGBUS in the recompiled dyld init).
   - **Wi-Fi:** ❌ chip is Intel **BE200** (`8086:272b`, Wi-Fi 7); the Intel backend
     stops at AX210/AX211 (gen3/MLD), so BE200 needs new driver work.
   - **Accelerated graphics, battery/EC, sleep:** ❌ / untested.
   - **Speed / cores:** 🟡 the `cpus=` cap has been removed and macOS boots to the login
     window on all **16 cores** (xnosmt topology, SMT siblings off) with **no kernel
     panic** (2026-12-26, seen over AMT video; the live ESP `xargs.txt` is now the
     all-cores config, `cpus=4` kept as `xargs.txt.cpus4`). Still to confirm: a
     logged-in desktop under load on 16 cores, the per-core online count from the kernel
     log, and whether 16 cores actually fixes the ~2-minute unlock / beach-balls.

## Remainder (open work carried forward)

- **Confirm the multi-core desktop is usable:** the `cpus=` cap is removed and the login
  window now draws on all 16 cores with no panic; still unverified is a logged-in
  desktop under load (unlock the account over the PiKVM keyboard and measure), the
  per-core online count (kernel log via the anxlog double-boot), and whether 16 cores
  removes the ~2-minute unlock and the beach-balls that the earlier `cpus=1` run showed.
- **Fold the three security-relaxing `xkc.bin` patches into the tree** (see below) or
  replace them with a cleaner mechanism (loader verified-byte-patch, or the trust-cache
  / keystore work) so a built collection reaches the desktop without a hand patch.
- **Narrow `AnathemaFBMem` to the Intel iGPU (vendor `0x8086`).** The booted build
  still lets the kext act on the NVIDIA dGPU (`0x10de`) — leftover from an experiment,
  not needed once `M27_NODGPUFB=1` keeps a framebuffer off that GPU.
- **`AnathemaFBMem` is Lynx-specific:** the framebuffer base (`0x80800000`) is hard
  coded; read it from the loader's GOP record before this helps another PC.
- **Trackpad:** find why `AppleUserHIDDrivers` crashes at launch (recompiled userspace
  dyld init, `__os_security_config_init`), the same class of m27aot launch crash tracked
  elsewhere.
- **Wi-Fi:** a BE200 backend, or confirm whether an AX-class M.2 card is an option.
- **A hands-off cold boot**, sleep/wake, and a long-run stability check.
- **`AnathemaFBMem` lives in `tools/m27/kext-local/`,** not the drivers submodule; it
  needs a pull request to `summythq/anathema-drivers` and a new pin before release.

## Security relaxations

Per the repo's hard line 5, the changes that relax a security check:

- **`xkc.bin` binary patches (out-of-band, NOT in the repo).** Reaching the desktop
  needed three byte patches to the deployed kext collection: a keystore session-uid
  check and the ACM `isTRM`/`isHIDRM` enrollment gates, each forced to pass. They are
  applied by hand to the ESP copy. They must be disclosed wherever they land in the
  tree.
- **MDS/TAA setup skipped** on Intel processors the kernel does not know — already
  disclosed in commit `443ea822` and in PROGRESS.md.
- **`_LID → Return(One)` (this branch): no security relaxation.** It only reports the
  lid as open; stated in the code and commit.

## Approach

> **Update 2026-12-26:** milestones 2–3 are done — the root mounts and the desktop
> comes up. The build route below is the one that produced the installed system; the
> live work has moved to the Remainder above (make it usable, fold in the patches,
> Wi-Fi, trackpad). The rest of this section is kept as the record of how the root was
> built and booted.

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
