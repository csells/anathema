#!/usr/bin/env python3
"""Host tests of install.sh: the real script with its folder, addresses and sums exchanged, and stand-ins for macOS's
programs. Planted faults must end with nothing installed. Needs bash and perl: python3 tools/devtools/test_devtools.py"""
import hashlib
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.environ.get("DEVTOOLS_SCRIPT", os.path.join(HERE, "install.sh"))
LICENSE = "{\\rtf1 the terms}"
ROOT_CA = "B0B1730ECBC7FF4505142C49F1295E6EDA6BCAED7E2C68C5BE91B5A11001F024"
TBD = """--- !tapi-tbd
tbd-version:     4
targets:         [ x86_64-macos, arm64e-macos, arm64e.x1-macos,
                   arm64e.x1-maccatalyst ]
exports:
  - targets:         [ arm64e.x1-macos, x86_64-macos ]
    symbols:         [ _a, _b ]
...
"""

FAKES = {
    "uname": 'case $1 in -m) echo ${T_MACHINE:-x86_64} ;; *) echo Darwin ;; esac',
    "sw_vers": "echo ${T_VERSION:-27.3}",
    "id": 'case $1 in -u) echo ${T_UID:-$(command -p id -u)} ;; *) echo ${T_GROUPS:-staff admin} ;; esac',
    "sudo": 'echo "$*" >> "$T/sudo.log"; [ "$1" != -v ] || exit ${T_NOPASSWORD:-0}; [ "$1" != -n ] || { [ -z "$T_NOPASSWORD" ] || exit 1; shift; }; [ "$1" != -- ] || shift; exec "$@"',
    "shasum": 'shift 2; exec sha256sum "$@"',   # Linux may lack it
    "chown": ":", "chgrp": ":", "sleep": 'case $1 in 50) exec /bin/sleep 1 ;; esac',
    "install": 'a=(); while [ $# -gt 0 ]; do case $1 in -o|-g) shift ;; *) a+=("$1") ;; esac; shift; done; exec "$T/real/install" "${a[@]}"',
    "df": 'echo head; echo "disk 1 1 ${T_FREE_KB:-99000000} 1% /"',
    "xmllint": 'sed -n "s/^license://p" "$3"',
    "textutil": 'while [ $# -gt 1 ]; do [ "$1" != -output ] || o=$2; shift; done; { echo "SHOWN TERMS"; cat "$1"; } > "$o"',
    "xcode-select": 'echo "${T_SELECTED-$T/root/Library/Developer/CommandLineTools}"',
    # a sandbox that holds refuses the write; the stand-in for an old one lets it through
    "sandbox-exec": 'shift 2; if [ -n "$T_OLD_SANDBOX" ]; then exec "$@"; else echo ran; exit 1; fi',
    "clang++": 'printf "#!/bin/sh\\necho C++ works\\n" > a; chmod +x a',
    "swiftc": '[ -z "$T_NOSWIFT" ] || { echo "swift broke"; exit 1; }; printf "#!/bin/sh\\necho Swift works true\\n" > b; chmod +x b',
    "git": "echo git version 2", "make": "echo GNU Make 3", "python3": "echo Python 3.9",
    "curl": '''
while [ $# -gt 1 ]; do [ "$1" != -o ] || o=$2; shift; done; n=${1##*/}
echo "$n" >> "$T/curl.log"
[ -z "$T_NONET" ] || { echo "curl: (6) no host" >&2; exit 6; }
have=0; [ ! -f "$o" ] || have=$(wc -c < "$o")
if [ "$n" = "$T_CUT" ]; then tail -c +$((have + 1)) "$T/srv/$n" | head -c 100 >> "$o"; exit 18; fi
if [ "$n" = "$T_HANG" ]; then head -c 100 "$T/srv/$n" > "$o"; touch "$T/hangs"; /bin/sleep 5; exit 18; fi
tail -c +$((have + 1)) "$T/srv/$n" >> "$o"''',
    "pkgutil": '''
case $1 in
--pkg-info) [ -n "$T_RECEIPT" ] ;;
--check-signature)
    [ "$(basename "$2")" != "$T_UNSIGNED" ] || { echo "   Status: no signature"; exit 1; }
    s="signed Apple Software"; [ "$(basename "$2")" != "$T_DEVSIGNED" ] || s="signed by a developer certificate issued by Apple"
    r=ROOT_CA; [ "$(basename "$2")" != "$T_OTHERROOT" ] || r=C${r#?}
    printf '   Status: %s\\n    3. Apple Root CA\\n           %s\\n             %s\\n' "$s" "$(echo $r | cut -c1-40 | sed 's/../& /g')" "$(echo $r | cut -c41- | sed 's/../& /g')" ;;
--expand-full)
    [ -z "$T_ABORT" ] || { kill -TERM $(cat "$HOME/Library/Caches/AnathemaDevTools/lock/pid"); /bin/sleep 1; }
    [ -z "$T_FILLS_UP" ] || { mkdir "$3"; echo "Could not unarchive"; exit 1; }
    mkdir -p "$3/Payload/Library/Developer"; cp -RPp "$T/pay/$(basename "$2")" "$3/Payload/Library/Developer/CommandLineTools" ;;
esac'''.replace("ROOT_CA", ROOT_CA),
}

GIT = """#!/bin/bash
case "$*" in
*fetch*) [ -z "$T_NOGITHUB" ] || exit 128 ;;
*"tag --list"*) echo 7.0.24; echo 7.0.23 ;;
*checkout*) mkdir -p bin Library; printf '#!/bin/sh\\necho brew "$@" >> "$T/brew.log"; echo Homebrew 7\\n' > bin/brew; chmod +x bin/brew ;;
esac
"""


def tree(d):
    """every path below d with type, mode and content"""
    out = {}
    for p, ds, fs in os.walk(d):
        for n in ds + fs:
            f = os.path.join(p, n)
            s = os.lstat(f)
            out[os.path.relpath(f, d)] = (oct(s.st_mode), os.readlink(f) if os.path.islink(f) else open(f, "rb").read() if stat.S_ISREG(s.st_mode) else None)
    return out


class DevTools(unittest.TestCase):
    def setUp(self):
        self.t = t = os.path.realpath(tempfile.mkdtemp(prefix="devtools-test-"))
        self.addCleanup(shutil.rmtree, t, True)
        for d in "bin real srv pay home root/Library/Application\tSupport root/usr/local/sbin root/usr/local/lib root/Applications tmp".split(" "):
            os.makedirs(os.path.join(t, d.replace("\t", " ")))
        os.symlink(shutil.which("install"), t + "/real/install")
        for n, body in FAKES.items():
            self.write("bin/" + n, "#!/bin/bash\n" + body + "\n", 0o755)
        # what Anathema has in /usr/local
        self.write("root/usr/local/sbin/anathema-bootfix", "root runs this\n", 0o755)
        os.symlink("/Library/Anathema/libvulkan.dylib", t + "/root/usr/local/lib/libvulkan.dylib")
        # what the packages unpack to
        self.write("pay/tools.pkg/usr/bin/clang", "#!/bin/sh\necho clang\n", 0o755)
        self.write("pay/tools.pkg/usr/bin/git", GIT, 0o755)
        self.write("pay/tools.pkg/Library/a file with spaces", "x")
        self.write("pay/sdk26.pkg/SDKs/MacOSX26.5.sdk/SDKSettings.plist", "26.5")
        os.symlink("MacOSX26.5.sdk", t + "/pay/sdk26.pkg/SDKs/MacOSX26.sdk")
        self.write("pay/swiftold.pkg/usr/lib/swift-5.0/x.dylib", "x")
        for n in ("SDKSettings.plist", "SDKSettings.json"):
            self.write("pay/sdk27.pkg/SDKs/MacOSX27.3.sdk/" + n, "27.3")
        self.write("pay/sdk27.pkg/SDKs/MacOSX27.3.sdk/usr/lib/libz.tbd", TBD)
        os.symlink("MacOSX27.3.sdk", t + "/pay/sdk27.pkg/SDKs/MacOSX27.sdk")
        rows = []
        for n in "tools.dist sdk27.dist tools.pkg sdk26.pkg swiftold.pkg sdk27.pkg".split():
            data = (n + "\n" + ("license:" + LICENSE + "\n" if n.endswith("dist") else "z" * 5000)).encode()
            self.write("srv/" + n, data)
            rows.append("%s %d %s https://apple.invalid/%s" % (n, len(data), hashlib.sha256(data).hexdigest(), n))
        s = open(SCRIPT).read()
        for pat, new in ((r'(?m)^ROOT="".*$', "ROOT=" + t + "/root"), (r"(?m)^SAFE_PATH=.*$", "SAFE_PATH=%s/bin:/usr/bin:/bin" % t),
                         (r'(?s)FILES="\\\n.*?"', 'FILES="\\\n' + "\n".join(rows) + '"'),
                         (r"(?m)^LICENSE_SHA=\S+", "LICENSE_SHA=" + hashlib.sha256(LICENSE.encode()).hexdigest())):
            s, n = re.subn(pat, lambda _: new, s, count=1)
            self.assertEqual(n, 1, pat)
        self.script = self.write("install.sh", s)
        self.root = t + "/root"
        self.clt = self.root + "/Library/Developer/CommandLineTools"
        self.state = self.root + "/Library/Application Support/Anathema Developer Tools"
        self.cache = t + "/home/Library/Caches/AnathemaDevTools"
        self.before = tree(self.root)

    def write(self, name, data, mode=0o644):
        p = os.path.join(self.t, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())
        os.chmod(p, mode)
        return p

    def env(self, kw):
        return dict({"PATH": os.environ["PATH"], "HOME": self.t + "/home", "T": self.t, "TMPDIR": self.t + "/tmp"}, **{"T_" + k: str(v) for k, v in kw.items()})

    def run_(self, *args, inp="AGREE\ny\n", rc=0, **kw):
        r = subprocess.run(["/bin/bash", "-c", open(self.script).read(), "bash", *args], input=inp, capture_output=True, text=True, env=self.env(kw), timeout=60)
        self.out = r.stdout + r.stderr
        self.assertEqual(r.returncode, rc, self.out)
        self.assertEqual(os.listdir(self.t + "/tmp"), [])
        self.assertFalse(os.path.exists(self.cache + "/lock"))
        return self.out

    def nothing(self):
        now = tree(self.root)
        now.pop("Library/Developer", None)
        self.assertEqual(now, self.before)

    def log(self, n):
        p = self.t + "/" + n
        return open(p).read() if os.path.exists(p) else ""

    # ---- the good way

    def test_install_all(self):
        out = self.run_()
        self.assertIn("SHOWN TERMS", out)
        self.assertLess(out.index("SHOWN TERMS"), out.index("Downloading"))
        self.assertIn("Software Update doesn't know", out)
        self.assertIn("CLT: unknown", out)
        self.assertIn("September 2027", out)
        sdks = self.clt + "/SDKs/"
        self.assertEqual(os.readlink(sdks + "MacOSX.sdk"), "MacOSX26.5.sdk")
        self.assertEqual(sorted(os.listdir(sdks)), ["MacOSX.sdk", "MacOSX26.5.sdk", "MacOSX26.sdk", "MacOSX27.sdk"])
        self.assertFalse(os.path.islink(sdks + "MacOSX27.sdk"))
        self.assertEqual(sorted(os.listdir(sdks + "MacOSX27.sdk")), ["SDKSettings.json", "usr"])
        self.assertEqual(open(sdks + "MacOSX27.sdk/usr/lib/libz.tbd").read(),
                         TBD.replace("[ x86_64-macos, arm64e-macos, arm64e.x1-macos,\n                   arm64e.x1-maccatalyst ]", "[ x86_64-macos, arm64e-macos ]").replace("[ arm64e.x1-macos, x86_64-macos ]", "[ x86_64-macos ]"))
        self.assertTrue(os.path.exists(self.clt + "/usr/lib/swift-5.0/x.dylib"))
        self.assertEqual(os.readlink(self.root + "/usr/local/bin/brew"), "../Homebrew/bin/brew")
        self.assertIn("update --force --quiet", self.log("brew.log"))
        self.assertEqual(stat.S_IMODE(os.stat(self.root + "/usr/local/sbin").st_mode) & 0o777, 0o755)  # the tester's own folder stays as it is
        self.assertEqual([f for f in os.listdir(self.cache) if f.endswith(".pkg")], [])
        self.assertIn("sha256", open(self.state + "/license-accepted.txt").read())
        # no receipt is ever written, forgotten or looked for in Apple's store
        self.assertNotIn("/Library/Apple", open(SCRIPT).read())
        self.assertNotRegex(self.log("sudo.log"), r"receipts|--forget|installer")
        self.assertFalse(os.path.exists(self.root + "/Library/Developer/.anathema-devtools"))

    def test_roots_folders_get_the_sticky_bit(self):
        # [ -O ] is false for root's folders on a real Mac; here every folder is the tester's
        s = open(self.script).read()
        self.assertIn('[ -O "$PREFIX/$d" ] ||', s)
        self.write("install.sh", s.replace('[ -O "$PREFIX/$d" ] ||', "false ||"))
        self.run_()
        self.assertEqual(stat.S_IMODE(os.stat(self.root + "/usr/local/sbin").st_mode), 0o1775)
        self.run_("--uninstall", inp="y\n")
        self.nothing()

    def test_second_run_changes_nothing(self):
        self.run_()
        a, n = tree(self.root), self.log("curl.log")
        out = self.run_(inp="")
        self.assertIn("already installed", out)
        self.assertEqual((tree(self.root), self.log("curl.log")), (a, n))

    def test_no_homebrew_then_later(self):
        out = self.run_(inp="AGREE\nn\n")
        self.assertIn("paste the line again", out)
        self.assertFalse(os.path.exists(self.root + "/usr/local/bin"))
        self.run_(inp="\n")            # Enter = yes
        self.assertTrue(os.path.exists(self.root + "/usr/local/bin/brew"))

    def test_end_of_input_is_no_to_homebrew(self):
        self.run_(inp="AGREE\n")
        self.assertFalse(os.path.exists(self.root + "/usr/local/bin"))

    def test_too_old_for_brew(self):
        out = self.run_(inp="AGREE\n", rc=5, OLD_SANDBOX=1)
        self.assertIn("this version of Anathema can't run it yet", out)
        self.assertIn("Update Anathema, then paste the line again", out)
        self.assertTrue(os.path.exists(self.clt))
        self.assertFalse(os.path.exists(self.root + "/usr/local/bin"))
        self.run_(inp="y\n")

    # ---- licence

    def test_wrong_word(self):
        for word in ("", "agree\n", "yes\n", "AGREE \n", " AGREE\n", "\n"):
            self.run_(inp=word, rc=3)
            self.nothing()
        self.assertNotIn(".pkg", self.log("curl.log"))
        self.assertFalse(os.path.exists(self.cache + "/license-accepted.txt"))

    def test_accept_switch(self):
        good = hashlib.sha256(LICENSE.encode()).hexdigest()
        self.run_("--accept-license", inp="", rc=3)
        self.run_("--accept-license", "--license-sha256", "0" * 64, inp="", rc=3)
        self.run_("--license-sha256", good, inp="", rc=3)
        self.nothing()
        self.assertIn("SHOWN TERMS", self.run_("--accept-license", "--license-sha256", good, "--homebrew", "no", inp=""))

    def test_changed_licence(self):
        s = open(self.script).read()
        self.write("install.sh", re.sub(r"(?m)^LICENSE_SHA=\S+", "LICENSE_SHA=" + "0" * 64, s))
        self.assertIn("not the text", self.run_(rc=1))
        self.nothing()

    # ---- downloads

    def test_wrong_hash(self):
        for n in ("tools.dist", "sdk27.pkg"):
            good = open(self.t + "/srv/" + n, "rb").read()
            self.write("srv/" + n, good[:-1] + b"!")
            self.assertIn("sha256 differs", self.run_(rc=1))
            self.nothing()
            self.assertFalse(os.path.exists(self.cache + "/" + n) or os.path.exists(self.cache + "/" + n + ".part"))
            self.write("srv/" + n, good)
        self.run_()

    def test_cut_download_goes_on(self):
        self.assertIn("not complete", self.run_(rc=1, CUT="sdk26.pkg"))
        self.nothing()
        self.assertEqual(os.path.getsize(self.cache + "/sdk26.pkg.part"), 300)
        n = self.log("curl.log").count("tools.pkg")
        out = self.run_(inp="y\n")          # the licence was accepted already
        self.assertIn("accepted this text in the run before", out)
        self.assertIn("SHOWN TERMS", out)
        self.assertEqual(self.log("curl.log").count("tools.pkg"), n)

    def test_damaged_cache_is_fetched_again(self):
        self.run_(rc=1, CUT="sdk26.pkg")
        p = self.cache + "/tools.pkg"
        size = os.path.getsize(p)
        self.write(p, b"y" * size)
        self.run_(inp="y\n")

    def test_no_network(self):
        self.assertIn("Check the network", self.run_(rc=1, NONET=1))
        self.nothing()

    def test_full_disk(self):
        self.assertIn("too little free space", self.run_(rc=1, FREE_KB=5000000))
        self.nothing()
        self.assertEqual(self.log("curl.log"), "")

    def test_disk_fills_up_while_unpacking(self):
        out = self.run_(rc=1, FILLS_UP=1)
        self.assertIn("unpacking tools.pkg failed. Nothing was installed.", out)
        self.assertIn("8000 MB are needed", out)
        self.assertFalse(os.path.exists(self.root + "/Library/Developer"))
        self.assertTrue(os.path.exists(self.t + "/home/Library/Caches/AnathemaDevTools/tools.pkg"))
        self.run_(inp="y\n")

    # ---- signatures

    def test_signature(self):
        for kw in ({"UNSIGNED": "tools.pkg"}, {"UNSIGNED": "sdk27.pkg"}, {"DEVSIGNED": "sdk26.pkg"}, {"OTHERROOT": "swiftold.pkg"}):
            self.assertRegex(self.run_(rc=1, **kw), "no valid signature|not signed by Apple")
            self.nothing()

    def test_changed_between_download_and_unpacking(self):
        self.write("bin/cp", '#!/bin/bash\n/bin/cp "$@"; case "$*" in *tools.pkg*) echo x >> "${@: -1}" ;; esac\n', 0o755)
        self.assertIn("changed after the download", self.run_(rc=1))
        self.nothing()

    # ---- what is there already

    def test_foreign_tools(self):
        os.makedirs(self.clt + "/usr/bin")
        self.before = tree(self.root)
        self.assertIn("already on this Mac", self.run_(rc=4))
        self.run_("--uninstall", inp="")
        self.assertEqual(tree(self.root), self.before)

    def test_receipt_xcode_selected(self):
        self.run_(rc=4, RECEIPT=1)
        self.run_(rc=4, SELECTED="/Volumes/x/Xcode.app/Contents/Developer")
        os.makedirs(self.root + "/Applications/Xcode-26.app")
        self.before = tree(self.root)
        self.assertIn("Xcode-26.app", self.run_(rc=4))
        self.nothing()

    def test_foreign_homebrew(self):
        self.write("root/usr/local/Homebrew/mine", "x")
        self.before = tree(self.root)
        self.assertIn("left alone", self.run_(inp="AGREE\n"))
        self.run_("--uninstall", inp="y\n")
        self.nothing()

    def test_wrong_system(self):
        for kw in ({"MACHINE": "arm64"}, {"VERSION": "26.5"}, {"VERSION": "27.4"}, {"UID": 0}, {"GROUPS": "staff"}):
            self.run_(rc=1, **kw)
        self.nothing()
        self.run_(rc=1, NOPASSWORD=1)
        self.nothing()

    # ---- interruptions

    def test_abort_while_unpacking(self):
        self.assertIn("interrupted", self.run_(rc=1, ABORT=1))
        self.nothing()
        self.assertFalse(os.path.exists(self.root + "/Library/Developer/.anathema-devtools"))
        self.run_(inp="y\n")

    def test_killed_and_locked(self):
        p = subprocess.Popen(["/bin/bash", self.script], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=self.env({"HANG": "tools.pkg"}), start_new_session=True)
        p.stdin.write(b"AGREE\ny\n")
        p.stdin.flush()
        for _ in range(100):
            if os.path.exists(self.t + "/hangs"):
                break
            time.sleep(0.1)
        r = subprocess.run(["/bin/bash", self.script], input="", capture_output=True, text=True, env=self.env({}))
        self.assertEqual((r.returncode, "already running" in r.stderr), (1, True), r.stderr)
        self.assertTrue(os.path.exists(self.cache + "/lock"))      # the second one leaves the first one's lock
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        p.stdin.close()
        self.nothing()
        self.run_(inp="y\n")               # a dead one's lock stops nobody

    def test_homebrew_download_fails_and_goes_on(self):
        self.assertIn("Homebrew's download failed", self.run_(rc=1, NOGITHUB=1))
        out = self.run_(inp="y\n")
        self.assertIn("already installed", out)
        self.run_("--uninstall", inp="y\n")
        self.nothing()

    def test_broken_tools_are_reported(self):
        self.assertIn("a check of the tools failed", self.run_(rc=1, NOSWIFT=1))
        self.run_("--uninstall", inp="")
        self.nothing()

    # ---- undo

    def test_uninstall(self):
        os.makedirs(self.root + "/usr/local/share/an empty one of the user's")
        self.before = tree(self.root)
        self.run_()
        # a package brew installed, and a file of the user's own
        self.write("root/usr/local/Cellar/jq/1/bin/jq", "x")
        os.symlink("../Cellar/jq/1/bin/jq", self.root + "/usr/local/bin/jq")
        self.write("root/usr/local/etc/jq.conf", "mine")
        os.makedirs(self.root + "/usr/local/lib/pkgconfig/empty")
        self.write("home/Library/Caches/Homebrew/x", "x")
        self.write("home/.homebrew/trust.json", "{}")
        self.write("root/Library/Developer/CommandLineTools/usr/lib/mine", "mine")
        out = self.run_("--uninstall", inp="y\n")
        now = tree(self.root)
        for p in ("usr/local/etc", "usr/local/etc/jq.conf", "Library/Developer/CommandLineTools", "Library/Developer/CommandLineTools/usr",
                  "Library/Developer/CommandLineTools/usr/lib", "Library/Developer/CommandLineTools/usr/lib/mine", "Library/Developer"):
            now.pop(p)
        self.assertEqual(now, self.before)
        self.assertIn("jq.conf" if "jq.conf" in out else "usr/local/etc", out)
        self.assertIn("usr/lib/mine", out)
        self.assertNotIn("No such file", out)
        self.assertFalse(os.path.exists(self.t + "/home/Library/Caches/Homebrew"))
        self.assertIn("home/.homebrew", out)
        self.assertTrue(os.path.exists(self.t + "/home/.homebrew/trust.json"))
        self.run_("--uninstall", inp="")           # harmless a second time

    def test_uninstall_keeps_homebrew_unless_asked(self):
        self.run_()
        self.run_("--uninstall", inp="\n")
        self.assertTrue(os.path.exists(self.root + "/usr/local/bin/brew"))
        self.assertFalse(os.path.exists(self.clt))
        self.run_("--uninstall", inp="y\n")
        self.nothing()

    def test_uninstall_after_apples_installer(self):
        self.run_("--homebrew", "no", inp="AGREE\n")
        a = tree(self.clt)
        self.assertIn("left alone", self.run_("--uninstall", inp="", RECEIPT=1))
        self.assertEqual(tree(self.clt), a)

    def test_kept_copy_uninstalls(self):
        self.run_()
        self.assertEqual(open(self.state + "/install.sh").read().rstrip("\n"), open(self.script).read().rstrip("\n"))

    def test_cut_script_does_nothing(self):
        s = open(self.script).read()
        for cut in (len(s) // 3, len(s) // 2, len(s) - 20):
            subprocess.run(["/bin/bash", "-c", s[:cut]], input="AGREE\ny\n", capture_output=True, text=True, env=self.env({}))
        self.nothing()
        self.assertEqual(self.log("sudo.log") + self.log("curl.log"), "")


if __name__ == "__main__":
    unittest.main(argv=sys.argv)
