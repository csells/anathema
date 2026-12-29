# 0002 — GPU acceleration for macOS 27 on Lynx (Meteor Lake Xe-LPG)

Status: **Active — goal demonstrated, reconciled 2026-12-29.** Lynx's integrated GPU
(`8086:7d55`, Meteor Lake Xe-LPG) now drives a **GPU-composited Metal Finder desktop**
on the real panel: WindowServer composites through Metal on the iGPU (CompositorMetal →
NVMTLCommandBuffer), the repeatable Metal check passes 16/16 frames (2097152 pixels,
0 mismatches), and the desktop is reached hands-off and stays stable. The remaining work
is reproducibility, the final scanout path, physical panel cadence, and surviving sleep
(0007) — see [Remainder](#remainder).

> **Approach change (important).** This plan was originally written to drive the iGPU
> with *our own* framebuffer/accelerator/Metal layer (`AnathemaFB` / `AnathemaGA` /
> `AnathemaAccel` + a reused Metal layer). That line was **superseded**. The desktop is
> composited by an **external, private graphics stack** (the "XeGfx" family: an Xe-LPG
> kernel driver, its accelerator and Intel framebuffer, an AGDC shim, a Metal driver and
> a Mesa/ANV userspace). Per the project's separation of third-party and retired work,
> **that stack is an external private dependency and is NOT source in the submission
> branches.** What the submission branches carry for graphics is the loader support, the
> `AnathemaFBMem` console device-memory helper (bounded to the P1 Intel console), and the
> kext-collection linker fix. The old `AnathemaFB`/`GA`/`Accel` experiments and the old
> Metal prototype are retired and must not be merged back.

## Goal

Drive Lynx's integrated GPU (`8086:7d55`) to a **GPU-composited Metal desktop** —
WindowServer's final composite running on the iGPU, not software — observed on the real
panel (hard line §2.4).

## What is proven (evidence)

- **GPU-composited desktop.** A backend sample of the running desktop shows the
  compositor path as CompositorMetal → the Metal driver's command buffers, not the
  software compositor. The desktop is reached hands-off and runs stably.
- **Metal on the iGPU.** The repeatable Metal check (`tools/m27/p1/`, `metal-check`)
  passes 16/16 frames, 2097152 pixels, 0 mismatches, on the real `7d55`.
- **Display link at panel rate.** The Intel framebuffer had no vblank interrupt and ran a
  software 30 Hz timer; the `xeintelfb_vbl` path registers a real vblank so the link runs
  at the panel's 60 Hz (confirmed by vblank callback cadence). Driver-side arming
  (`xegfx_autoarm`) brings the accelerator pipe up on every boot without a race.
- **Boot-framebuffer memory.** `AnathemaFBMem` (drivers submodule) publishes exactly the
  console's `pitch × height` (36864000 bytes for 3840 × 2400), bounded to the P1 Intel
  device — no fixed over-allocation and nothing on the NVIDIA dGPU.
- **dGPU excluded.** `lynx_nodgpu` keeps the outputless NVIDIA dGPU out of macOS's PCI
  matching, removing a ~60 s publish stall.
- **Collection linker fix.** The kext-collection linker (`tools/kcbuild.py`,
  `anathema-kc`) was binding an inherited vtable slot to an ancestor rather than the
  direct parent, causing a use-after-free panic in the GPU stack at boot; the
  inherited-vtable-slot fix resolves it.

Boot args for the graphics stack (loader standing set): `xegfx_stage=7`,
`debug.nvaccel_iop=1`, `debug.xegfx_agdc_k5=1`, `debug.xegfx_agdc=1`,
`xegfx.nvram_trace=0`, `lynx_nodgpu=1`, `xegfx_autoarm=1`, `xeintelfb_vbl=1`.

## Milestones

1. **✅ Kernel GPU bring-up.** The Xe-LPG kernel driver matches `7d55`, maps the device,
   and enables GuC submission; `/dev/dri/renderD128` is live.
2. **✅ WindowServer brings up the Metal device.** The Metal driver + ANV userspace give
   WindowServer a real Metal device on `7d55`; GPU submissions are logged.
3. **✅ GPU-composited desktop.** WindowServer's composite runs on the iGPU
   (CompositorMetal), reached hands-off and stable; the Metal check passes 16/16.
4. **🟡 Scanout to the panel.** The final handoff of the composited frame to the panel is
   currently a CPU copy (`AnathemaFBMem`-backed console), not a native Intel page flip.
   The picture is correct and stable; native page flips are the remaining optimization.
5. **🟡 Physical panel cadence.** Out-of-band video captures the framebuffer, not the glass.
   Confirming the 60 Hz link reaches the panel smoothly needs a camera on the physical
   panel — a physical-presence check deferred to the operator.

## Remainder

- **Reproducibility.** The private stack is pinned and boots reproducibly, but it is an
  external dependency; keep its revisions and artifact hashes in the private test record,
  and keep the submission branches free of its source and of any Apple binaries, local
  graphics patches or firmware blobs (hard line §2.2).
- **Native Intel page flips** to replace the final CPU-copy scanout (milestone 4).
- **Physical panel cadence** camera check (milestone 5).
- **Survive sleep/wake.** The boot framebuffer carries a doze-only,
  `kIOPMPreventSystemSleep` power policy; display sleep/wake cycles pass (5/5, state 1→4,
  0 GPU timeouts) but full system suspend is tracked in
  [0007](0007-low-power-sleep.md) — the graphics stack needs a real power-down and
  display-restoration path before suspend can succeed. Do not remove the boot-framebuffer
  guard to force a sleep request.

## Security relaxations (hard line §2.5)

The GPU-composited desktop as tested used the original IOAcceleratorFamily2 surface
checks. Any security exception involved in the private stack or the deployed collection is
disclosed in PROGRESS.md; none of the private graphics patches belong in the submission
branches.
