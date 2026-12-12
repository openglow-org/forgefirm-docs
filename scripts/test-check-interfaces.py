#!/usr/bin/env python3
# Copyright 2026 514 LLC d/b/a OpenGlow
# Written by Scott Wiederhold
# SPDX-License-Identifier: MIT
"""The interface lint's G-code rules, held to pages that break them.

A lint that passes a wrong page is worse than none, so each rule gets a
page it must refuse and the page it must pass. The inventory here is a
small one of the shape grblHAL-glowforge publishes (tests/codes.json).
"""

import importlib.util
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "check_interfaces", Path(__file__).with_name("check-interfaces.py")
)
lint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lint)

INV = {
    "g": ["G0"],
    "m": ["M3"],
    "dollar": {"$H": "ok", "$HX": "error:5", "$J": "error:3", "$REBOOT": "error:3"},
    "settings": {"110": "6000.000"},
    "realtime": {"0x18": "reset"},
}

GOOD = """
## G-codes

| Code | What it does here |
|---|---|
| `G0` | Rapid move. |

## M-codes

| Code | What it does here |
|---|---|
| `M3` | Laser on. |
| `M160`-`M179` | Extension M-codes: refused unless a package answers. |

## `$` commands

| Command | What it does |
|---|---|
| `$H` | Homes. |
| `$HX` | Refused with `error:5`. |
| `$J` | Jogs. |

## Settings

| Setting | Default | What it is |
|---|---|---|
| `$110` | 6000 | X maximum rate. |

## Realtime bytes

| Command | What it does |
|---|---|
| `0x18` (`^X`) | Soft reset. |
"""

CASES = [
    ("the page that holds every rule", GOOD, []),
    (
        "a command this build answers with error:3",
        GOOD.replace("| `$J` | Jogs. |", "| `$J` | Jogs. |\n| `$REBOOT` | Restarts the controller. |"),
        ["GRBL row: $REBOOT"],
    ),
    (
        "a code the controller lacks, in a row that says refused",
        GOOD.replace("| `G0` | Rapid move. |", "| `G0` | Rapid move. |\n| `G38.2` | A probe, refused by the lid. |"),
        ["GRBL row: G38.2"],
    ),
    (
        "a code with no row",
        GOOD.replace("| `M3` | Laser on. |\n", ""),
        ["GRBL code: M3"],
    ),
    (
        "a default that differs",
        GOOD.replace("| `$110` | 6000 |", "| `$110` | 5000 |"),
        ["GRBL default: $110"],
    ),
]


def main() -> int:
    failed = 0
    for name, page, want in CASES:
        got = lint.grbl_findings(INV, page)
        ok = len(got) == len(want) and all(g.startswith(w + " ") for g, w in zip(got, want))
        print(("ok  " if ok else "FAIL") + f" {name}")
        if not ok:
            failed += 1
            print(f"     wanted {want}, got {got}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
