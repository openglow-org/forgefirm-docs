#!/usr/bin/env python3
"""Interface coverage lint.

Moving the contracts onto this site created one risk: a page can drift from
the code it describes. This lint is the answer to it.

It reads the source revisions the site declares in ``mkdocs.yml`` under
``extra.sources``, extracts every interface those sources expose, and fails
if the site does not document one:

- **sysfs attributes** of ``glowforge.ko``, from the UAPI header;
- **HTTP routes** of ``forgectrl``, from its route table;
- **machine settings keys**, from the validated-key table;
- **GRBL codes**: every G-code, M-code, ``$`` command, ``$`` setting and
  realtime byte in ``grblHAL-glowforge``'s ``tests/codes.json``, the
  inventory its CI holds to the controller. Each must have a row on the G-code
  reference page, in its own section's table: the code in backticks in the
  row's first cell (a code followed by a space and its words counts, and in
  the realtime table only the ``0x`` form counts). A ``$`` command the
  controller answers ``error:3`` bare (a form that needs ``=``, or one this
  build leaves out) is not required. The other way, a row may name only a
  code the inventory holds, unless the row says the code is refused, and a
  setting's Default cell must be the value the controller reports.

Prints one line per finding as ``KIND: name (source)`` and exits 1 if there
were any.

Where the sources come from
---------------------------
A sibling checkout is used when one exists (the layout the build scripts
expect), reading each file at the declared revision with ``git show``. That
keeps the lint offline for a developer. When the revision is not in the local
object store, or there is no sibling checkout, the repository is cloned into
a temporary directory. ``--worktree`` reads the sibling checkout as it stands
instead, which is what to use while an interface change and its documentation
are still uncommitted.

Bump the declared revisions alongside the recipe pins.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

GITHUB_ORG = "https://github.com/openglow-org"

# Where each interface is declared. One entry per extractor.
SOURCES = {
    "kernel-module-glowforge": ["src/uapi/glowforge.h"],
    "forgectrl": ["src/main.c"],
    "grblHAL-glowforge": ["tests/codes.json"],
}

# The page that must name every GRBL code.
CODES_PAGE = DOCS / "usage" / "gcode-reference.md"

# Attributes that exist in the header but are not a sysfs interface.
ATTR_SKIP = {
    # Group directory names, not attributes.
    "CNC_GROUP_NAME",
    "PIC_GROUP_NAME",
    "THERMAL_GROUP_NAME",
    "HEAD_GROUP_NAME",
    "LED_GROUP_NAME",
}


def fail(msg: str) -> None:
    print(f"check-interfaces: {msg}", file=sys.stderr)
    sys.exit(2)


# --------------------------------------------------------------------------
# Getting the sources


def declared_revisions() -> dict[str, str]:
    """Read ``extra.sources`` out of mkdocs.yml without a YAML dependency."""
    text = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    block = re.search(r"^[ \t]*sources:[ \t]*\n((?:[ \t]+\S.*\n|[ \t]*\n)+)", text, re.M)
    if not block:
        fail(
            "mkdocs.yml declares no 'sources:' block under 'extra:'. "
            "Add one naming each source repository and its revision."
        )
    revs = dict(
        re.findall(r"^\s+([A-Za-z0-9._-]+):\s*([0-9a-f]{7,40})\s*$", block.group(1), re.M)
    )
    missing = set(SOURCES) - set(revs)
    if missing:
        fail("mkdocs.yml extra.sources is missing: " + ", ".join(sorted(missing)))
    return revs


def read_source(repo: str, rev: str, paths: list[str], worktree: bool) -> dict[str, str]:
    """Return {path: contents} for one repository at the declared revision."""
    sibling = ROOT.parent / repo

    def git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
        )

    if sibling.is_dir():
        if worktree:
            out = {}
            for p in paths:
                f = sibling / p
                if not f.is_file():
                    fail(f"{repo}: {p} not found in the sibling checkout")
                out[p] = f.read_text(encoding="utf-8", errors="replace")
            head = git(["rev-parse", "HEAD"], sibling).stdout.strip()
            if head and not head.startswith(rev):
                print(
                    f"note: reading {repo} working tree at {head[:12]}, "
                    f"not the declared {rev[:12]}"
                )
            return out
        # Try the declared revision from the local object store first.
        got, out = True, {}
        for p in paths:
            r = git(["show", f"{rev}:{p}"], sibling)
            if r.returncode != 0:
                got = False
                break
            out[p] = r.stdout
        if got:
            return out
        print(f"note: {repo} revision {rev[:12]} is not in the local checkout; cloning")

    if shutil.which("git") is None:
        fail("git is not on PATH")
    tmp = Path(tempfile.mkdtemp(prefix=f"ifacelint-{repo}-"))
    try:
        url = f"{GITHUB_ORG}/{repo}.git"
        r = subprocess.run(
            ["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", url, str(tmp)],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            fail(f"cannot clone {url}: {r.stderr.strip()}")
        r = subprocess.run(
            ["git", "fetch", "--quiet", "--depth", "1", "origin", rev],
            cwd=tmp,
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            fail(f"{repo}: cannot fetch {rev}: {r.stderr.strip()}")
        out = {}
        for p in paths:
            r = subprocess.run(
                ["git", "show", f"{rev}:{p}"], cwd=tmp, capture_output=True, text=True
            )
            if r.returncode != 0:
                fail(f"{repo}: {p} not found at {rev}")
            out[p] = r.stdout
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------
# Extractors


def sysfs_attributes(header: str) -> set[str]:
    """Every ``#define ATTR_x name`` in the module's UAPI header."""
    found = set()
    for macro, name in re.findall(
        r"^#define\s+(ATTR_[A-Z0-9_]+)\s+([A-Za-z0-9_]+)\s*$", header, re.M
    ):
        if macro in ATTR_SKIP:
            continue
        found.add(name)
    return found


def http_routes(main_c: str) -> set[str]:
    """Every path in forgectrl's route table."""
    return {
        path
        for _method, path in re.findall(
            r'\{\s*"(GET|POST|PUT|DELETE|PATCH)"\s*,\s*"([^"]+)"', main_c
        )
    }


def settings_keys(main_c: str) -> set[str]:
    """Every key in forgectrl's validated-settings table: a key, then a
    validator whose name carries ``valid`` (``valid_mm``,
    ``logs_valid_level``, ``tray_offset_valid``), then the secret flag."""
    return set(
        re.findall(
            r'^\s*\{\s*"([a-z][a-z0-9_]*)"\s*,\s*[a-z0-9_]*valid[a-z0-9_]*\s*,\s*[01]\s*\}',
            main_c,
            re.M,
        )
    )


# A per-logger level key: the site names the form once, with every logger.
LOG_KEY = re.compile(r"log_([a-z0-9]+)_(disk|remote)")


def read_inventory(codes_json: str) -> dict:
    try:
        return json.loads(codes_json)
    except ValueError as e:
        fail(f"grblHAL-glowforge tests/codes.json does not parse: {e}")


def grbl_codes(inv: dict) -> set[str]:
    """Every code of the controller's inventory the reference must name."""
    names = set(inv.get("g", [])) | set(inv.get("m", []))
    names |= {c for c, answer in inv.get("dollar", {}).items() if answer != "error:3"}
    names |= {"$" + n for n in inv.get("settings", {})}
    names |= set(inv.get("realtime", {}))
    return names


# The reference page's sections that list codes, by heading.
CODE_SECTIONS = {
    "G-codes": "g",
    "M-codes": "m",
    "`$` commands": "dollar",
    "Settings": "settings",
    "Realtime bytes": "realtime",
}


def code_section(code: str) -> str:
    """The section whose table must hold a code's row."""
    if code.startswith("0x"):
        return "realtime"
    if re.fullmatch(r"\$\d+", code):
        return "settings"
    if code.startswith("$"):
        return "dollar"
    return "g" if code.startswith("G") else "m"


def page_rows(page: str) -> list[tuple[str, list[str], list[str]]]:
    """(section, the codes in the first cell, the cells) for every table row
    of the page's code sections. A code is the first word of a backticked
    token (`G10 L2` is G10); in the realtime table only the 0x form counts
    (`^X` is its name)."""
    rows, section = [], None
    for line in page.splitlines():
        if line.startswith("## "):
            section = CODE_SECTIONS.get(line[3:].strip())
            continue
        if section and line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            toks = [t.split()[0] for t in re.findall(r"`([^`]+)`", cells[0]) if t.split()]
            if section == "realtime":
                toks = [t for t in toks if t.startswith("0x")]
            if toks:
                rows.append((section, toks, cells))
    return rows


def same_value(page: str, inv: str) -> bool:
    try:
        a, b = float(page), float(inv)
    except ValueError:
        return page == inv
    return abs(a - b) <= 0.0005 * max(1.0, abs(b))


# `$` commands the inventory's bare question cannot reach, so it records
# `error:3` for a command the controller takes: `$J` wants its `=<move>`,
# and `$SLP` its setting `$62`.
TAKEN_ASKED_BARE = {"$J", "$SLP"}

# The M-codes an extension answers: the controller takes none of them by
# itself, and the reference names the range by its ends.
EXTENSION_M = {"M160", "M179"}


def grbl_findings(inv: dict, page: str) -> list[str]:
    """The reference page against the inventory: a code with no row, a row
    for a code the controller does not take, a default that differs."""
    held = set(inv.get("g", [])) | set(inv.get("m", [])) | grbl_codes(inv)
    held |= TAKEN_ASKED_BARE | EXTENSION_M
    rows = page_rows(page)
    named = {(sec, t) for sec, toks, _ in rows for t in toks}
    out = [
        f"GRBL code: {c} (grblHAL-glowforge): no row on the G-code reference"
        for c in sorted(grbl_codes(inv))
        if (code_section(c), c) not in named
    ]
    for sec, toks, cells in rows:
        out += [
            f"GRBL row: {t} (grblHAL-glowforge): the controller does not take it"
            for t in toks
            if t not in held
        ]
        if sec == "settings" and len(cells) > 1:
            want = inv.get("settings", {}).get(toks[0][1:])
            if want is not None and not same_value(cells[1], want):
                out.append(
                    f"GRBL default: {toks[0]} (grblHAL-glowforge): the page {cells[1]}, "
                    f"the controller {want}"
                )
    return out


# --------------------------------------------------------------------------
# The site side


def site_text() -> str:
    return "\n".join(
        p.read_text(encoding="utf-8") for p in sorted(DOCS.rglob("*.md"))
    )


def documented(name: str, text: str, kind: str) -> bool:
    """A name is documented when the site names it, as code or in a heading.

    An attribute may be written bare or with its group (``pic/lid_ir_1``), so
    a path separator in front of it is allowed. A route must match whole: the
    ``/status`` route is not documented by a mention of ``/cool/status``. A
    route's ``:id`` parameter is written ``<id>`` in prose, so each parameter
    segment matches either form. A per-logger level key (``log_sensors_disk``)
    is documented by the form ``log_<logger>_disk`` and its logger named as
    code (`` `sensors` ``).
    """
    log_key = LOG_KEY.fullmatch(name) if kind == "settings key" else None
    if log_key:
        logger, dest = log_key.groups()
        return (
            f"log_<logger>_{dest}" in text
            and re.search(r"`" + re.escape(logger) + r"`", text) is not None
        )
    if kind == "HTTP route":
        parts = []
        for seg in name.split("/"):
            if seg.startswith(":"):
                parts.append(r"(?::\w+|<[^>]+>|\{[^}]+\})")
            else:
                parts.append(re.escape(seg))
        body = "/".join(parts)
        pattern = r"(?<![A-Za-z0-9_/-])" + body + r"(?![A-Za-z0-9_/-])"
    else:
        # Bare, or qualified by its sysfs group.
        pattern = r"(?<![A-Za-z0-9_-])" + re.escape(name) + r"(?![A-Za-z0-9_-])"
    return re.search(pattern, text) is not None


# --------------------------------------------------------------------------


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--worktree",
        action="store_true",
        help="read the sibling checkouts as they stand, not the declared revisions",
    )
    args = ap.parse_args()

    revs = declared_revisions()
    src = {
        repo: read_source(repo, revs[repo], paths, args.worktree)
        for repo, paths in SOURCES.items()
    }

    header = src["kernel-module-glowforge"]["src/uapi/glowforge.h"]
    main_c = src["forgectrl"]["src/main.c"]
    inv = read_inventory(src["grblHAL-glowforge"]["tests/codes.json"])
    codes = grbl_codes(inv)

    interfaces = [
        ("sysfs attribute", sorted(sysfs_attributes(header)), "kernel-module-glowforge"),
        ("HTTP route", sorted(http_routes(main_c)), "forgectrl"),
        ("settings key", sorted(settings_keys(main_c)), "forgectrl"),
        ("GRBL code", sorted(codes), "grblHAL-glowforge"),
    ]

    for kind, names, repo in interfaces:
        if not names:
            fail(
                f"extracted no {kind}s from {repo}. The declaration it reads has "
                "probably moved; fix the extractor rather than the count."
            )

    text = site_text()
    page = CODES_PAGE.read_text(encoding="utf-8") if CODES_PAGE.is_file() else ""
    findings = [
        f"{kind}: {name} ({repo})"
        for kind, names, repo in interfaces
        if kind != "GRBL code"
        for name in names
        if not documented(name, text, kind)
    ]
    findings += grbl_findings(inv, page)

    total = sum(len(n) for _, n, _ in interfaces)
    for f in findings:
        print(f)
    if findings:
        print(f"{len(findings)} undocumented interface(s) of {total} checked")
        print(
            "Each one is an interface the firmware exposes and this site does "
            "not name. Document it, or remove it from the code."
        )
        return 1
    print(f"interfaces: clean ({total} checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
