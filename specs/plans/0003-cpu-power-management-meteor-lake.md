# 0003 — Real CPU power management on Lynx (Meteor Lake, Core Ultra 7 165H)

Status: **Active — HWP enabled and validated, reconciled 2026-12-29.** Native Intel HWP
(Hardware P-states / Speed Shift) is now driven by our own kext on all 16 logical
processors of the Core Ultra 7 165H, replacing the dead power management left by the
Haswell CPUID spoof. The remaining work is honest hybrid topology and re-applying HWP
after suspend (which depends on [0007](0007-low-power-sleep.md)). See
[Remainder](#remainder).

## The fake, and why it existed

- Lynx's CPU is CPUID family 6, **model 0xAA** (Meteor Lake-H). That model is not in the
  kernel's known Intel models, so the loader spoofs the CPUID to **Haswell**
  (`crates/anathema-xboot/src/patches.rs`) or the kernel's `cpuid_set_cpufamily` would
  refuse the chip. A side effect is that the kernel runs Haswell's power-management path,
  which is wrong for Meteor Lake, and the hybrid P+E topology is forced **Flat** so
  `x86_validate_topology` does not panic.
- Net effect before this plan: no native Meteor Lake P-states / turbo / Speed Shift; the
  cores ran at firmware defaults. This was the CPU half of the "full performance" goal
  that was still faked.

Apple shipped no Meteor Lake Intel Mac, so macOS 27 has no XCPM tables for model 0xAA.
Removing the spoof alone would panic or leave PM dead, so real power management here is
**ours to provide** — a kext that drives Intel HWP directly — while the loader keeps the
kernel booting.

## Goal

The Core Ultra 7 165H runs with **native Intel HWP**: `IA32_PM_ENABLE` (MSR `0x770`) set,
`IA32_HWP_REQUEST` (MSR `0x774`) programmed with a sane min/max/EPP, turbo reachable, and
the cores scaling under real load — observed by measuring frequency on hardware
(hard line §2.4), not just by setting a bit.

## What was built (evidence)

- **`AnathemaHWP` kext** (drivers submodule) enables HWP. It mirrors the existing
  `AnathemaCPPC` shape (which is AMD-only: it writes the AMD CPPC MSRs after an
  `AuthenticAMD` check and does nothing for Intel) but checks **GenuineIntel +
  CPUID.06H:EAX[7] (HWP)**, sets `IA32_PM_ENABLE=1` and programs `IA32_HWP_REQUEST` on
  every logical CPU via `mp_rendezvous_no_intrs`, boot-arg gated (`anxhwp=2`). Because
  enabling HWP (`PM_ENABLE=1`, one-way) makes the kernel's legacy `IA32_PERF_CTL 0x199`
  writes moot, it coexists with the Haswell spoof with no fight.
- **Validated on hardware:** all **16 of 16** boot CPUs accepted the HWP request
  (`AnathemaHWP readbacks = 16`, boot CPUs = 16). Efficiency cores, pinned near 1 GHz
  under the Haswell path, unpinned and boosted under load; performance cores reach their
  turbo range. No kernel panic, no security relaxation. The per-pass readback count is
  reported because measuring one core cannot establish acceptance across all CPUs.

## Milestones

1. **✅ Characterize the current state on hardware** — confirmed HWP was off under the
   Haswell path (legacy SpeedStep, `IA32_PM_ENABLE` never set) and sized the gap.
2. **✅ Enable HWP from a kext** — `AnathemaHWP` sets `PM_ENABLE` and programs
   `HWP_REQUEST` on all 16 CPUs; re-measured frequency shows the cores scale and reach
   turbo under load.
3. **🟡 Turbo + per-core-type policy** — turbo is reached on P-cores and idle cores drop
   frequency; a differentiated P-core/E-core EPP / energy-perf-bias policy is a refinement.
   Direct clock-rate and battery-life numbers still need fuller measurement.
4. **🟡 Honest hybrid topology** — the Flat-topology stand-in is kept as a knowing
   limitation; a truthful P+E / SMT layout without a `x86_validate_topology` panic is open.

## Remainder

- **Differentiated P/E-core HWP policy and fuller frequency/battery measurements**
  (milestone 3).
- **Honest hybrid topology, or document why Flat must stay** (milestone 4).
- **Re-apply HWP after suspend.** `AnathemaHWP` re-applies on `setPowerState`, but the HWP
  resume count is still zero because the machine has not suspended yet. Validating
  resume-reapply depends on [0007](0007-low-power-sleep.md) landing working low-power
  sleep; the 16 fresh HWP readbacks after a wake are part of 0007's acceptance.

## Security / stability relaxations (hard line §2.5)

None. The CPUID spoof stays (a compatibility shim, not a security relaxation). HWP MSR
writes are gated behind `anxhwp` and were proven on hardware before standing.
