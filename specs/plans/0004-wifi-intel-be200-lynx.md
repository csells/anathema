# 0004 — Real Wi-Fi on Lynx: Intel BE200 (Gale Peak, Wi-Fi 7)

Status: **Active** — started 2026-12-27. Lynx has working wired internet only through a
USB RTL8153 dongle (`AnathemaURE`), used as a stand-in for the real wireless hardware.
This plan brings up Lynx's actual Wi-Fi card — an **Intel BE200** — so macOS has native
wireless, removing the dongle workaround.

## The hardware (measured on Lynx, 2026-12-27)

- **Intel Wi-Fi 7 (802.11be) BE200 "Gale Peak"**, PCI **`8086:272b`** (subsystem
  `8086:00f0`), on PCIe bus **`09:00.0`**, Linux driver **`iwlwifi`**, netdev `wlp9s0f0`.
- Bluetooth companion is a separate USB device (`8087:0036`, Intel BE200 Bluetooth).

**Correction to prior notes:** the BE200 is a **discrete PCIe M.2 card, fully visible to
the host** and driven by `iwlwifi` — it is **not** a CNVi radio claimed by the Intel ME.
Earlier "CNVi taken by ME" notes were wrong for this machine; Wi-Fi bring-up is a normal
PCIe driver problem, not an ME-ownership problem. That is good news — it is tractable.

## Why there is no Apple driver

macOS 27 ships no driver for any recent Intel Wi-Fi part (Apple's Intel Wi-Fi was
Broadcom/older Intel on Intel Macs, none for BE200). So the whole stack is ours: a
host driver for the BE200 plus an 802.11 layer macOS's network stack can use.

## What we already have (verify in milestone 1)

- `tools/m27/kext/AnathemaWiFi` and `tools/m27/kext/AnxWiFi80211` — an existing Anathema
  Wi-Fi driver + 802.11 layer (the 2026-12-27 upstream catch-up brought in Intel
  coverage). Milestone 1 establishes what chips/firmware they currently support and how
  far they get on the BE200 (`272b`), to size the gap to Gale Peak.
- `AnathemaURE` wired dongle — stays as the fallback until Wi-Fi is real.

## Goal

Lynx associates to Chris's eero network over the BE200 and carries real traffic on
`en`/`enN` wireless — observed on hardware (association, DHCP, `ping`/throughput) per
hard line §2.4 — with the USB dongle removed from the boot.

## Milestones

1. **Gap analysis against the BE200.** Read `AnathemaWiFi`/`AnxWiFi80211`: which Intel
   families, firmware (`.ucode`), MVM/op-mode and RX/TX paths they implement, and whether
   `8086:272b` (Gale Peak) is in their match/firmware tables. Identify the exact firmware
   image the BE200 needs and where it comes from (the tools download, never commit it).
   Reference points: Linux `iwlwifi` (GPL — behavior reference only, re-derived) and
   OpenBSD `iwx(4)` (ISC — the model `AnathemaURE` was ported from, a friendlier license).
2. **PCIe attach + firmware load.** Get the kext to match `272b`, map BAR0, load and boot
   the Gale Peak firmware, and complete the init handshake (ALIVE), observed in the kernel
   log on hardware.
3. **Scan + associate (open/WPA2/WPA3).** Bring up the MVM op-mode enough to scan, and
   associate to the eero (WPA2/WPA3-PSK), with the 802.11 layer handing frames to the
   macOS network stack.
4. **Data path + stability.** RX/TX aggregation, real throughput, survive roaming/sleep;
   then drop the USB dongle from the Lynx boot and confirm Wi-Fi-only internet.

## Notes / risks

- Wi-Fi 7 firmware + MVM is the long pole; expect several Lynx boot cycles. Bluetooth
  (the USB companion) is out of scope for this plan.
- Keep all firmware blobs out of git (hard line §2.2); the pipeline fetches them.
