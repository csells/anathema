#!/usr/bin/env python3
"""Overlay tar for the 27 root: second batch of Tahoe x86_64 stand-ins (tahoe_x86b/), the files the user cannot
read on this Mac (Tahoe copies), and the boot diag daemon. Ownership comes from the 27 file's lstat when it
exists, else root:wheel."""
import os, io, stat, sys, tarfile, time
import machox
from srcroot import owner_of
import build_root as br

W = os.path.dirname(os.path.abspath(__file__))
D = os.environ.get('M27_DATA', W)  # data dir: tahoe_x86*, exports_all.txt, dsmos, build.log (pipeline sets it)
SRC = os.path.join(D, 'tahoe_x86b')
TPL = 'System/Library/Templates/Data/'


def add_bytes(tf, rel, data, st=None, mode=0o644, uid=0, gid=0):
    ti = tarfile.TarInfo(rel)
    if st is not None:
        ti.mode, ti.uid, ti.gid, ti.mtime = stat.S_IMODE(st.st_mode), st.st_uid, st.st_gid, int(st.st_mtime)
    else:
        ti.mode, ti.uid, ti.gid, ti.mtime = mode, uid, gid, int(time.time())
    ti.size = len(data)
    tf.addfile(ti, io.BytesIO(data))


def main():
    tf = tarfile.open(fileobj=sys.stdout.buffer, mode='w|', format=tarfile.PAX_FORMAT)
    n = w = 0
    aot = br.aot_targets()  # m27aot builds these; no Tahoe stand-in
    for dirpath, _dirs, files in os.walk(SRC):
        for fn in files:
            a = os.path.join(dirpath, fn)
            rel = os.path.relpath(a, SRC)
            dst = rel[len(TPL):] if rel.startswith(TPL) else rel
            if dst in aot:
                continue
            st0 = os.lstat(a)
            if stat.S_ISLNK(st0.st_mode):
                continue
            os.chmod(a, st0.st_mode | 0o400)
            with open(a, 'rb') as f:
                data = f.read()
            os.chmod(a, st0.st_mode)
            if machox.kind(data[:8]):
                t = machox.x86_slice(data)
                if t is None:
                    sys.stderr.write(f'no x86 slice {rel}\n')
                    continue
                ex = br.load_exports()
                missing = {s for s, weak in machox.imports(t).items() if not weak and s not in ex}
                if missing:
                    t, c = machox.weaken(t, missing)
                    w += c
                data = t
            st = owner_of(dst)
            if st is None:
                add_bytes(tf, dst, data, None, mode=stat.S_IMODE(st0.st_mode))
            else:
                add_bytes(tf, dst, data, st)
            n += 1
    # M27_WATCHDOG=<seconds>: a self-recovering test boot. A LaunchDaemon reboots macOS back to the previous OS
    # (the firmware's BootOrder[0], which Fedora leaves pointed at itself and launches macOS as a one-shot BootNext)
    # after N seconds, UNLESS /private/var/run/anathema-stay exists — so a boot that fails to reach a usable desktop
    # recovers on its own without a power-cycle, while a boot that works can be kept up (SSH in over the new NIC and
    # touch the stay file, or create it from a success hook) for a human to look at the panel. /var/run is tmpfs, so
    # the stay file clears every boot and the watchdog re-arms. The reboot is warm, so it honors BootOrder[0].
    wd = os.environ.get('M27_WATCHDOG')
    if wd and wd.isdigit():
        sh = ('#!/bin/sh\n'
              'exec >/dev/console 2>&1\n'
              'N=%s; i=0\n'
              'echo "anathema-watchdog: armed for $N s (touch /private/var/run/anathema-stay to stand down)"\n'
              'while [ $i -lt $N ]; do\n'
              '  [ -e /private/var/run/anathema-stay ] && { echo "anathema-watchdog: stay file present, standing down"; exit 0; }\n'
              '  /bin/sleep 5; i=$((i+5))\n'
              'done\n'
              '[ -e /private/var/run/anathema-stay ] && { echo "anathema-watchdog: stay file present, standing down"; exit 0; }\n'
              'echo "anathema-watchdog: timeout after $N s, rebooting to the previous OS"\n'
              '/sbin/reboot\n') % wd
        add_bytes(tf, 'usr/local/bin/anathema-watchdog.sh', sh.encode(), mode=0o755)
        wdplist = (b'<?xml version="1.0" encoding="UTF-8"?>\n'
                   b'<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                   b'<plist version="1.0"><dict>\n'
                   b'<key>Label</key><string>com.anathema.watchdog</string>\n'
                   b'<key>ProgramArguments</key><array><string>/bin/sh</string><string>/usr/local/bin/anathema-watchdog.sh</string></array>\n'
                   b'<key>RunAtLoad</key><true/>\n'
                   b'</dict></plist>\n')
        add_bytes(tf, 'Library/LaunchDaemons/com.anathema.watchdog.plist', wdplist, mode=0o644)
        sys.stderr.write(f'watchdog armed: reboot to previous OS after {wd}s unless /private/var/run/anathema-stay\n')
    if os.environ.get('M27_NODIAG'):  # public builds: no boot diag daemon
        tf.close()
        sys.stderr.write(f'overlay files {n} weakened {w}\n')
        return
    with open(os.path.join(W, 'm27diag.sh'), 'rb') as f:
        add_bytes(tf, 'usr/local/bin/m27diag.sh', f.read(), mode=0o755)
    plist = b'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.anathema.m27diag</string>
<key>ProgramArguments</key><array><string>/bin/sh</string><string>/usr/local/bin/m27diag.sh</string></array>
<key>RunAtLoad</key><true/>
</dict></plist>
'''
    add_bytes(tf, 'Library/LaunchDaemons/com.anathema.m27diag.plist', plist, mode=0o644)
    tf.close()
    sys.stderr.write(f'overlay files {n} weakened {w}\n')


if __name__ == '__main__':
    main()
