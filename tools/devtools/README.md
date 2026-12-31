# devtools: Apple's command line tools and Homebrew on Anathema

For a Mac running Anathema 27.3 on an Intel or AMD processor. Paste this into Terminal, as an administrator:

```
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/summythq/anathema/main/tools/devtools/install.sh)"
```

It shows Apple's licence, and goes on only after you typed `AGREE`. Then it asks whether you want Homebrew. It needs
about 9 GB free while it works and downloads 1 GB. If it is interrupted, paste the line again: it goes on where it stopped.

**You add this yourself, by your own choice.** These are Apple's developer tools 26.6, programs made for macOS 26. Nothing
of them is in Anathema's images, its installer, its releases or this repository, and no file of macOS 27.3 is replaced.

**An optional add-on, tried only in virtual machines so far** (installed Anathema 0.1.4 and 0.1.5), not on a real PC. Homebrew needs
an Anathema release newer than 0.1.5.

## What you get

| | |
|---|---|
| Command Line Tools 26.6 | clang, Swift 6.3, git, make, python3 and the rest, in `/Library/Developer/CommandLineTools` |
| macOS 26.5 SDK | what everything is built with by default |
| macOS 27.3 SDK | only for Homebrew, which asks for one. C and C++ work with it, Swift does not (made by a newer Swift) |
| Homebrew, if you say yes | in `/usr/local`, its usual place on Intel, set up the way its own installer does it |

Everything comes from Apple's servers (Homebrew from its own). The size and sha256 of each file are fixed in the script, and
Apple's signature on each package is checked before anything is unpacked.

## What is different from a normal installation

- Apple's package refuses macOS 27, so the tools are unpacked instead of installed. No receipt is written, because Apple's
  installer didn't run. So **Software Update doesn't know this installation**, and `brew config` shows **`CLT: unknown`**.
  Homebrew warns that newer tools are available and goes on.
- Don't follow that warning's advice (delete the tools, `xcode-select --install`), and don't install newer tools that
  Software Update may offer: Apple's tools 27 run on Apple silicon only.
- The 15.4 SDK of Apple's package is left out.
- In the 27.3 SDK the names of a processor kind the 26.6 linker doesn't know (`arm64e.x1`) are taken out of the `.tbd`
  files, and `SDKSettings.plist` is left out, so that Apple's tools go on using 26.5 by default.
- Homebrew's own installer stops on Intel processors. This script does the same steps by hand. Homebrew itself isn't changed.
- `sudo` never runs Homebrew. Folders in `/usr/local` that belong to root stay root's; Homebrew's group may add to them, but
  not replace root's files.

## What doesn't work

- `lldb`.
- Homebrew on Anathema 0.1.5 and older: `brew` stops at its own sandbox check, so it needs a newer Anathema. The script tests
  that. Where the check fails it installs only the tools and says so.
- Swift packages that insist on the 27 SDK when built from source: age-plugin-se, bluetoothconnector, fx-upscale,
  licenseplist, swiftformat, xcodes, yap.
- Formulae that need the full Xcode and have no ready-made package for Intel: asccli, ascelerate, blueutil, ccmux,
  chisel, dart-sdk, dartaotruntime, deno, dosbox-x, dotnet, draw-things-cli, duck, envoy, fastlane, gfxutil, iblinter,
  imagesnap, ios-deploy, lispkit, macvim, mockolo, mtoc, nef, ocmtoc, openj9, openjdk@17, openjdk@21, openjdk@25,
  peekaboo, periphery, planck, protoc-gen-grpc-swift, qt@5, qtwebengine, sing-box, skip, sourcekitten, sourcery, swift,
  swift-format, swift-protobuf, swift-section, swiftdraw, swiftlint, swiftly, terminal-notifier, unar, v8, vapor,
  vcfexpress, vulkan-tools, xclogparser, xcode-kotlin, xcodegen, xcp, xcresultparser, xcsift, xctesthtmlreport.

## Homebrew on Intel

[Homebrew's support page](https://docs.brew.sh/Support-Tiers) puts Intel in Tier 3: it "has stopped building new bottles for
Intel systems, and will remove the ability to run Homebrew on Intel systems in or after September 2027". On 30 December 2026
1,106 formulae have a ready-made package for every system and 2,940 one for Intel; for 4,598 there is none, and brew builds
them here (counted that day in Homebrew's own list, <https://formulae.brew.sh/api/formula.json>: the 8,644 formulae that are
not disabled, by their bottle files; the two lists above are from the same count). Ready-made for example: jq, tree, htop.
Built here: xz, ripgrep, openssl@3, python@3.14, cmake, git, node, ffmpeg, go, rust. The large ones take hours.

## Undo

```
/bin/bash "/Library/Application Support/Anathema Developer Tools/install.sh" --uninstall
```

It removes the files it installed and nothing else, and asks separately about Homebrew. Settings and data that Homebrew's
packages keep in `/usr/local/etc` and `/usr/local/var` stay, and it names them (`ca-certificates` for example). So do your own
Homebrew settings in `~/.homebrew`, and `~/.bundle`, which `brew test` fills and other Ruby programs use too. Tools or an Xcode
that were there before are never touched: if there are any, the script says so and stops.

## Without questions

`--accept-license` works only together with `--license-sha256 SUM`, the sum of the text you accepted before; the text is still
printed. `--homebrew yes` or `no` answers the other question. Exit codes: 1 failed, 2 wrong option, 3 licence not accepted,
4 other tools are there, 5 tools installed, but this version of Anathema can't run Homebrew yet.

## Tests

`python3 tools/devtools/test_devtools.py` runs the script on Linux or macOS with stand-ins for Apple's programs and planted faults.
