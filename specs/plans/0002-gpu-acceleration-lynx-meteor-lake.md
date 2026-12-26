# 0002 — GPU acceleration for macOS 27 on Lynx (Meteor Lake Xe-LPG)

Status: **Active** — started 2026-12-26. Lynx (ThinkPad P1 Gen 7, Core Ultra 7
165H) reaches the macOS 27.3 **desktop** (plan [0001](0001-boot-macos-on-lynx-core-ultra.md)),
but composites **in software** and is sluggish. The real perf ceiling is the lack of
GPU acceleration on the Meteor Lake iGPU (`8086:7d55`, Xe-LPG). This plan drives to a
**GPU-composited Metal desktop** on that iGPU. Chris directed "full send on GPU"
(2026-12-26), "tackle the hard part first."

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

**Decision (refined by the spike): extend Anathema's own `AnathemaGPU` driver; keep
the VM_BIND / ANV-xe-backend shim.** The "i915 vs xe" distinction in the research is
about *which Linux KMD a project ports* — WTLIntelGfx ports Linux **i915** unchanged,
so its userspace must speak the i915 UAPI (legacy softpin/execbuffer2). Anathema does
**not** port a Linux KMD: `intel_anathema.c` talks to a generic **`AnathemaGPU`** user
client that is **VM_BIND-shaped** (selector `AGPU_VM_BIND`, `struct agpu_vm_bind_op`
modelled on `drm_nouveau_vm_bind`), already shared with Anathema's NVIDIA driver, and
driven by ANV's **xe** backend. Linux's `xe` KMD **does** support Meteor Lake (Lynx's
`lspci` lists `Kernel modules: i915, xe`; `xe` launched on MTL), so the modern
VM_BIND model is valid for `7d55`. So the real choice is **(b) extend our own
driver** (keep the ANV-xe→`AnathemaGPU` VM_BIND shim nearly as-is, and write the
Meteor Lake *hardware* bring-up inside `AnathemaXe`) vs **(a) port Linux i915 on a
LinuxKPI-on-XNU shim** (WTLIntelGfx's architecture). (b) fits Anathema's clean-room,
no-GPL ethos and reuses the working shim; (a) reuses Linux's proven MTL bring-up at
the cost of a large FreeBSD/LinuxKPI/drm-kmod import plus clean-room reimplementation
of its PolyForm dma-buf/sync_file pieces. **Leaning (b)**, with Linux `xe`/`i915` and
WTLIntelGfx as hardware references. Either way the hard, unavoidable work is the same:
the Meteor Lake GPU bring-up — GuC submission is **mandatory** on MTL (no execlist
fallback), so our driver must load `mtl_guc_70.bin` (v70.83.0 on Lynx) and bring up
both GTs (GT0 render, GT1 media), set up GGTT (BAR0+8 MiB) and PPGTT/VM_BIND, and the
ring/context submission path.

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
2. **Blocker A — Xe-LPG kernel bring-up on the i915 route** (the hard part). See the
   spike below; then the staged bring-up to a GPU store-dword readback and GuC
   submission on `7d55`, then anv (i915 backend) over it, then AnathemaMetal on top.

## Spike results (2026-12-26) — architecture locked, scope clarified

The spike (hardware probe + two source deep-reads + reading our own code) settled the
architecture and revealed the true scope:

- **Use ANV's `xe` backend (VM_BIND), not its i915 backend.** Mesa ANV's **i915**
  backend is pure **softpin + execbuffer2** (its `vm_bind` hooks are no-ops); ANV's
  **xe** backend uses **VM_BIND**. Our `AnathemaGPU` interface is already VM_BIND-shaped
  and our `intel_anathema.c` shim already targets the xe backend, so we stay on it.
  Linux `xe` supports Meteor Lake, so VM_BIND is valid on `7d55`.
- **There is no `AnathemaXe` to extend — the Intel hardware backend must be written.**
  The only GPU kernel driver in the repo is **NVClean** (NVIDIA): `gpuclient.cpp`
  implements the `AnathemaGPU` user-client *protocol* (MIT, reusable — handle tables,
  VM_BIND, sync objects, CPU mappings) but its hardware backend is NVIDIA RM
  (`src/nvos/`). The `intel-xe` README's "AnathemaXe … in anathema-drivers" was never
  pushed; the HP Xe-LP result ran code not in the repo.
- **So the reusable stack is:** `app → Metal → AnathemaMetal` (MIT, done) `→ Mesa ANV
  xe backend (VM_BIND) → intel_anathema.c shim` (agent/intel-xe, reusable) `→
  AnathemaGPU user-client` (reuse NVClean's `gpuclient.cpp` protocol pattern). **The
  new, hard work is the bottom layer:** an Intel **Meteor Lake hardware driver** — the
  Intel analogue of NVClean's `nvos/` — doing GuC submission (`mtl_guc_70.bin`), GGTT
  (BAR0+8 MiB) + PPGTT/VM_BIND, ring/context setup, forcewake/RC6/power, and the
  display scanout. References: Linux `xe` (supports MTL) and `i915`, WTLIntelGfx's
  MTL specifics, the PRMs. This is the genuine multi-person-year item.
- **XNU platform deviations** (needed regardless of backend, already partly solved by
  our `AnathemaGPU`): map buffers via an IOConnect call, not `mmap(2)`
  (`intel_anathema_mmap` already does this); provide an implicit-sync / sync-file
  equivalent (ANV hard-requires it) — our xe-backend sync path must cover it.

## Spike — next executable step (the read-only probe)

Items 1 (UAPI contract) and 2 (architecture) are settled above. The remaining spike
step proves we can touch the hardware from our own code before committing to the full
bring-up:

**Read-only probe (WTLIntelGfx stage-2 equivalent).** A skeletal Anathema kext that
binds `7d55` under macOS 27 on Lynx and MMIO-reads GMD_ID, GGTT location, stolen
base/size, and GuC status over BAR0 — proving we can claim and read the hardware from
our code. Use WTLIntelGfx's no-boot-load personality + staged (`sysctl`) bring-up +
watchdog-to-panic harness so a hang is a reboot, not a brick. Lynx boots macOS via a
one-shot `efibootmgr -n 0002` (returns to Fedora after), so this iterates without a
human. Success = our kext's probe lines in the macOS kernel log pulled over Fedora SSH.

## Milestones

1. Fresh compositor crash captured and root-caused (Blocker B).
2. Compositor crash fixed; a GPU-composited desktop on any machine.
3. Spike: our kext binds `7d55` and reads its identity/registers on Lynx under 27.
4. i915 GT bring-up on `7d55`: GuC loaded, a store-dword readback from our rings.
5. anv (i915 backend) runs a compute/triangle on Lynx's GPU through our kext.
6. AnathemaMetal + the fixed compositor: GPU-composited Metal desktop on Lynx.

## Security relaxations (running list)

- To be filled in as the work requires them (AMFI/library-validation for the Metal
  plugin; unsigned kext loading; any `DisableIoMapper`/VT-d-off requirement). Each
  disclosed here and in the commit per hard-line #5.
