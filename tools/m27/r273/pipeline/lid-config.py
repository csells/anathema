"""Select just the embedded controller and lid for a staged laptop test."""
import argparse
from pathlib import Path
import plistlib


def configure(path, mode):
    if mode not in ("observe", "policy"):
        raise ValueError("expected observe or policy")
    plist = plistlib.loads(path.read_bytes())
    entries = plist["IOKitPersonalities"]
    selected = {}
    for name in ("AnathemaEC", "AnathemaLid"):
        if entries[name]["IOClass"] != name:
            raise ValueError(f"unexpected driver for {name}")
        selected[name] = entries[name]
    selected["AnathemaLid"]["AnathemaLidObserveOnly"] = mode == "observe"
    plist["IOKitPersonalities"] = selected
    path.write_bytes(plistlib.dumps(plist, sort_keys=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plist", type=Path)
    parser.add_argument("mode", choices=["observe", "policy"])
    args = parser.parse_args()
    configure(args.plist, args.mode)
