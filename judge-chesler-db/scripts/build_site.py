#!/usr/bin/env python3
"""Inline data/decisions.json into the page template to produce index.html.

The result is a single self-contained file: no build step, no server, no
network. Open it directly, or serve the directory anywhere static.

    python3 scripts/build_site.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "scripts" / "site_template.html"
DATASET = ROOT / "data" / "decisions.json"
OUTPUT = ROOT / "index.html"


def main() -> int:
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))

    # Drop the search-index helper fields; the page rebuilds them at load time.
    payload = json.dumps(dataset, ensure_ascii=False, separators=(",", ":"))
    # `</script>` inside JSON would close the host <script> tag early.
    payload = payload.replace("</", "<\\/")

    html = TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", payload)
    OUTPUT.write_text(html, encoding="utf-8")

    size = OUTPUT.stat().st_size
    print(f"Wrote {OUTPUT.relative_to(ROOT)} ({size / 1024:.0f} KB)")
    print(f"  {dataset['meta']['decision_count']} decisions, "
          f"{dataset['meta']['appeal_count']} appeals")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
