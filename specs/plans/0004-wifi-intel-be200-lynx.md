# 0004 — Real Wi-Fi on Lynx: Intel BE200 (Gale Peak, Wi-Fi 7)

Status: **Active — attaches, firmware ALIVE, scan in progress, reconciled 2026-12-29.**
Our Wi-Fi driver matches Lynx's Intel BE200, loads and boots its firmware (ALIVE) and
enables the interface. Scanning does not yet return networks, and association/traffic are
unverified. Wired internet runs through the USB RTL8153 driver (`AnathemaURE`), kept as
the first-party wired interface and recovery path. See [Remainder](#remainder).

## The hardware (measured on Lynx)

- **Intel Wi-Fi 7 (802.11be) BE200 "Gale Peak"**, PCI **`8086:272b`**, on a PCIe bus,
  PCI revision 0x1a. The Linux driver `iwlwifi` reports 0x472 from the hardware
  revision register on the card. Bluetooth is a separate USB companion (`8087:0036`), out of
  scope for this plan.
- **Correction to prior notes:** the BE200 is a **discrete PCIe M.2 card, fully visible to
  the host** and driven by `iwlwifi` — it is *not* a CNVi radio claimed by the Intel ME.
  Earlier "CNVi taken by ME" notes were wrong for this machine; this is a normal PCIe
  driver problem.

macOS 27 ships no driver for any recent Intel Wi-Fi part, so the whole stack is ours: a
host driver for the BE200 plus an 802.11 layer macOS's network stack can use.

## What was built (evidence)

- **`AnathemaWiFi` + `AnxWiFi80211`** (drivers submodule) match the BE200, map the device,
  and complete firmware bring-up: the Gale Peak firmware loads, the PNVM loads, the chip
  reports a supported revision, firmware reaches **ALIVE** (API level observed), and the
  interface is enabled — observed in the kernel log on hardware.
- A reference boot on an emulated/other Intel card (AX201 class) exercised scan, join and
  reconnect paths at legacy rates; the BE200 is the open hardware target.

## Goal

Lynx associates to Wi-Fi over the BE200 and carries real traffic on a wireless `en`
interface — observed on hardware (association, DHCP, ping/throughput, hard line §2.4) —
with the USB dongle removed from the boot.

## Milestones

1. **✅ Gap analysis against the BE200** — the driver's Intel-family coverage and firmware
   path were read; `8086:272b` (Gale Peak) and its firmware image are identified (the
   tools download firmware; it is never committed, hard line §2.2).
2. **✅ PCIe attach + firmware load** — the kext matches `272b`, maps the device, loads and
   boots the firmware, and completes the init handshake to ALIVE.
3. **🟡 Scan + associate** — a scan trigger returns `kWiFiErrTimeout` (−60) with zero
   cached networks on both attempts; the scan counter increments on failures too, so it
   does not by itself prove the scan path. The timing is consistent with a command timeout
   (the per-command timeout is shorter than the scan completion window). The failing stage
   is unresolved and is being investigated offline; association (open/WPA2/WPA3) is not yet
   reached.
4. **❌ Data path + stability** — RX/TX aggregation, real throughput and survive
   roam/sleep; not started.

## Remainder

- **Resolve the scan failure** (command/notification timing) so a scan returns real
  networks, then associate and move to the data path (milestones 3–4). Keep network
  identifiers and credentials out of logs, the repo and reports (hard line §2.2).
- **Keep `AnathemaURE` as the wired interface and recovery path** until Wi-Fi carries real
  traffic. On Lynx the sole wired interface is a child of `AnathemaURE`; it negotiated
  1000 Mbit/s full duplex and carried traffic.
- **Deployment note:** the native Wi-Fi collection is **excluded from the deployed
  collection** because adding `IO80211Family` introduces an unresolved AMFI import on this
  private baseline. The Ethernet-style driver keeps the original unresolved list. Resolving
  the AMFI import is a prerequisite to shipping Wi-Fi in the deployed collection.
- **Survive sleep/reconnect.** Wireless reconnect and traffic after a wake are part of the
  integrated sleep validation in [0007](0007-low-power-sleep.md).

## Notes / risks

Wi-Fi 7 firmware + MVM is the long pole; expect several Lynx boot cycles, serialized with
the other on-hardware work (one macOS instance at a time).
