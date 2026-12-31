# 0002 — GPU acceleration for macOS 27 on Lynx (Meteor Lake Xe-LPG)

Status: **Active, 2026-12-31.** The P1 reached a GPU-composited Finder desktop on
Meteor Lake Xe-LPG (`8086:7d55`) using private drivers. The Metal probe read back
16/16 frames correctly. That result covers the probe's 2,097,152 pixels. App
compatibility, sustained presentation, recovery and system sleep remain open.
The results below span several builds. Repeat them together on the same
release build without test hooks before qualifying it.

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
  software compositor. Check the backend again on each boot. If WindowServer
  starts before the GPU is ready it can select software rendering.
- **Metal on the iGPU.** The repeatable Metal check (`tools/m27/p1/`, `metal-check`)
  passes 16/16 frames, 2097152 pixels, 0 mismatches, on the real `7d55`.
- **Refresh source.** The early scanline timer counted 183 ticks for 183 panel
  frames over three seconds. A later interrupt-mode trial counted 2,284 ticks
  for 2,284 hardware interrupts. Record interrupt, timer and latched frame
  counts separately, including across power transitions. Neither tick count
  measures how many different images appeared on the panel.
- **Boot-framebuffer memory.** `AnathemaFBMem` (drivers submodule) publishes exactly the
  console's `pitch × height` (36864000 bytes for 3840 × 2400), bounded to the P1 Intel
  device — no fixed over-allocation and nothing on the NVIDIA dGPU.
- **dGPU excluded.** `lynx_nodgpu` keeps the outputless NVIDIA dGPU out of macOS's PCI
  matching, removing a ~60 s publish stall.
- **Collection linker fix.** The kext-collection linker (`tools/kcbuild.py`,
  `anathema-kc`) was binding an inherited vtable slot to an ancestor rather than the
  direct parent, causing a use-after-free panic in the GPU stack at boot; the
  inherited-vtable-slot fix resolves it.

Early private graphics test arguments: `xegfx_stage=7`,
`debug.nvaccel_iop=1`, `debug.xegfx_agdc_k5=1`, `debug.xegfx_agdc=1`,
`xegfx.nvram_trace=0`, `lynx_nodgpu=1`, `xegfx_autoarm=1`, `xeintelfb_vbl=1`.

## Milestones

1. **✅ Kernel GPU bring-up.** The Xe-LPG kernel driver matches `7d55`, maps the device,
   and enables GuC submission; `/dev/dri/renderD128` is live.
2. **✅ WindowServer brings up the Metal device.** The Metal driver + ANV userspace give
   WindowServer a real Metal device on `7d55`; GPU submissions are logged.
3. **✅ GPU-composited desktop.** WindowServer's composite runs on the iGPU
   (CompositorMetal). The Metal check passed 16/16.
4. **Native page flips (2026-12-29).** The panel scans frames out of
   WindowServer's own surfaces; steady redraw avoided the CPU copy. Each surface is mapped
   once and a frame only changes the plane address. Two boots, the second with flips on from the start
   (boot argument `xezcflip=1`): Metal check 16/16 both times, 0 late flips, 1 frame copied
   (at startup, before the display pipe is known), 3/3 screen off/on cycles with the same
   WindowServer. Still captures of the screen over AMT differ between flip and copy by no more
   than between two flip captures.

   | Redraw stress test | Copy | Flip |
   | --- | --- | --- |
   | Timer-driven, driver presentations/s | 54.9, 54.3 | 54.9, 55.4, 56.1 |
   | Refresh-locked, driver presentations/s | 55.7 | 58.1, 58.0 |
   | Kernel CPU, share of one core | 40 to 41% | 12% |

   The rates count frames the driver presented successfully. The test program's own redraw
   count is separate, and neither one is a measurement of the panel. On the boot checked on
   2026-12-29, 782 of 783 frames were flips and 1 was copied at startup.

   The early build could show an unfinished frame after a 100 ms wait.
   Later private tests held delayed frames and injected command failures.
   Repeat with actual delayed GPU work, a failed intermediate surface and
   display teardown. Check pixels, latch order, continued progress and the
   lifetime of the previous buffer. Count every successful non-flip separately.

5. **🟡 Physical panel cadence.** Out-of-band video captures the framebuffer, not the glass.
   Confirming the 60 Hz link reaches the panel smoothly needs a camera on the physical
   panel — a physical-presence check deferred to the operator.

## Remainder

- **Reproducibility.** Rebuild and identify each dependency including the
  loaded Metal plugin, translator and Mesa driver. Keep private source,
  patches, binaries and firmware outside both repositories. The faster
  loader exposed a boot race in an older external driver. Its framebuffer
  timer ran before the GPU lock was ready.
- **Sustained presentation.** One redraw run latched 3,541 frames in 3,645
  periods, with 104 missed refreshes across 103 intervals. Early rates
  used a clock that ran about 0.9% slow. Repeat for 100,000 frames with
  the corrected clock. Preserve the counters for missed refreshes, copies,
  failed work and timer fallback together with the trace.
- **Apps.** Verify the desktop, Dock and launcher with cold caches. Run a
  browser, complex Core Animation, video, Metal compute and a 3D workload.
  Record per-process GPU submissions and compare output against references.
  Distinguish video decoding from GPU composition of decoded frames.
- **GPU sleep support** (owner's decision, 2026-12-29: part of finishing graphics). Four steps:
  1. *GPU engine, done in a test build (2026-12-29).* On request the private driver holds new
     work, lets the GPU finish, suspends it, clears and rebuilds the graphics address table,
     reloads the GuC firmware and resumes. The PCI device stays in D0 and the panel keeps
     scanning. 57 of 57 cycles worked: idle, while drawing, and with the display asleep for 5 s
     each time. A resume takes 10 to 30 ms, WindowServer kept its process and the Metal check
     passed 16/16 after each group. Frames held up by a cycle count as GPU wait timeouts.
  2. *PCI power-down, done in a test build (2026-12-29).* The same cycle can also put the GPU in
     D3hot. With the display asleep, 21 of 21 cycles of 1 to 2 s worked: the power register read
     back D3 and then D0, none of the 37 sampled display registers changed, and the refresh
     counter was running afterwards. The picture, the Metal check (16/16) and the redraw test
     (58 to 59 frames/s) came back each time. An earlier attempt panicked before reaching D3,
     because the test called a function the private build only had as a stub.
  3. *Display off and on, done in a test build (2026-12-29).* With the boot argument `xegfx_kms=1`
     i915's own display code takes over the built-in panel the firmware lit. It reads the running
     state at start and changes nothing until asked. The full cycle then switches the panel and
     pipe off, shuts the display engine down (power wells, clock and buffers off, DC9 set), puts
     the GPU in D3hot and rebuilds everything. 28 of 28 cycles worked: 20 with the display
     asleep for 1 to 5 s each, 5 awake and 3 while drawing. Going down takes about 0.3 s and coming back
     about 0.4 s, on the same link settings and at the same panel brightness. The Metal check
     passed 16/16 after every group with the display asleep, the pointer returns untouched and the
     kernel log has no display errors. One drawing run stalled for up to 4 s across its three
     cycles; not investigated.
     Lessons: the display firmware request must be skipped, or the start-up watchdog fires; the
     pointer and its graphics address table entries belong to the private framebuffer driver, so
     they are saved, switched off first and put back.
  4. *System sleep, open.* Nothing calls these steps from system sleep, so the sleep guard stays.
     Only a test control runs them. End-to-end proof needs the USB and wake work in
     [0007](0007-low-power-sleep.md). Putting the panel off when only the display sleeps is not
     hooked up either.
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
