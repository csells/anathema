# ThinkPad P1 Gen 7 hardware checks

Target the Core Ultra 7 165H with macOS 27.3 build 26C62 and KDK 26C60.
Keep the matching drivers revision at the submodule pin. These checks cover
the P1 firmware and display configuration recorded in [PROGRESS](../../../PROGRESS.md).
Different firmware may need different DSDT or topology expectations.

## Before booting

Run the Rust suite, then the driver host tests on x86-64 Linux with Clang,
the sanitizers and Python's cryptography package. Build the Metal probe on
a Mac with the macOS 27 SDK. From the project root run the following steps
on the indicated hosts.

```sh
cargo test --locked
CC=clang bash tools/ci/kext-host-tests.sh
python3 -B -m unittest discover -s tools/m27/p1
bash tools/m27/p1/build-metal.sh /tmp/p1-check
```

The CPU control intentionally reports a pixel difference. It must catch
exactly one. Record the probe SHA-256 and copy the x86_64 executable to
the logged-in test session.

### Reproducing the P1 comparison

Export the parent revision and the exact commit recorded by
`git ls-tree HEAD tools/m27/kext` separately. An archive of the parent
alone omits the driver sources. Record the Rust and Clang versions, SDK,
kernel, collection inputs and all active bundle executable and plist hashes.
Build the loader with `tools/build-loader.sh --locked`. On revision
`82eedc59` with Rust 1.99.1, the Mac build reproduced the tested EFI
(`b43e3d91`, SHA-256 prefix). The Fedora build produced `cd8e4230`.
Record the build host until the difference is explained.

For the portable driver comparison export `LC_ALL=C` before the build.
The shell expands `obj/*.o` in locale order. The same 178 ACPI objects
linked in a different order produced a different binary. To match the
tested collection, use the 27.3 SDK and these Clang versions for the
corresponding Anathema drivers.

| Clang | Drivers |
| --- | --- |
| 22.1.8 | USBMap, ACPIPlatform, URE, HDA, TAS, WiFi, I2CHID, Platform, FBMem, HWP |
| 23.1.8 | Sandbox, EM, RGE, BGE, AQ, PS2, AMDGPIO, AMFI |

Rebuild consumers of shared headers together. In particular, the amplifier
and touch drivers both compile the I²C transfer routine.

The comparison reused the installed AMFI trust cache as a build input,
the private graphics stack and the existing system image. Of the 19 linked
Anathema bundles, 18 matched the previous collection and only the amplifier
driver changed. The trackpad bundle contains a matching personality only.
The second boot used the repository's `xcp3.bin` from
`crates/anathema-setup/assets`. The first retained the older installed copy.

The test collection embedded only `iwlwifi-gl-c0-fm-c0-90.ucode` and
`iwlwifi-gl-c0-fm-c0.pnvm` in the Intel driver. For a direct driver
comparison, point `IWL_FW_DIR` at a directory containing just those verified
files and leave `IWL_FW` unset. The full portable pipeline normally stages
more cards. Its firmware inventory and binary size will differ.

### Collection preflight

Keep a verified loader, collection, arguments, marker files and wired recovery
path. Record SHA-256 for each candidate, the boot volume and the GPU backend.
Change one feature per boot. Stop and restore the preceding working pair on
loss of input, recovery, networking or desktop. Compare the two linkers using
identical inputs, check unresolved symbols and their callers against the
baseline, and keep the plist at or below 516096 bytes.

Run the following preflight on each private collection and its matching
`xcp3.bin`. It checks the header and sandbox table boundary, the loader's
AMFI and sandbox pairing checks, and the USB patch counts and second pass
in memory. `P1_XKC` also accepts a colon-separated list for the same
`P1_XCP3`.

```sh
P1_XKC=stick/xkc.bin P1_XCP3=stick/xcp3.bin \
  cargo test -p anathema-xboot --test p1_collection -- --ignored --nocapture
```

## Hardware sequence

1. Verify the EFI alone first against a compatible collection. The faster
   kernel map path exposed a boot panic with an older external framebuffer
   whose timer could reach an uninitialized GPU lock. Verify the driver
   pairing before changing the EFI and keep the previous pair for recovery.
   Early boots used the optional `xnosmt` and `xlidopen` files. The latter
   forces an open lid and must be absent for physical lid tests.
   Check the fresh ESP boot log, 16 online CPUs, WindowServer, Finder,
   internal display, a key event and USB Ethernet traffic. Identify the
   parent PCI controller for each device. To demonstrate both controllers,
   exercise a device on each. The P1 USB Ethernet adapter uses
   `M27_NET=1 M27_NET_URE=1 M27_NET_URE_DRIVER=1` on portable step 70. Verify that
   `ioreg -r -c AnathemaURE -l` shows the active Ethernet interface as a
   child. Loading the CDC patcher alone does not prove it owns the adapter.
   Keep that network path available for recovery.
2. Rebuild the same collection with the new linker. Retest after enabling
   `M27_HWP=1` in portable step 70. Read `ioreg -r -c AnathemaHWP -l`.
   Compare `AnathemaHWP boot CPUs` and `AnathemaHWP readbacks` with the 16
   online CPUs. Require an increase in `AnathemaHWP resumes` after system
   sleep before counting the readbacks as a new measurement.
   Pass the two captures to the verifier with `--power before.txt --wake after.txt`. Report throughput, clocks, temperatures
   and battery drain separately.
3. On a muxless machine whose display uses the VGA controller, portable step
   70 supports `M27_NODGPUFB=1` to restrict the framebuffer match. The
   separate P1-only PCI filter uses the boot argument `lynx_nodgpu=1`.
   Check the expected PCI identity and confirm the integrated GPU survives.
   On the tested 3840 × 2400 model, `M27_FBMEM=1` also builds the
   console memory helper. Confirm `AnathemaFBMem bytes` is 36864000 in
   the registry. The helper rejects other GPU IDs and console layouts.
4. Test `M27_INPUT=1 M27_TRACKPAD=1`. Confirm the Sensel device and the
   multitouch event driver attach. Physically verify pointer, click, scroll,
   pinch, rejection of unintended contacts and operation after wake.
5. With `M27_NET=1`, test the BE200 using one interface at a time.
   `M27_WIFI=intel` presents Ethernet and `M27_WIFI=native` presents Wi-Fi.
   Record firmware and PNVM loading, scan status and fresh result counts.
   The scan counter advances even on timeout. Verify association to an
   authorized network, traffic on the radio and reconnect separately.
   Keep network identifiers and credentials out of logs.
6. For `M27_HDA=1`, inspect the ALC287 routes and TAS state. Verify headphone
   and speaker output separately at low volume. Test the external microphone
   with consent. The internal microphones use the Intel DSP.
7. Repeat the display checks during sustained motion and after five display
   sleep cycles. Record GPU timeout deltas, process continuity, frame times
   and the display power states. Check system sleep separately.

## USB power and wake routes

Keep the existing EFI, graphics, unmasked lid and PM guards. Start on an
idle desktop with a known rollback and independent recovery. Change only
AnathemaURE in the first collection. Require the active wired interface
under this service, sustained traffic, the original link rate, input,
both USB controllers and all normal desktop checks. Never disable the
sole wired adapter to induce a cycle. Keep raw captures private.

```sh
{
  printf 'boot %s\n' "$(sysctl -n kern.bootsessionuuid)"
  ioreg -r -c AnathemaURE -l -w0
} > ure.txt
python3 tools/m27/p1/verify.py boot.log --lid-mode policy --lid lid.txt --ure ure.txt
```

Expect power registration, awake state, zero errors and balanced counts.
On a future system sleep test, repeat the same capture after wake and add
`--ure-after ure-after.txt`. Require a fresh drain, resume and restore on
the same service and boot. A new service means re-enumeration and needs
its own checks. Recheck actual traffic and input after wake.

For the second collection change only AnathemaACPIPlatform. Leave
`anacpi_events` off. Capture `ioreg -r -c AnathemaPlatform -l -w0` and
pass that file as `--routes platform.txt` with the first command's inputs.
This checks the P1 polling configuration. Save any missing device,
unavailable status or unexpected route for investigation. Do not arm wake
or request system sleep in these two tests.

The reported flags are the ACPICA GPE status at startup. The runtime bit
requires event setup, a handler, runtime and hardware enable and no mask.
On a later event-enabled build, compare `Anathema device wake sequence`
on the lid and sleep button devices before and after each physical test.
A changed sequence indicates a Device Wake notification. Require separate
proof of actual suspend, the wake source and measured residency.

### Observe USB controller transitions

First boot the trace-capable platform driver alone. Then add only
`anusbtrace=1` to the arguments. It is off by default. On bus zero the
probe checks the Intel IDs and xHCI class and walks each conventional
PCI capability list once. After that it records accesses through the root
bridge. Reading the trace does not touch hardware.

```sh
{
  printf 'boot %s\n' "$(sysctl -n kern.bootsessionuuid)"
  ioreg -r -c AnathemaPCIRoot -d 1 -l -w0
} > pci.txt
{
  printf 'boot %s\n' "$(sysctl -n kern.bootsessionuuid)"
  ioreg -r -c AnathemaPlatform -d 1 -l -w0
} > resources.txt
python3 tools/m27/p1/verify.py boot.log --lid-mode policy --lid lid.txt --usb-pci pci.txt --usb-resources resources.txt
```

On this P1 the trace also samples USB power resources once when ACPICA
connects the EC handler. PUBS reads the embedded controller. D3C reads
a firmware variable. Both should report on at attach. The package masks
use 1 for PUBS, 2 for D3C, 4 for TBT0 and 8 for TBT1. Zero means an
unknown dependency. Verify XHCI uses PUBS for D0 and wake and that TXHC
shares D3C with TDM0, TRP0 and TRP1. Stop for missing or unexpected
records. These are startup observations only. Leave power resources,
ACPI events and device wake settings alone. Save the original boot
arguments and remove the diagnostic argument after the comparison.

Expect two PMCSR offsets and histories. A history holds the last eight
changes in access type or state, oldest first, padded with zeroes. Digits
1–4 represent reads of D0–D3, 5–8 represent writes requesting D0–D3,
and 9 marks an inaccessible low byte. Consecutive identical accesses
collapse. The change count distinguishes a new sequence from old history.
Missing records can also mean a driver bypassed the root bridge.

When a system transition is safe, collect a second sample and add
`--usb-pci-after pci-after.txt`. The conservative check expects exactly
four new observations (8451) per controller on the same boot and root.
Other sequences need inspection. A D3 readback alone cannot prove D3cold,
wake capability, elapsed residency or successful USB traffic after wake.

## System sleep prerequisites

The loader scans AML for the name `_S3`. The P1 firmware puts the definition
inside a conditional. Check the result after ACPICA evaluates the namespace.
Run the following commands on the same boot as the saved loader log.

```sh
ioreg -r -c AnathemaPlatform -l -w0 | grep '"AnathemaACPI ' > platform.txt
python3 tools/m27/p1/verify.py boot.log --s3-platform platform.txt
```

`AE_NOT_FOUND` means the running namespace did not supply the S3 sleep
types. Stop the S3 test if the firmware or loader check fails. The separate
low power S0 flag describes another capability. It cannot establish S3.
On the tested P1, ACPICA returned `AE_NOT_FOUND`, the platform reported
`S3 prepared = No`, and Fedora exposed only `s2idle` in
`/sys/power/mem_sleep`. This configuration cannot run the S3 test.

Even with a prepared platform, check the system sleep preventers in
`pmset -g` both awake and with the display asleep. Match the named service
to its registry class and power state. On this P1, `.Display_boot` remained
listed in both cases. Preserve the power guard.

On a supported configuration with no blockers, verify recovery and schedule
a wake before requesting sleep. Check the sleep count and paired sleep and
wake events in `pmset -g log` alongside the HWP resume count. Retest the
display, keyboard, wired traffic and Metal. Require separate ACPI entry
and resume evidence before calling it S3. A scheduled wake alone does not
establish sleep.

## Lid observation and policy

Use a source build of the portable pipeline with `M27_LAPTOP=0 M27_LID=observe`
to load the EC and lid without delivering clamshell events. Start with
`xlidopen` present. Capture a fresh boot log and one filtered snapshot
after startup. Keep the two ioreg queries separate to avoid duplicate rows.

```sh
{
  ioreg -r -c AnathemaLid -l -w0 | grep '"AnathemaLid '
  ioreg -r -c AnathemaEC -l -w0 | grep '"AnathemaEC read"'
} > lid.txt
python3 tools/m27/p1/verify.py boot.log --lid lid.txt
```

The forced-open control checks the driver only. Confirm an open lid
independently and preserve recovery before removing the marker for a new
boot. Repeat the capture with `--lid-mode observe`. Require a valid sample,
a successful EC read and no reported errors. With someone at the machine,
save a second snapshot after one close and reopen and check both together.

```sh
python3 tools/m27/p1/verify.py boot.log --lid-mode observe --lid lid.txt --reopen reopened.txt
```

For a full trace, sample the two queries once per second. Prefix each row
with epoch seconds and `|`, then put the quoted property assignments on
the same line separated by spaces. Add `--lid-trace trace.txt` to the
before/after check. It requires an actual closed sample, increasing
timestamps, one transition in each direction and no intervening errors.

After confirming the sensor, use `M27_LID=policy` for a separate boot and
`--lid-mode policy` to check the selected personality. Record the actual
`anlid_sleep` argument. Setting it to zero suppresses root sleep requests.
Check the independent root-domain events and display state. Even matching
lid counters do not establish system suspend. Follow
[plan 0007](../../../specs/plans/0007-low-power-sleep.md) for the remaining checks.

### Internal display identification

For a separate comparison add `M27_LID_PANEL=1` to a staged policy build.
It selects an `IOBacklightDisplay` subclass on connection zero of the
tested boot framebuffer with the exact P1 panel model, dimensions and
valid EDID. It leaves the higher-scoring native AppleBacklightDisplay
first and keeps the generic display fallback. It provides no brightness
handler. Verify the IOService chain and the root clamshell properties on
a healthy desktop before trying one lid cycle. Capture the display power
state throughout. Keep the existing system sleep preventers in place.

## Input power and standby profile

After the two USB checks, change only AnathemaI2CHID. Keep the recovery
path, graphics, boot options and sleep guards unchanged. Capture each
active controller and its device list on the same boot as the lid check.

```sh
{
  printf 'boot %s\n' "$(sysctl -n kern.bootsessionuuid)"
  ioreg -r -c AnathemaI2CHID -d 1 -l -w0
} > input.txt
python3 tools/m27/p1/verify.py boot.log --lid-mode policy --lid lid.txt --hid-power input.txt
```

Require the Sensel trackpad, successful power registration, polling
available, zero power errors and balanced down and restore counts.
Combine the USB and input options on the same command to check that
their captures share one boot UUID. Recapture every active driver
after changing collections.
Compare the attached devices with the preceding boot. Stop if any
disappear. For a later system sleep test, repeat the capture after one
wake and add `--hid-after input-after.txt`. Each controller must have
one new down and restore on the same boot and service. Separately check
fresh reports, cursor movement, clicks and touchscreen input where present.

Next change only AnathemaPlatform with low-power metrics enabled. Collect
`targets.txt` as described [below](#low-power-s0-measurements) and repeat
the input capture on this boot. Check the passive firmware match.

```sh
python3 tools/m27/p1/verify.py boot.log --lid-mode policy --lid lid.txt --hid-power input.txt --standby targets.txt
```

Require both advertised function masks, all enabled constraints, the
mapped 8197 Hz system counter and the lid wake descriptor. Zero ticks
are possible while awake. Neither of these boots should request sleep,
alter wake routing or invoke firmware standby notifications.

## Low-power S0 measurements

Add `M27_LPS0_METRICS=1` to the staged lid build for a separate boot.
The driver queries the two PEPD capability masks and reads the system
counter in the validated P1 LPIT layout on demand. Other firmware may
expose different registers. Never substitute the CPU counter or a
firmware support bit for the system counter. On a later boot,
`M27_LID_BATTERY=1` adds the existing battery driver. Verify the AC source
and remaining capacity before any battery test.

Capture `ioreg -r -c AnathemaLowPower -l -w0` and the AnathemaLid
service on the same boot. On this P1 the Intel interface advertises
function 1. Expect `Anathema targets valid` and a nonempty
`Anathema device targets` dictionary. Compare the enabled paths with
the ACPI namespace and the owning drivers. PEPD uses expanded processor
identifiers for the first ten CPUs. Keep those labels verbatim when
comparing against the captured inventory. Each value gives a firmware
requirement. A missing or malformed list leaves device readiness unknown.
The optional function byte is preserved in `D0/0x81`.

The lid reports its wake GPE, deepest S-state from the two-element
`_PRW` and whether `_PSW` exists. These reads neither arm a wake event
nor establish low-power S0 wake. Verify interrupt routing, actual wake
delivery and restoration independently. To compare the inventory and
lid descriptor against this P1 configuration, combine the two unwrapped
captures in one file. The checker requires the same 46 enabled targets
out of 120 rows. Investigate differences on another firmware revision.

```sh
{
  ioreg -r -c AnathemaLowPower -l -w0
  ioreg -r -c AnathemaLid -l -w0
} > targets.txt
python3 tools/m27/p1/verify.py boot.log --lid-mode policy --lid lid.txt --targets targets.txt
```

Run `capture-idle.sh` locally on the P1 before and after each interval.
Leave a full second on each side of the sleep and wake timestamps.
Keep captures private. Use a separate host to compare them with Python.

```sh
python3 tools/m27/p1/idle.py awake.txt display-off.txt
python3 tools/m27/p1/idle.py display-off.txt display-on.txt
python3 tools/m27/p1/idle.py before.txt after.txt --resume
```

Use the first two comparisons on a display-only control, the last on a
system sleep candidate. The control requires unchanged kernel sleep and
wake times and resume counts. The system test requires one fresh HWP
and lid polling resume, new paired times and the display on at both ends.
The tool rejects a dropped or possibly wrapped counter. It subtracts the
maximum time outside the kernel sleep interval and one tick of uncertainty.
The remaining lower bound on residency during sleep must be positive. Check the actual idle timer, sleep logs,
wake source, sustained residency and battery energy separately. Use the
same session and power source for each pair, keep the clock stable and
save and restore the original settings around temporary timeout tests.

### AC timeout control

Use `python3 tools/m27/p1/idle.py --timeout DIRECTORY` to check the P1 control
with the system sleep preventer still present. It expects the original AC
timers to be off. Verify idle conditions and recovery, save all profiles,
arrange automatic restoration, then temporarily select one minute for the
display and two minutes for system sleep on AC. Preserve other settings
and all power guards. Leave the machine idle without a terminal or user
input. Check that the display went off and the machine stayed up. Save
these private files in the same directory.

| Capture | Filenames |
|---|---|
| `pmset -g custom` before and after restoration | `custom-before`, `custom-after` |
| `pmset -g` before changing timers, after and past two minutes | `before`, `enabled`, `late-state` |
| `capture-idle.sh` while lit and past each timeout | `awake.txt`, `early.txt`, `late.txt` |
| `capture-idle.sh` after restoring settings and waking the display | `restored.txt` |

Save each live `pmset -g` capture as a plain file including its
`Currently in use:` header. Keep these separate from the stored profiles
and assertions. Copy the files before removing the temporary directory.

Check activity and preventers in the power log independently. The first
timer sample can catch dimming at state 2. The second must reach 1 or 0
without rising. Restoration must return to state 4. These samples measure
the display manager only. Check physical panel power separately.

When the private driver exposes its pause property, use
`python3 tools/m27/p1/idle.py --doze DIRECTORY` on the four snapshots
to verify framebuffer state 2 → 1 → 1 → 2, the pause flag, a stable tick
count while refresh remains requested during doze and renewed ticks after wake. This
independent check makes no claim about timer settings or physical panel
power. Keep the unmodified timer captures for `--timeout` too.

## Metal and loader evidence

Run the probe in a logged-in GUI session. Preserve stdout, stderr, command
status and GPU counters before and after. Check the boot log and stdout from
the same run.

```sh
/tmp/p1-check/metal-check-x86_64 >metal.txt 2>metal.err
python3 tools/m27/p1/verify.py boot.log --metal metal.txt
```

Each draw covers 512 × 256 pixels. Check the top row's eight ID bits from
left to right, least significant first, with white for one. The lower blocks
rotate through red, green, blue and white. For frame 5 the first three bits
are white, black, white and the blocks start with green. Observe the display
independently. Readback verifies GPU output, a captured frame checks the
capture path, and physical panel timing requires separate measurement.

## Scope

The P1 desktop used locally built third-party graphics components and a
private system image. This tree supplies the Anathema changes and probes.
See PROGRESS for security exceptions and the limits of the observations.
The USB work adapts anathema #401 by kevinisgoated24-spec. The collection
and touchpad work builds on anathema #555 and #556 and anathema-drivers #3.
