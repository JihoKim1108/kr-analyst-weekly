"""RV-16: verify vendor/research-ui/v1 matches its manifest (and the hub source when it is checked out next to us).

Usage: python scripts/check_ui_sync.py [--hub PATH]   (exit 1 on any mismatch)"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "research-ui" / "v1"


def digest(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and p.name != "manifest.json" and not p.name.startswith(".")}


def css_hash(files: dict[str, str]) -> str:
    return hashlib.sha256("".join(files[k] for k in ("tokens.css", "base.css", "components.css", "charts.css")).encode()).hexdigest()[:16]


def main(argv: list[str]) -> int:
    hub = Path(argv[argv.index("--hub") + 1]) if "--hub" in argv else ROOT.parent / "jihokim1108.github.io"
    man = json.loads((VENDOR / "manifest.json").read_text())
    got = digest(VENDOR)
    problems = [f"vendor differs from its manifest: {k}" for k in sorted(set(got) | set(man["files"]))
                if got.get(k) != man["files"].get(k)]
    if css_hash(got) != man["css_hash"]:
        problems.append("css_hash mismatch")
    src = hub / "assets" / "research-ui" / "v1"
    if src.exists():
        hub_files = digest(src)
        problems += [f"vendor differs from hub source: {k}" for k in sorted(set(got) | set(hub_files))
                     if got.get(k) != hub_files.get(k)]
        where = f"hub {src}"
    else:
        where = "manifest only (hub checkout not found)"
    for p in problems:
        print("FAIL", p)
    print(f"research-ui v1 css_hash {man['css_hash']} · {len(got)} files · checked against {where}: "
          f"{'OK' if not problems else 'MISMATCH'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
