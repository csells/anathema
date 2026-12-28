# 0003 — Real CPU power management on Lynx (Meteor Lake, Core Ultra 7 165H)

Status: **Active** — started 2026-12-27. Lynx boots macOS 27.3 with all 16 logical
processors active, but the CPU is **not power-managed as itself**: because the 27 kernel
does not know Meteor Lake, the loader spoofs its CPUID to Haswell, and the kernel then
runs Haswell's power management (or none). This plan replaces that stand-in with **real
Meteor Lake power management** — Intel HWP / Speed Shift and proper turbo — so
"full performance" means the silicon's own frequency scaling, not firmware defaults.

## The fake, and why it exists

- Lynx's CPU is CPUID family 6, **model 0xAA** (Meteor Lake-H), stepping 4. That model
  is **not** in `KERNEL_INTEL_MODELS` (`crates/anathema-xboot/src/patches.rs:1065`), so
  `intel_needs_cpuid_spoof` (`patches.rs:1082`) is true and the loader **spoofs the CPUID
  to Haswell** (`main.rs:2403`, "unknown to the kernel: spoofing haswell, **its power
  management off**"). The kernel's `cpuid_set_cpufamily` would otherwise refuse the chip.
- As a side effect the kernel runs Haswell's `tsc_init`/xcpm path (reads MSRs `0x198`,
  `0x194`, `0xce` — `intel_takes_msr_patches`, `patches.rs:1090`), which is wrong for
  Meteor Lake, and the hybrid P+E topology is forced **Flat** (`intel_topology`,
  `patches.rs:1118`) so `x86_validate_topology` doesn't panic.
- Net effect: no native Meteor Lake P-states / turbo / Speed Shift. The cores run at
  whatever the firmware left them at. This is the CPU half of the "full performance" goal
  that is still faked.

## Why Apple's kernel can't just be told the truth

Apple shipped no Meteor Lake Intel Mac (the last Intel Macs are Coffee/Comet/Ice/Tiger
Lake era), so macOS 27 has **no xcpm tables for model 0xAA** and no `X86PlatformPlugin`
match for it. Removing the spoof alone would panic (`cpuid_set_cpufamily`) or leave PM
dead. So real PM here is **ours to provide** — a kext that drives Intel HWP directly —
while the loader keeps the kernel booting.

## What we already have (verify in milestone 1)

- `tools/m27/kext/AnathemaCPPC` — a CPPC-related kext already in the tree. Milestone 1
  establishes exactly what it does today (does it enable HWP? program EPP? nothing?).
- The loader's CPUID spoof and topology logic (`patches.rs`), which we keep but must make
  coexist with real PM.

## Goal

Lynx's Core Ultra 7 165H runs with **native Intel HWP (Hardware P-states / Speed Shift)**:
`IA32_PM_ENABLE` (MSR `0x770`) set, `IA32_HWP_REQUEST` (MSR `0x774`) programmed with a
sane min/max/EPP, turbo reachable, and the P/E-core asymmetry represented honestly rather
than flattened — observed by measuring real frequency scaling under load on hardware
(hard line §2.4), not just by setting a bit.

## Milestones

1. **Characterize the current state on hardware.** Boot lackos, read `MSR_PLATFORM_INFO`
   (`0xce`), `IA32_PERF_STATUS` (`0x198`), `IA32_PM_ENABLE` (`0x770`),
   `IA32_HWP_CAPABILITIES` (`0x771`), `IA32_HWP_REQUEST` (`0x774`) and the APERF/MPERF
   ratio under idle vs a busy loop, to learn what frequency the cores actually run at
   under the Haswell spoof and whether HWP is already on. Confirm what `AnathemaCPPC`
   does. This sizes the gap.
2. **Enable HWP from a kext.** Extend `AnathemaCPPC` (or a new `AnathemaXCPM`) to set
   `IA32_PM_ENABLE=1` on every logical CPU and program `IA32_HWP_REQUEST` (min =
   lowest, max = highest performance from `IA32_HWP_CAPABILITIES`, a balanced EPP).
   Re-measure APERF/MPERF to prove the cores now scale and reach turbo under load.
3. **Turbo + per-core-type policy.** Program P-cores and E-cores with appropriate
   HWP requests (EPP, energy-perf bias), confirm turbo bins are reached on P-cores, and
   that idle cores drop frequency (power, thermals).
4. **Honest hybrid topology.** Replace the Flat-topology stand-in so the kernel sees the
   real P+E / SMT layout without panicking `x86_validate_topology`, if that is needed for
   correct scheduling. If it cannot be made truthful without a kernel panic, document why
   and keep Flat as a knowing limitation.

## Security / stability relaxations

- None intended. The CPUID spoof stays (it is a compatibility shim, not a security
  relaxation). Any MSR write that could destabilize the box is gated behind a boot arg
  until proven, and disclosed here per hard line §5.
