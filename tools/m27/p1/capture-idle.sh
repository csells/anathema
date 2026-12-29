#!/bin/bash
# One read-only snapshot on the P1. Keep the boot session ID in private evidence.
set -euo pipefail
export LC_ALL=C
echo "boot $(sysctl -n kern.bootsessionuuid)"
echo "ws $(pgrep -x WindowServer)"
echo "gpu_timeouts $(sysctl -n debug.nvaccel_surface_gpu_timeouts)"
# Capture any refresh activity during display sleep on the private driver.
if sysctl debug.xeintelfb_vbl_state 2>/dev/null; then
    ioreg -r -c XeGfxIntelFramebuffer -d 1 -l -w0 | sed -n \
        -e 's/.*"XeGfx VBL paused" = \([A-Za-z]*\).*/XeGfxVBLpaused \1/p' \
        -e 's/.*"IOPowerManagement" = {.*"CurrentPowerState"=\([0-9]*\).*/XeGfxFB_PS \1/p'
fi
pmset -g batt | sed -n "s/^Now drawing from '\(.*\)'$/source \1/p"
sysctl kern.sleeptime kern.waketime
ioreg -r -c AnathemaHWP -l -w0 | grep '"AnathemaHWP '
ioreg -r -c AnathemaLid -d 1 -l -w0 | grep -E '"Anathema (polling paused|polling resumes)"'
ioreg -r -n IODisplayWrangler -d 1 -l -w0 |
    sed -n 's/.*"CurrentPowerState"=\([0-9]*\).*/display \1/p'
echo "start $(date +%s)"
ioreg -r -c AnathemaLowPower -l -w0 | grep -E '"Anathema (LPS0|LPIT)'
echo "finish $(date +%s)"
