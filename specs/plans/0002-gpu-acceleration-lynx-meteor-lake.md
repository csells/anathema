# 0002 — GPU acceleration for macOS 27 on Lynx (Meteor Lake Xe-LPG)

Status: **Active** — started 2026-12-26. The **goal (a GPU-composited Metal desktop on
`8086:7d55`) was demonstrated live on 2026-12-28, but by a different route than this plan
assumes, and it is NOT yet reproducible from the repo.** The real perf ceiling was the
lack of GPU acceleration on the Meteor Lake iGPU (`8086:7d55`, Xe-LPG). Chris directed
"full send on GPU" (2026-12-26), "tackle the hard part first."

### Reconcile 2026-12-28 — goal demonstrated live, remainder is reproducibility

Booted and seen (hard line §2.4): macOS 27.3 on Lynx composites the desktop **on the GPU**,
not in software. A live `sample` of WindowServer (pid verified) during Mission-Control
animation showed the final composite path `WS::Updater::UpdateDisplays → CDDisplay::render_update
→ CompositorMetal::composite → MetalContext::EndUpdate → -[NVMTLCommandBuffer waitUntilCompleted]
(NVMTLDriver) → __psynch_cvwait`, with **zero** `CompositorSW`/`SWContext`/`layer_blit`
samples. WindowServer ran 15 min+ with no crashes; the desktop came up hands-off on a cold
boot. Evidence (WindowServer samples at the live and cold-boot desktops, plus AMT login/desktop
captures) retained with the agent run, outside the repo.

Deviations from this plan, which the plan text below does not yet reflect:
- The working present path is **not AnathemaMetal + our i915 transport** (Blocker A/B below).
  It is the upstream **WTLIntelGfx** stack: **XeGfx** core (i915-derived, `renderD128`,
  GuC) + **XeGfxAccel**/**XeGfxIntelFB**/**XeGfxAGDC** + the **NVMTLDriver** Metal plugin
  backed by **Mesa ANV**, with an injected x86_64 `libLLVM.dylib` AIR→SPIR-V reader. So the
  plan's "keep AnathemaMetal, skip WTLIntelGfx's Metal plugin" decision was reversed in
  practice; AnathemaGA/AnathemaAccel/AnathemaFB (the device-less stand-ins) are not on the
  working path.
- The crux that unblocked it was **CoreDisplay IOPresentment**, which the loader's `fix40`
  patch forces OFF (sets `CoreDisplay::UseIOPresentment()` to always-false) plus a vendor
  byte = `01` (unknown). The working build **undoes fix40** (`UseIOPresentment` runs its
  real logic) and sets the vendor byte `01→02` (integrated), re-signs the x86_64 shared
  cache ad-hoc (4 KiB pages), and sets CoreDisplay prefs `useIOP`/`useIOP_onIG = true`.
  **This relaxes a CoreDisplay security/vendor gate** (§2.5) and must be called out in any
  commit/PROGRESS entry that lands it.
- Final-scanout caveat: the composite is on the GPU, but the last copy to the Intel panel
  (head 4, via the IOP pipe) is a **CPU memcpy**, inherent because `nvAccelIopFlip` gates
  the zero-copy flip on an `NVRMNVDAFramebuffer` metaCast that `XeGfxIntelFramebuffer`
  (an `IONDRVFramebuffer` subclass) cannot pass. Eliminating it = native Intel page flips,
  separate work. So "full GPU usage" holds for **compositing**, not for the panel present.
- Startup latency: a discrete **NVIDIA dGPU** (`10de:28b9` at PCI `1:0:0`, real hardware,
  no macOS driver) makes WindowServer's `GPUWranglerWaitForPublish` time out after 60.003s
  every cold boot before the desktop paints. Fix is an opt-in Lynx-only PCI enumeration
  filter (`lynx_nodgpu=1`) in `AnathemaPCIRoot`; **held as a separate experimental patch,
  not in this branch.**

**Reproducibility is the open remainder (see the Remainder section / outstanding work):**
the `--gpu` build path (`anathema-core`/`anathema-rootapply`) does not yet reproduce the
live config — it generates the cache changes but `rootapply` skips only fix39, leaves stale
`useIOP=false` keys on a previously-applied tree, writes no CoreDisplay plist on a fresh
GPU install, and installs `AnathemaMetal.bundle` rather than the NVMTLDriver/ANV/AIR stack;
legacy `m27-apply`/`guest/apply.sh` still write both CoreDisplay keys false. The boot-arm
display-pipe daemon and the `lynx_nodgpu` filter are not in the deploy path either. Until a
clean generated tree deploys and boots to the composited desktop with no hand steps, this is
demonstrated, not reproducible.

## Goal

Accelerated Metal on Lynx's integrated GPU, so WindowServer composites on the GPU and
Metal apps run on it — using Apple's real Metal.framework over Anathema's own
clean-room Metal→Vulkan layer, Mesa's Intel Vulkan driver (ANV), and our own kernel
driver for the GPU. No Apple Intel GPU driver exists in macOS 27 for any Intel
generation, so the whole below-Metal stack is ours.

## What we already have (evidence)

- **Metal layer — done, MIT, on `main`** (`tools/m27/metal`, PRs #323/#329):
  `AnathemaMetal.bundle`, a Metal.framework plugin that turns Metal objects into
  Vulkan and translates AIR shader bitcode → SPIR-V (its own `air2spv`). Conformance
  tested (0 wrong pixels) on an HP Raptor Lake (Xe-LP). **We do not need the
  community projects' encumbered Metal plugins / metal2vulkan.**
- **Vulkan-on-Intel — experimental, xe-shaped** (`agent/intel-xe`): a Mesa `anv`
  patch whose kernel shim `src/intel/common/anathema/intel_anathema.c` answers Linux
  **xe** KMD calls routed to a kext **AnathemaXe** (Xe-LP) via an "AnathemaGPU" user
  client. Ran once on HP `8086:a7ad`. Not signed, not in any image.
- **Display/presentment stand-ins on `main`**: `AnathemaAccel` (IOAccelerator),
  `AnathemaGA` (device-less display pipe with a per-surface mark/held-transaction:
  `heldTx`/`heldMark`/`heldAt`, `AnaScanout.h` copy/flip), `AnathemaAGDC` (AGDC).

## The two blockers

### Blocker A — Xe-LPG kernel bring-up (the hard part / long pole)

Our anv path and AnathemaXe target **Xe-LP** and are **xe-shaped**. Lynx's `7d55` is
**Xe-LPG**, a newer tile, and — confirmed on the real machine — Linux binds **`i915`**
to it, not xe:

> `00:02.0 VGA … Meteor Lake-P [Intel Arc Graphics] [8086:7d55] (rev 08)` ·
> `Kernel driver in use: i915` · `[drm] Found meteorlake … display version 14.00
> stepping C0` · two GTs (GT0 render, GT1 media) · GuC `mtl_guc_70.bin` **v70.83.0**,
> HuC `mtl_huc_gsc.bin` 8.5.4, GSC `mtl_gsc_1.bin`, DMC v2.23 · GuC submission + SLPC
> + RC enabled; i915 1.6.0.
>
> PCI/MMIO (from `lspci -vv`, for the probe kext): **BAR0 16 MB MMIO** @
> `0x4268000000` (register + GGTT window; GGTT at BAR0+8 MiB on Gen12), **BAR2
> 256 MB** @ `0x4210000000` (LMEMBAR aperture; MTL stolen at LMEMBAR+8 MiB), MSI
> (1 vector), PASID/ATS/SR-IOV/Resizable-BAR (Root Complex Integrated Endpoint).

**Decision: port Linux's existing i915 driver to XNU — do not reimplement it.**
Linux already has a mature, proven Meteor Lake driver (i915), and WTLIntelGfx has
already run it on `7d55`-class hardware under macOS. Anathema's house style is exactly
this — port Linux/BSD driver source (`AnathemaWiFi` from Linux `iwlwifi`, `AnathemaEM`
/`AnathemaRGE` from OpenBSD, `NVClean` from NVIDIA's open kernel modules); the hard
line is "no Tahoe binaries," not "no Linux source." So:

- **Port the unchanged upstream i915 driver** (via FreeBSD's `drm-kmod`, pinned at a
  known commit) on a **FreeBSD-kernel-API + LinuxKPI-on-XNU shim**. All the Meteor
  Lake GPU bring-up — GuC submission (`mtl_guc_70.bin` v70.83.0; mandatory, no
  execlist fallback), both GTs (GT0 render, GT1 media), GGTT (BAR0+8 MiB), PPGTT,
  forcewake/RC6/power, display — **comes from upstream i915 for free**. The real work
  is the shim, and **WTLIntelGfx already wrote it (BSD-2, reusable) and ran it on
  Meteor Lake**.
- **Userspace:** Mesa ANV's **i915 backend** (softpin + execbuffer2) over our own
  thin i915-ioctl-over-IOKit transport (replacing WTLIntelGfx's PolyForm Darwin
  libdrm). Our existing `intel_anathema.c` xe/VM_BIND shim was built for a from-scratch
  xe-style driver we are **not** writing, so it is set aside for this route. Keep
  **AnathemaMetal** on top unchanged; skip all of WTLIntelGfx's non-commercial
  Metal/plugin/translator pieces.
- **Reimplement only the small encumbered bits** (WTLIntelGfx's PolyForm
  dma-buf/sync_file GPL-avoidance shims). License diligence on i915/drm (largely
  Intel-MIT with a GPL drm core; FreeBSD already redistributes it, and we already port
  GPL driver code like iwlwifi) is a task, not a blocker.
- `xe` (the newer KMD, VM_BIND) is the alternative; i915 wins for MTL because it is
  the proven, WTLIntelGfx-validated path for this chip.

This cuts the scope from "write a Meteor Lake GPU driver" (multi-person-year) to "port
an existing one on a shim that already exists for this chip."

### Blocker B — the `build --gpu` WindowServer compositor crash (cross-machine)

When Metal compositing is switched on (IOPresentment), WindowServer loses the Vulkan
device while submitting work and crashes; the desktop never composites on the GPU on
any machine. PROGRESS: "the cause of the submit failure is not confirmed yet."
**Our architecture is already correct** (device-less pipe + mark/held, an `AnaVk::lost`
flag set on `VK_ERROR_DEVICE_LOST`, a `lost → MTLCommandBufferErrorTimeout`
conversion). The residual crash needs a **fresh crash log**, diagnosed against the
ArcXe checklist (below). Cleanest repro is likely QEMU + Venus (host GPU via
virtio-gpu), needing no Intel hardware.

## Reusable OSS (verified on GitHub, Dec 2026)

Same "bring-your-own-stack" pattern as Anathema (Linux KMD → Mesa Vulkan → Metal
plugin → WindowServer compositing). We mine only the **permissive** parts; our own
MIT Metal layer means we skip every project's non-commercial Metal plugin/translator.

| Repo | GPU | Use to us | Licence of the useful parts |
|---|---|---|---|
| `ctytech/arcxe` | Arc DG2 discrete (xe) | **Blocker B**: device-lifetime discipline, IOAccelerator/AGDC glue, sandbox/clock/futex ANV-on-macOS adaptations | **MIT** |
| `watchthelight-labs/WTLIntelGfx` | **Meteor Lake incl. `7d55`** + Arrow Lake (i915) | **Blocker A**: LinuxKPI-on-XNU shim (VM/no-DMAP, sched/ck_epoch RCU, newbus/PCI/MSI, devfs clone nodes, OSKextRequestResource firmware), MTL stolen-mem/GuC specifics, i915 UAPI glue, staged-bring-up safety harness | shim/harness **BSD-2**; i915 glue + two LinuxKPI fixes **MIT** |
| `nullmoth/nvidia-macos-driver` | NVIDIA | spec/reference for the macOS Metal-plugin ABI (already cited in `tools/m27/drivers/IGPU.md`) | PolyForm-NC — **study only** |

**Do NOT copy** (non-permissive): all `plugin/`, `kexts/XeGfx{Accel,AGDC}`,
`xkpi/src/dmabuf/` (GPL-avoidance dma-buf/sync_file — must reimplement clean-room),
the base Darwin `*-macos.patch`, `translator/`.

## Hard caveats

- **Both references target macOS 26 (Tahoe), not 27.** Every private-ABI offset
  (AGDC vtable slots, IOPresentment transaction block, IOSurface/Metal offsets) is
  build-specific and must be **re-derived for 27**. Copy ArcXe's fail-closed vtable
  verification pattern (`arcxe_agdc_class_check`) for a moving ABI.
- **`7d55` has zero owner-verification anywhere.** Every "Metal runs on Meteor Lake"
  report is a tester on a fork, on macOS 15/26. Known open defects: a CPU-rendezvous
  kernel panic (I-116, unsolved), the IOMMU/VT-d DMA path unimplemented (needs
  `DisableIoMapper`), frames **copied not page-flipped** (slow), MTL stolen memory
  must never be CPU-mapped through a BAR (`Wa_22018444074`, hangs the machine).
- **Security relaxations** the community stacks need (and we must account for in our
  trust-cache/AMFI story): unsigned/ad-hoc-signed kexts + Metal bundle; AMFI library
  validation is the specific gate on WindowServer loading our Metal plugin. Any such
  relaxation is disclosed per hard-line #5.

## Sprints

1. **Blocker B — compositor crash** (cross-machine win; architecture already in
   place). Capture a fresh `build --gpu` crash log (QEMU + Venus if it reproduces
   there). Diagnose against the ArcXe checklist: is `AnaVk::lost` atomic (ours is a
   plain `bool`; ArcXe's is atomic and also checked in allocation paths)? are all
   pending timeline/event waiters released on loss? is present gated on clean
   completion everywhere? does the kext revoke a hung client's context per-process
   (ArcXe `client-job-timeout-ms` = 5 s) without downing the GPU? Fix the specific
   residual.
2. **Blocker A — port upstream i915 to XNU** (the hard part). Stand up the
   LinuxKPI/FreeBSD-KPI-on-XNU shim + `drm-kmod` i915 (building on WTLIntelGfx's BSD-2
   shim), staged to a store-dword readback and GuC submission on `7d55`; then ANV's
   i915 backend over our IOKit transport, then AnathemaMetal on top.

## Spike results (2026-12-26) — architecture locked, scope clarified

The spike (hardware probe + source deep-reads + reading our own code) settled the
architecture:

- **Port upstream i915, don't reimplement** (see the Blocker A decision above). Linux
  i915 already drives Meteor Lake; WTLIntelGfx already ran it on `7d55` under macOS on
  a BSD-2 LinuxKPI-on-XNU shim. The GPU hardware bring-up comes from upstream for free.
- **Userspace = ANV i915 backend (softpin).** Mesa ANV's **i915** backend is softpin +
  execbuffer2 (its `vm_bind` hooks are no-ops); we feed it i915 ioctls over an IOKit
  transport. (ANV's `xe` backend is the VM_BIND one our old `intel_anathema.c` targeted;
  that route is set aside — it needed a from-scratch xe-style driver we are not writing.)
- **No `AnathemaXe` exists to extend.** The repo's only GPU kernel driver is NVClean
  (NVIDIA); its `gpuclient.cpp` is a reusable *protocol* pattern but its backend is
  NVIDIA RM. This is why we port i915 rather than grow a non-existent Intel driver.
- **XNU platform deviations** WTLIntelGfx already solved and we inherit: map buffers via
  a dedicated ioctl, not `mmap(2)`; a syncobj/sync-file substitute for ANV's hard
  implicit-sync requirement; `GET_PCIINFO` for Darwin libdrm enumeration.
- **UAPI contract ANV's i915 backend needs** (the kext must answer, from Mesa `main`):
  `GETPARAM` (HAS_EXECBUF2/EXEC_SOFTPIN/EXEC_FENCE_ARRAY/EXEC_ASYNC/EXEC_CAPTURE/
  EXEC_TIMELINE_FENCES/WAIT_TIMEOUT, CHIPSET_ID, REVISION, CS_TIMESTAMP_FREQUENCY,
  MMAP_GTT_VERSION≥4); `QUERY` (ENGINE_INFO, TOPOLOGY_INFO+GEOMETRY_SUBSLICES,
  MEMORY_REGIONS → one SYSTEM region, no DEVICE, selecting the integrated path);
  `GEM_VM_CREATE/DESTROY` + `GEM_CONTEXT_CREATE_EXT` (ENGINES/VM/RECOVERABLE);
  `GEM_CREATE_EXT` with MEMORY_REGIONS(SYSTEM)+SET_PAT (no SET_CACHING on MTL),
  `GEM_MMAP_OFFSET` (WB/WC), `GEM_USERPTR`, `GEM_CLOSE`, `PRIME_HANDLE_TO_FD`;
  `GEM_EXECBUFFER2` (plain, softpinned, NO_RELOC) carrying syncobj FENCE_ARRAY /
  EXECBUFFER_EXT_TIMELINE_FENCES; the DRM `drm_syncobj` family; implicit dma-buf sync.
  Porting i915 supplies all of this natively — this list is the acceptance contract.

## Spike — next executable step (the read-only probe)

Items 1 (UAPI contract) and 2 (architecture) are settled above. The remaining spike
step proves the port touches the hardware before committing to the full bring-up:

**Stand up the shim + i915 to the read-only-probe stage (WTLIntelGfx stages 1–3) on
Lynx.** Get the LinuxKPI/FreeBSD-KPI-on-XNU shim + `drm-kmod` i915 loading under macOS
27 far enough to bind `7d55` and read GMD_ID, engine/topology, GGTT, stolen and GuC
status — i.e. i915's own probe, not a hand-written reader. Reuse WTLIntelGfx's BSD-2
shim and its no-boot-load personality + staged (`sysctl`) bring-up + watchdog-to-panic
harness so a hang is a reboot, not a brick. Decide here whether to build on
WTLIntelGfx's shim directly or vendor `drm-kmod` + a fresh shim. Lynx boots macOS via a
one-shot `efibootmgr -n 0002` (returns to Fedora after), so this iterates without a
human. Success = i915's probe lines in the macOS kernel log pulled over Fedora SSH.

## Build setup (port execution)

- **Base:** build on WTLIntelGfx's shim (Chris's call, 2026-12-26). Clone at
  `~/src-anathema-gpu/wtl` (scratch, off-repo).
- **Build host:** a macOS **27.2.1** machine (current SDK, `Kernel.framework` headers
  present); arm64, cross-building the **x86_64** kext (`-arch x86_64`, as WTLIntelGfx
  already does). This also validates the port against macOS 27, not 26.
- **Compile contract** (`harness/score.py` → `tools/link.sh`): drm sources from
  `~/src/xe-src/drm-kmod` (@ `c16de0f`, 6.14), Linux KPI from
  `~/src/xe-src/freebsd/sys/compat/linuxkpi` (`LINUXKPI_VERSION=61400`), GPL-file
  replacements + i915 glue from the `xkpi/` overlay. The full Linux kernel tree is
  **deferred** — score.py's includes come from drm-kmod + FreeBSD LinuxKPI + overlay;
  fetch `linux` only if the compile demands it. Link needs `~/src/xe-src/linux-firmware/
  mtl_guc_70.bin` + `LICENSE.i915` and WTLKcAbi at `~/src/kcabi`.
- **First milestone — REACHED (2026-12-26):** the full Linux i915 driver + LinuxKPI
  shim **compiles to x86_64 objects against the macOS 27 SDK, 422/422** (drm 81, i915
  276, ttm 11, dmabuf 7, lkpi 35, shim 11). Build host `csells-mini-m4` (M4 Mac mini,
  macOS 27.2.1, arm64 cross-building x86_64). **Only porting fix needed:** regenerate
  WTLIntelGfx's checked-in `shim/gen/*_if.h` from the cloned FreeBSD tree —
  `awk -f freebsd/sys/tools/makeobjops.awk <sys/.../X_if.m> -h` for each of bus/device/
  pci/pci_iov/pcib/backlight/fb — because their frozen copies used an older
  `KOBJOPLOOKUP` convention than `main`'s `kobj.h`. (Deps at `~/src/xe-src`; build at
  `~/src-anathema-gpu/wtl`.)
- **Link — REACHED (2026-12-26): `XeGfx.kext` built** — `Mach-O 64-bit kext bundle
  x86_64`, 4.3 MB, at `~/src-anathema-gpu/wtl/out/XeGfx.kext`. Structurally sound:
  static `OSBundleLibraries` (com.apple.kpi.bsd/iokit/libkern/mach/unsupported,
  IOPCIFamily, AppleACPIPlatform), `mtl_guc_70.bin` in Resources, and a **no-boot-load
  personality** (`IOProviderClass=IOResources`, `IOResourceMatch=XeGfxArm`) so it never
  auto-loads — it arms via `sysctl` stages, GPU binding happens later.
  - KPI split of the 111 undefineds: **65 kernel-provided, 0 ABI clashes, 46
    shim-provided** — zero clashes means WTLIntelGfx's `xnu-allow.txt` fully covers this
    driver's XNU bindings.
  - **How the KPI check was satisfied (arm64 mini has no x86_64 KC):** pulled the
    x86_64 27.3 kernel + `System.kext` from Lynx's **KDK `k_26C60`**
    (`/home/claude/m27pipe-26C62/kdk/`) to `~/src-anathema-gpu/kdk/`, ran `nm -gjU` →
    24,477 exported symbols → seeded `kpi_split`'s cache as a dict
    (`~/.cache/xegfx/kpi-<build>.json`, `full:true`) and linked with `NO_LINKCHECK=1`.
- **KC integration — REACHED (2026-12-26): `XeGfx.kext` links into Anathema's full boot
  collection on Lynx's build tree, 0 new unresolved symbols, 0 new clashes.** The boot
  collection `xkc.bin` is linked by `tools/kcbuild.py`, driven on Lynx by the (locally
  fbmem/nodgpu-modified) `tools/m27/r273/pipeline/70-stick-portable.sh`
  (`fbmem-cycle.sh` is the deploy driver; KDK273 = `/home/claude/m27pipe-26C62/kdk/k_26C60`,
  `S=/home/claude/m27pipe-26C62/stick`, overrides in `$S/ext_ovr`). What it took and the
  two corrections to the earlier mapping:
  - **`XeGfx` MUST be added as a kcbuild ROOT** (not excluded). `kcbuild.py` selects the
    *dependency closure over the roots* (kcbuild.py:263), so a non-root with nothing
    depending on it is **left out** of the collection. It stays inert anyway because its
    `IOResourceMatch=XeGfxArm` personality never matches at boot — inert via
    non-matching, not via exclusion. (Done by appending `org.watchthelight.XeGfx` to the
    kcbuild root list after `$FBMEM_ROOT`, and `cp -R XeGfx.kext $S/ext_ana/` before the
    kcbuild call — a reversible injection, reverted after the test.)
  - **Drop `AppleACPIPlatform` from `XeGfx`'s `OSBundleLibraries`.** `nm -u` shows XeGfx
    has **zero ACPI imports** (it's a pure `IOPCIDevice` driver: IOService 197, IOPCIDevice
    7, IOMemoryDescriptor 4, IOInterruptEventSource 1). Left in, kcbuild's closure would
    pull Apple's `AppleACPIPlatform.kext` from the KDK, conflicting with the collection's
    `AnathemaACPIPlatform`. After the drop it depends only on `com.apple.kpi.*` +
    `IOPCIFamily`, all in the collection.
  - **Result:** `kexts selected: 84 (65 with code)` (was 83/64, i.e. +XeGfx), the
    `UNRESOLVED symbols (3)` list is the *same* pre-existing deferred-AMFI set (nothing
    from XeGfx), and the built `xkc.bin` contains `org.watchthelight.XeGfx` (×4) +
    `XeGfxResident` (×3). The candidate `$S/xkc.bin` was built **but NOT deployed** (the
    ESP is written only by `fbmem-cycle.sh` step 3, which also transplants the 3 security
    patches; not run this session).
- **Boot-arg auto-probe — IMPLEMENTED (2026-12-26).** The WTLIntelGfx stage trigger is a
  **`sysctl`**, but Lynx's macOS has no SSH/shell/mouse, so `sysctl debug.xegfx_stage` is
  unreachable. Added a boot-arg path in `shim/src/xnu/xg_kext.cpp`: `_start` reads
  `PE_parse_boot_argn("xegfx_stage", …)` and, if set, schedules `xg_run_to(N)` (the same
  stage loop the sysctl uses, extracted into a shared helper) via a `thread_call` 8 s
  after load, logging the run + per-stage results with `IOLog`. Rebuilt via `tools/link.sh`
  (XeGfx.kext 4.37 MB, `_PE_parse_boot_argn` is a clean undefined, resolved from the KDK
  kernel). Also dropped `AppleACPIPlatform` from the **source** `kext/Info.plist`. Re-linked
  into the collection: **still 84 kexts, 0 new unresolved** (`PE_parse_boot_argn` resolves).
- **Deployed + booted on real `7d55` — REACHED (2026-12-26): boot-safe.** Transplanted the
  3 security patches into the XeGfx candidate (`fbmem-cycle.sh` step-2 logic: keystore
  session-uid `0xaafa14` + two ACM gates `0xa1b876`/`0xa1b92e`), backed up the deployed ESP
  `xkc.bin` (`/home/claude/xkc.deployed.prexegfx.backup`, md5 `758400d6`), deployed the
  XeGfx collection (md5 `2d3530a9`) to the macOS ESP, added `xegfx_stage=2` to `xargs.txt`
  (backup `xargs.txt.prexegfx`), and booted. **macOS reached the login window (9:47) on all
  16 cores with XeGfx loaded and the stage-1–2 probe armed — no watchdog panic, no kernel
  panic, full GUI up.** So the ported Linux i915 driver loads in the macOS 27 boot
  collection on the real Meteor Lake GPU and does not break the boot. (NVMe node names swap
  between boots — identify the macOS disk by the `ESP`-labeled vfat p1 + apfs p2, not by
  `nvme0n1`.)
- **Stage-1–2 probe EXECUTED and VERIFIED on the real `7d55` — REACHED (2026-12-26).**
  Two bugs had kept `_start` from ever running in the prelinked collection, so the earlier
  "boot-safe" boots loaded XeGfx but never ran a line of it:
  1. **No `OSBundleRequired`.** Every other Anathema collection kext has `OSBundleRequired
     = Root`; XeGfx's `Info.plist` had none, so the kernel did not keep it in the boot set.
     Added `OSBundleRequired = Root`.
  2. **Circular personality.** XeGfx's one personality matched `IOResourceMatch=XeGfxArm`,
     a resource only its own `_start` publishes — and with no `kmutil` on Anathema nothing
     ever loads the kext to run `_start`. Changed the match to **`IOResourceMatch=IOBSD`**
     (a resource the kernel publishes at boot — the root-mount matching waits on it), so
     `XeGfxResident` matches at boot, the kext loads, and `_start` runs. Also added
     unconditional `IOLog`s in `_start`/`XeGfxResident::start` so the capture is conclusive.
  Captured via a **low-risk BootNext double-boot** (no macOS-first, no BIOS escape): the
  loader writes the previous boot's RAM msgbuf to ESP `kernel-prev.log` at each macOS boot
  start, and the msgbuf at phys `0x600_0000` **survives an intervening Fedora boot**, so
  macOS-A (probe) → AMT warm-reset → Fedora (`efibootmgr -n 0002`) → macOS-B dumps A's log.
  A's `kernel-prev.log` shows, in order:
  `[4.04] XeGfx: _start entered (kmod loaded at boot)` ·
  `[4.04] _start xegfx_stage boot-arg found=1 value=2` ·
  `[4.04] XeGfxResident::start matched provider IOResources at boot` ·
  `[12.04] boot-arg xegfx_stage=2 — running the staged probe` ·
  `[12.05] xegfx: vm: vmap selftest 0` ·
  `[12.05] boot-arg probe done — reached stage 2 (results 1,1,0,0,0,0,0)`.
  So **stage 1** (shim init + the `vm_vmap` selftest i915 needs for its first GGTT setup)
  and **stage 2** (`xg_probe`: maps the GPU's BAR0 MMIO uncached and reads real registers —
  device-id/revision/`GGC`, BAR layout, `GMD_ID` graphics+display version, the pipe-A
  display regs `TRANSCONF`/`PLANE_*`, the boot-framebuffer **GGTT PTE**, and the PCH TCO
  watchdog) both returned success on the live Meteor Lake GPU, with no watchdog stall and
  no panic; macOS continued to the login window. This is the first log-confirmed execution
  of the ported i915 driver touching the real `7d55`'s registers. Deployed collection md5
  `7bf1995e` (`xegfx_stage=2 -v`); rollback = `xkc.esp.preIOBSD.backup` on Lynx.
  WTL scratch-clone commit `ebe593c`.
- **Stage 3 EXECUTED and VERIFIED on `7d55` — REACHED (2026-12-26).** Same capture; A's log
  at `xegfx_stage=3` added, after stages 1–2: `iGPU 8086:7d55 stolen base 0x0 size 0 MiB
  (i915 reads GGC/LMEMBAR on this IP)` · `no IOMMU, DMA addresses are physical` · the ported
  **FreeBSD newbus/PCI tree built on XNU** — `root0`→`pcib0`→`pci0`→`hostb0` (8086:7d01 host
  bridge) and **`vgapci0` state 30 attached to the GPU `8086:7d55` class 030000**, with the
  **`drmn0` child created** (state 10, not yet bound — that is stage 4's drm driver) plus the
  8086:7e02 ISA bridge; devclasses root/pcib/pci/hostb/vgapci/drmn listed ·
  `probe done — reached stage 3 (results 1,1,1,0,0,0,0)`. No panic, reached login window. So
  config-space newbus enumeration and the vgapci attach to the live GPU work; the drm node is
  in place for stage 4.
- **Stage 4 EXECUTED and VERIFIED on `7d55` — i915 + GuC bring-up on real hardware
  (2026-12-26).** `xegfx_stage=4`; A's log, after stages 1–3:
  `stage 4 boot framebuffer move: status 1, surf 0xfdc00000 -> 0x80000000, size 0x2328000,
  pages 9000 (reclaimed)` (boot FB relocated out of the GuC area) ·
  `[drm] Got Intel graphics stolen memory base 0x0, size 0x0` ·
  `drmn0: [drm] xegfx: display left alone (compat.linuxkpi.i915_xegfx_no_display)` ·
  `[drm] Skipping GT1 (Standalone Media GT) - MEI driver not available on FreeBSD` (expected) ·
  `drmn0: successfully loaded firmware image 'i915/mtl_guc_70.bin'` ·
  `GT0: GuC firmware i915/mtl_guc_70.bin version 70.83.0` ·
  **`GT0: GUC: submission enabled`** · `GT0: GUC: SLPC enabled` · `GT0: GUC: RC enabled` ·
  **`[drm] Initialized i915 1.6.0 for drmn0 on minor 0`** · `XeGfx: ran 57 sysinit_set entries` ·
  newbus now `drmn0 state 30 driver drmn` with `drm0`/`drm128` render nodes ·
  `boot surface GGTT 0x80000000 + 36864000 reserved: 0` ·
  `probe done — reached stage 4 (results 1,1,1,1,0,0,0)`. No GPU hang/wedge/panic (the only
  errors in the log are the pre-existing ThinkPad ACPI EmbeddedControl handler errors),
  macOS reached the login window. **So the ported Linux i915 brings up the live Meteor Lake
  GPU under macOS 27: GuC 70.83.0 loaded, GuC submission + SLPC + RC enabled on GT0, i915
  1.6.0 initialized, render nodes created.** This is the core of Blocker A working on the
  metal. Captures preserved off-box at `~/src-anathema-gpu/captures/xegfx_stage{3,4}_7d55.log`.
- **Stages 5 + 6 EXECUTED and VERIFIED on `7d55` — the GPU executes submitted commands
  (2026-12-26).** `xegfx_stage=6` (runs 1→6 in one boot); i915/GuC came up again
  (`GT0: GUC: submission enabled`, `Initialized i915 1.6.0`), then
  `boot-arg probe done — reached stage 6 (results 1,1,1,1,1,1,0)`. **Stage 5**
  (`xg_exec_check` → `xg_i915_exec`, 2 s timeout) returns 1 only if **every** GT0 engine
  accepts and *completes* a submitted GuC request (`ex.done == ex.engines`, else −62).
  **Stage 6** (`xg_store_check` → `xg_i915_store`, 2 s) returns 1 only if **every** engine
  executes an `MI_STORE_DWORD_IMM` and the driver **reads back the written dword correctly**
  (`sd.ok == sd.engines`, else −5). Both returned 1, with no engine hang/wedge/reset. So the
  ported i915 is **running real command submission on the live Meteor Lake GPU via GuC and
  the GPU is writing memory as commanded** — command execution works end to end on GT0. The
  per-engine timings/readback values are in the `XeGfxExec`/`XeGfxStore` IORegistry
  properties (not the msgbuf); the aggregate `gResult` tuple is the proof. Capture at
  `~/src-anathema-gpu/captures/xegfx_stage6_7d55.log`.
- **FULL staged bring-up (1–7) VERIFIED on `7d55` with per-engine data — REACHED (2026-12-26).**
  Added per-engine `IOLog`s to `xg_exec_check`/`xg_store_check` and ran `xegfx_stage=7`
  (`xg_accel_claim` sets `nmxgpu-claimed` + `registerService`). Capture:
  `stage5 exec engine rcs0: 447187 ns, err 0` · `bcs0: 103219 ns, err 0` ·
  `ccs0: 105479 ns, err 0` · `stage6 store engine rcs0: got 0x58670000, err 0` ·
  `bcs0: got 0x58670101, err 0` · `ccs0: got 0x58670204, err 0` ·
  `boot-arg probe done — reached stage 7 (results 1,1,1,1,1,1,1)`. So **three GT0 engines —
  render (`rcs0`), blitter (`bcs0`), compute (`ccs0`) — each accepted a GuC-submitted
  request, completed it sub-millisecond, and executed an `MI_STORE_DWORD_IMM` whose tagged
  value (`0x5867…`) was read back correctly (`err 0`)** on the live Meteor Lake GPU, no
  hang/wedge/panic. The whole kernel-side chain is now verified end to end on real hardware:
  kext load → MMIO probe → newbus/vgapci → i915 1.6.0 + GuC 70.83.0 submission → per-engine
  requests → store-dword readback → accel claim. Captures at
  `~/src-anathema-gpu/captures/xegfx_stage{3,4,6,7}_7d55.log`.
- **Next — userspace (reuse-first; see "Reuse-first research" below).** The kernel driver
  works; the remaining arc to a GPU-drawn desktop is all userspace/compositor and
  multi-session, and most of it is **copyable from MIT/BSD sources** rather than new code:
  Mesa **anv** (i915 backend) over the XeGfx render node using WTLIntelGfx's **MIT** transport
  patches, the display/AGDC/compositor side ported from **ArcXe (fully MIT)**, **AnathemaMetal**
  (already ours, MIT, device-agnostic), and the WindowServer fence-ordering fix (Blocker B) so
  the Lynx desktop stops rendering in software.

## Reuse-first research (2026-12-26)

Three parallel deep-research passes (OSS compositor survey; Anathema's own GPU/compositor
map; Mesa-anv-transport + web/forum RE) agree on a **copy, don't clone** path. The headline
correction: WTLIntelGfx's *transport* was wrongly assumed PolyForm — it is **MIT/BSD-2** and
directly reusable; only its Metal plugin and accel/AGDC/FB **kexts** are PolyForm
(NullMoth-derived). Full clones were made off-repo for study (ephemeral `/tmp`; WTL also lives
permanently at `~/src-anathema-gpu/wtl`, which is what we build XeGfx from).

**Component sourcing (license-checked):**

| Layer | Base | License | Action |
|---|---|---|---|
| anv↔i915 transport (userspace) | WTL `libdrm-xegfx.patch` (`xf86drm_xegfx.c`, ~388 lines: full dma-buf/sync_file emulation via pipe read-ends) + `mesa-xegfx.patch` (6 anv hooks) | **MIT** | vendor ~verbatim |
| Mesa/libdrm build flags | WTL `build_mesa.sh`/`build_libdrm.sh` (`-Dvulkan-drivers=intel`, LLVM off, host-clc first) | **BSD-2** | reuse |
| Darwin mmap glue `drmNmxMmap/Munmap` | WTL (PolyForm) | re-derive (~50 lines, struct known) | rewrite |
| kernel map/fence helpers | WTL `xg_i915_map.c`, `xg_drm_sync.c` | **MIT** | port into XeGfx |
| accelerator + AGDC + IOPresentment pipe | **ArcXe** `arcxe_metal.h`, `arcxe_agdc_class.h` (+ `arcxe_agdc_class_check()` runtime vtable verifier), `arcxe_pipe.h` (type-4 pipe, scanout table, `PLANE_SURF`/`PLANE_SURFLIVE` flip) | **MIT** | port; re-derive 26C62 layouts |
| Intel framebuffer (class name must contain "Intel") | ArcXe `ArcXeIntelFramebuffer` / our `AnathemaFB`+`hw_intel.cpp` | MIT/ours | extend |
| Metal | AnathemaMetal (already ours) | **MIT** | reuse as-is (device-agnostic) |
| device-loss atomic-flag discipline | ArcXe `axm_vk.c`/`AXMCommands.m` (`lost` flag, Timeout-then-AccessRevoked, check-before-submit/wait) | **MIT** | copy |
| crash/watchdog *findings* only | nullarc `BUGS.md` (B-15/B-22/B-30/B-45/B-08), WTL issues | PolyForm | study, re-implement for GuC |

**The anv transport contract** XeGfx's render node must answer: report driver name `"i915"`
from `DRM_IOCTL_VERSION` (this is what selects anv's i915 backend over xe); implement
`GET_PCIINFO` (drm-kmod declares but doesn't implement it); `I915_GETPARAM`
(CHIPSET_ID/REVISION/**HAS_EXEC_SOFTPIN**=true — softpin mandatory on Gen12), `I915_QUERY`,
GEM create/context/execbuffer2/mmap_offset/wait, syncobj + prime; plus **four custom `'N'`
ioctls** (`0x40` mmap pins GEM pages into the task via IOMemoryDescriptor, `0x41` munmap,
`0x42`/`0x43` export/import sync_file). A kext can't `mmap(2)` or make fds — hence the custom
ioctls and the userspace pipe-fd sync_file emulation.

**Gotchas already surfaced (don't re-discover):** (1) force host-visible BOs to
`cached_coherent` (WB snooping) — XNU keeps RAM write-back regardless of requested mode; WC
BOs silently lose 64-byte cache lines (WTL N-238). (2) drm-kmod disables GuC
(`#ifndef __FreeBSD__`) — force `i915_enable_guc=3` (already known from bring-up). (3) futex
shim is **unneeded on macOS 27** (`os_sync_wait_on_address`/`wake_by_address` are native).
(4) AGDC class size is a hard version gate — **do not hardcode 0x110**; derive for 26C62 and
refuse to attach on mismatch (ArcXe `_class_check` / WTL `agdc-lock` branch). (5) WindowServer
gets a read-only `/dev/dri` open and can't ioctl the node — route its ioctls to the
accelerator's IOKit user client via `IOConnectCallScalarMethod` (MIT routing in
`xf86drm_xegfx.c`).

**Blocker B is a fence-ordering race, and repro needs no Intel hardware.** The crash class
(`SkyLight CompositorMetal::composite → MetalContext::StartComposite → __assert_rtn`, GPU 0%
while CPU spikes) is WindowServer scanning out a surface the GPU is still drawing because its
flip can't be ordered after a Vulkan fence. Fix (NullMoth article + WTL `xe-zerocopy-flip`
branch): **force a submit-wait at composite commit inside WindowServer only**
(`commitAndWaitUntilSubmitted`), dropping per-frame pipelining there. Repro on **QEMU + Venus**
cross-machine — so Milestone 1/2 proceed in parallel with Lynx, off the shared test box.

**macOS 27 (26C62) re-derivation is the one unavoidable new chunk** (every reuse source
targets macOS 15/26; none has booted 27): AGDC class size + the `IOGraphicsAccelerator2` vtable
(17 pure-virtual required slots + ~84 slots ordered from our KDK 26C60's `IOAcceleratorFamily2`,
names cross-referenced against a shipping vendor driver) via `ipsw kernel cpp`; re-verify
IOSurface symbols; `authorizeTask` needs entitlement `com.apple.private.gpuwrangler` or the
`agdc_entitle` boot-arg. ArcXe's runtime verifier makes a wrong guess fail safe.

**Staging:** WTL issue #24 proved full stack (stages 1–7 + Metal + accelerated desktop) on our
exact `7d55` under VFIO/QEMU passthrough — the proven, disposable-VM-compatible path; we have
real Lynx hardware and have already gone further (live-metal kernel bring-up).

## Milestones

3. ✅ **DONE (2026-12-26)** — Spike: shim + upstream i915 bind `7d55` and read its
   identity/topology on Lynx under 27 (stages 1–3 verified on real hardware).
4. ✅ **DONE (2026-12-26)** — i915 GT bring-up on `7d55`: GuC 70.83.0 loaded, submission +
   SLPC + RC enabled, per-engine store-dword readback (`rcs0`/`bcs0`/`ccs0`, stages 4–7
   verified, results 1,1,1,1,1,1,1), no hang/panic.
1. Fresh compositor crash captured and root-caused (Blocker B) — on **QEMU + Venus**
   (no Intel hardware), signature + fence-ordering confirmed.
2. Compositor crash fixed (commit-wait-at-composite + ArcXe device-loss discipline); a
   GPU-composited desktop on any machine. *Parallelizable with 5, off the shared test box.*
5. ✅ **DONE (2026-12-27)** — anv (i915 backend) runs real GPU command buffers on Lynx's
   `7d55` through the ported i915 — vendor WTL MIT transport patches, re-derive the
   `drmNmxMmap` glue, implement the four `'N'` ioctls + `GET_PCIINFO` + `"i915"`
   `DRM_IOCTL_VERSION` in the XeGfx render node.
   - **Proven end to end on real hardware (2026-12-27):** `xgprobe` (x86_64, cross-built on
     the mini at `~/src/xe-userland/exercise/xgprobe`) ran live on lackos in the pre-hang
     window and exited 0. Observed: `/dev/dri/renderD128` present (XeGfx render node at
     `xegfx_stage=4`; `ioreg` `XeGfxResident` active; `xegfx-fbmove` stage-4 surf move ok),
     `drm version i915 1.6.0`, `device 0x7d55 rev 8 softpin 1`, engines `class 0/1/4`
     enumerated, **context create → map → execbuffer → wait → readback matched** on both the
     render ring (`0x58670000`) and the copy ring (`0x58670001`) → "all rings stored their
     value". So the full transport — userspace anv/libdrm (XeGfx transport) → XeGfx render
     node (`'N'` ioctls + `0x40/0x41` map + `0x42/0x43` fences) → real `7d55` Gen12 engines
     executing GPU command buffers with verified readback — works on the real GPU. **Scope:
     this proves GPU command execution, NOT the composited desktop (that is Milestone 6).**
     Userspace build details (macOS 27, `~/src/xe-userland`): `libdrm.2.dylib` with the MIT
     transport (`xf86drm_xegfx.c`) + Anathema clean-room `drmNmxMmap/Munmap`; full Mesa
     **`libvulkan_intel.dylib`** (anv, Vulkan 1.4.363, `mesa-xegfx.patch` hooks); Homebrew
     LLVM 23 + SPIRV-LLVM-Translator on Mesa 26.3, expat enabled. Kext side: `xg_fd.c`
     dispatches `'N'` + `GET_PCIINFO`, `xg_i915_map.c` the `0x40/0x41` map/unmap, `xg_drm_sync.c`
     the `0x42/0x43` fences, `"i915"` the stock `DRM_IOCTL_VERSION`.
6. ◖ **In progress (2026-12-27)** — Display/present on the real engine → GPU-composited
   Metal desktop on Lynx. Cross-tree source map (2026-12-27) pinned the concrete seam:
   - **Already real (or can be):** AnathemaFB owns the live Gen12 plane via
     `intelScanoutRAM` (RAM-backed GGTT alias, adopt-only — `hw_intel.cpp:488`), and the
     AnathemaMetal plugin (`tools/m27/metal/`) is a device-agnostic Vulkan client that
     `dlopen`s the ICD (`runtime/vk.mm:40`, `gate.m:120`), so WindowServer's Metal
     **compositing** runs on the real `7d55` once the installed ICD is anv on XeGfx's
     `renderD128` (now proven, Milestone 5). Compositing lands in an IOSurface
     (`texture.mm:308`), not a scanout.
   - **The gap = present.** `AnathemaGA.cpp` `dp_performTransaction→dp_show→dp_flip`
     (`:1349/1217/1099`) presents by CPU-copying into the scanout RAM or a GGTT alias — no
     real GPU op — and its completion stamp is **faked** (`em_writeStamp`/`em_waitForStamp`
     `:644/664` report "already reached").
   - **The real requirement (reconciled with hardware):** the ~98s wedge is NOT at the
     present stamp (hardware: `em_waitForStamp` fires 0 times) — it is inside Apple's
     `IOAccelDisplayPipeTransaction2` **activation**, which wants a **type-2 GPU
     context / command channel** (device-less AnathemaGA rejects it, `0xe00002be`) to
     submit its setup/arm op, and blocks when there isn't one. So Milestone 6 needs
     AnathemaGA to expose a **real command channel (type-2 userclient + `IOAccelFIFOChannel2`)
     backed by XeGfx's proven engine**, so the activation op executes and the stamp
     advances — the present blit (CPU copy into AnathemaFB's live scanout RAM, or a
     `renderD128` blit) is the easy half; the real channel is the hard half.
   - **UPDATED 2026-12-28 (agent/core-ultra, synthEDID + d80bfc3 fixes, booted + on-box dmesg via apfs-edit, hard line §2.4) — the failure has MOVED past activation; the ~98s "blocks at activation" framing above is SUPERSEDED.** With the synthetic-EDID fix (see Milestone-6 note below / `anathema-gpu-metal-landscape` memory) the box no longer livelocks in CoreDisplay and no longer blocks at pipe activation: `newUserClient(type 4) -> IOAccelDisplayPipeUserClient2` **succeeds @102s** (ret 0), `type 33` IOAccelMemoryInfoUserClient @102.4s, WindowServer shapes ~N compositor AnaSurfaces @96s, and the box advances all the way to the **SecurityAgent login screen @106s**. **BUT the dmesg to the reset shows ZERO `anathema-dp`/`dp_performTransaction`/`dp_show`/`dp_flip` lines — WindowServer opened the pipe but NEVER submitted a present transaction before the box SILENTLY HARD-RESETS ~108s (no `.panic`, no fresh crash report, no kernel log after 106.4s).** A controlled stable-software-build boot (AGDP-only, no accelerator) logs the IDENTICAL keystore `sel:31 uid-1` error at the same point yet SURVIVES to a stable login screen (240s+), so the reset is NOT the keystore and NOT CoreDisplay — it is specific to the full accel stack (AnathemaFB-owns-display + AnathemaGA/XeGfx/AnathemaMetal matched). Since no AnathemaGA present ran, the fault is UPSTREAM of the display-pipe blit. **CONFIRMED by an `anametal=0` control boot (diagam0, same 20a84ec4 collection, Metal render OFF but the accel stack still owns the display): the box SURVIVES to a stable login screen (189s+), identical to the software build — so the fatal path is specifically the Metal compositor's GPU render of the first real login-UI content (AnathemaMetal→anv→XeGfx→`renderD128`→7d55) hanging the engine (an iGPU engine hang hard-resets the box; Milestone 5 proved ONE anv execbuffer completes, but the compositor's real render pass does not).** A secondary suspect is the **faked completion stamps** (`em_testEventUnlocked`/`em_waitForStamp` report "reached") letting WindowServer/CoreAnimation use a surface whose real GPU work never completed. (Also: even anametal=0 never runs AnathemaGA `dp_show`/`dp_flip` — WindowServer opens the type-4 pipe @102s but submits no transaction — so the CPU-copy present path is unexercised in both configs.) **So the M6 "real command channel" is still the target, but the IMMEDIATE gating question is now: what exactly executes (or hangs) on the 7d55 at ~107s when the compositor renders real UI — not "what blocks at activation".**
   - **Ownership:** AnathemaFB stays the sole owner of the Gen12 plane + GGTT; XeGfx is
     reduced to a render/blit **client** on `renderD128` (both trees currently rewrite the
     same `GSM`/`PLANE_SURF` — they must not co-own the plane).
   - **Next (gating RE), REVISED 2026-12-28 for the moved failure:** the box no longer
     blocks at activation, so the first question is now **what executes/hangs on the 7d55 at
     ~107s**. Concrete next diagnostic (one boot): capture at uptime ~104-107s, just before
     the silent reset — (a) `/usr/bin/sample WindowServer` and `sample` of the
     `com.apple.coreanimation.render-server` thread (is it mid-GPU-submit/wait, or idle?);
     (b) `ioreg` of XeGfx/`renderD128` + AnathemaGA engine/submission counters (did any GPU
     command get issued?); (c) a Metal-off control (`anametal=0` in xargs, keep
     AnathemaFB+synthEDID) — if the box then survives to a stable login like the software
     build, that CONFIRMS the Metal/anv/XeGfx compositor render is the fatal path. Then, per
     the result, either fix the compositor-render/stamp path or build the real channel.
   - **Then build the transport (unchanged):** disassemble 26C62 `IOAccelDisplayPipeTransaction2`
     activation (binary in xkc.bin on Lynx; slot layout in `specs/`-external
     `~/src/kcabi/abi/graphics/*/IOAccelDisplayPipeTransaction2.vtable.txt`) for the minimum
     channel surface; export AnathemaFB's `intelScanoutRAM` pages as a shared buffer, a fence
     crossing the kext boundary, and a kernel-side submission path from AnathemaGA into
     XeGfx's engine (Milestone 5 proved userspace→`renderD128`; the display pipe runs in the
     kernel); replace the faked `em_*` stamps with real GPU completion.
   - Earlier framing: Display/AGDC/FB ported from ArcXe (MIT), 26C62 layouts re-derived
     behind the runtime verifier; AnathemaMetal + the fixed compositor.

## Security relaxations (running list)

- To be filled in as the work requires them (AMFI/library-validation for the Metal
  plugin; unsigned kext loading; any `DisableIoMapper`/VT-d-off requirement). Each
  disclosed here and in the commit per hard-line #5.
