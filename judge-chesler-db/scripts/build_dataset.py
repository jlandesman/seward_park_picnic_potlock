#!/usr/bin/env python3
"""Build a searchable dataset of decisions by Hon. Ariel D. Chesler.

Sources (both public, no authentication required):

  1. Scrutinize (judges.scrutinize.org) -- a New York judicial-transparency
     nonprofit that maintains a per-judge index of published and NYSCEF
     decisions compiled from the New York Official Reports. This supplies the
     authoritative *index*: caption, year, slip-opinion number and the
     canonical nycourts.gov URL for every decision.

  2. CourtListener (Free Law Project) -- supplies full text for the decisions
     it carries, plus the appellate history: Appellate Division decisions that
     reviewed an order of "Ariel D. Chesler, J.".

Nothing in the output is invented. Fields that could not be sourced are left
null rather than guessed; fields derived by this script (rather than read from
a source) are named with an `_inferred` suffix and explained in the README.

Usage:
    python3 scripts/build_dataset.py            # incremental, uses cache
    python3 scripts/build_dataset.py --refresh  # ignore cache, refetch all
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

JUDGE_ID = "ariel-d-chesler"
JUDGE_NAME = "Ariel D. Chesler"

SCRUTINIZE_URL = f"https://judges.scrutinize.org/judge/{JUDGE_ID}/__data.json"
COURTLISTENER = "https://www.courtlistener.com/api/rest/v4"

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CACHE_DIR = ROOT / "data" / ".cache"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)

# CourtListener throttles anonymous clients aggressively; stay well under it.
REQUEST_DELAY = 4.0
_last_request = 0.0


# --------------------------------------------------------------------------
# HTTP helpers
# --------------------------------------------------------------------------

def fetch(url: str, cache_key: str | None = None, refresh: bool = False) -> str:
    """GET a URL as text, with an on-disk cache so reruns are cheap."""
    global _last_request

    cache_path = CACHE_DIR / f"{cache_key}.txt" if cache_key else None
    if cache_path and cache_path.exists() and not refresh:
        return cache_path.read_text(encoding="utf-8")

    delay = REQUEST_DELAY - (time.time() - _last_request)
    if delay > 0:
        time.sleep(delay)

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                body = response.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < 4:
                backoff = 15 * (attempt + 1)
                print(f"    rate limited, waiting {backoff}s", file=sys.stderr)
                time.sleep(backoff)
                continue
            raise
    else:  # pragma: no cover - loop always breaks or raises
        raise RuntimeError(f"could not fetch {url}")

    _last_request = time.time()
    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(body, encoding="utf-8")
    return body


def fetch_json(url: str, cache_key: str | None = None, refresh: bool = False):
    return json.loads(fetch(url, cache_key, refresh))


# --------------------------------------------------------------------------
# Source 1: Scrutinize decision index
# --------------------------------------------------------------------------

def devalue_flatten(node_data: list):
    """Resolve SvelteKit's `devalue` payload (a flat array of index refs)."""

    def resolve(index):
        value = node_data[index]
        if isinstance(value, dict):
            return {key: resolve(ref) for key, ref in value.items()}
        if isinstance(value, list):
            return [resolve(ref) for ref in value]
        return value

    return resolve(0)


def load_scrutinize(refresh: bool = False) -> dict:
    payload = fetch_json(SCRUTINIZE_URL, "scrutinize_judge", refresh)
    nodes = [n for n in payload["nodes"] if n and n.get("type") == "data"]
    # The first node carries page metadata; the second carries the judge record.
    for node in nodes:
        resolved = devalue_flatten(node["data"])
        if isinstance(resolved, dict) and "judge" in resolved:
            return resolved
    raise RuntimeError("could not locate judge node in Scrutinize payload")


SLIP_OP_RE = re.compile(r"(\d{4})_(\d+)\.(htm|pdf)$")


def parse_slip_op(link: str) -> tuple[str | None, bool]:
    """Return (slip-opinion citation, officially_reported) from a reporter URL.

    New York numbers slip opinions by series: 2xxxx decisions are selected for
    publication in the Official Reports (Misc 3d); 3xxxx and 5xxxx decisions
    carry a "(U)" suffix and are not officially reported.
    """
    match = SLIP_OP_RE.search(link)
    if not match:
        return None, False
    year, number = match.group(1), match.group(2)
    reported = number.startswith("2")
    suffix = "" if reported else "(U)"
    return f"{year} NY Slip Op {number}{suffix}", reported


# Anonymized captions (initials on both sides) are the Official Reports'
# convention for matrimonial and Family Court matters involving children.
ANONYMIZED_RE = re.compile(r"^(?:Matter of\s+)?[A-Z](?:\.[A-Z])*\.?(?:\s|$)")


def build_decisions(scrutinize: dict) -> list[dict]:
    decisions = []
    for group in scrutinize["decisions"]:
        category = group["id"]
        if category not in ("published", "nyscef"):
            continue
        for item in group["list"]:
            link = (item.get("link") or "").replace("http://www.", "https://www.")
            slip_op, reported = parse_slip_op(link)
            title = item["title"]
            decisions.append(
                {
                    "id": item["id"].replace(f"-{JUDGE_ID}", ""),
                    "title": title,
                    "year": item["year"],
                    "slip_op": slip_op,
                    "category": category,
                    "officially_reported": reported,
                    "is_criminal": item.get("isCriminal", False),
                    "anonymized_caption": bool(ANONYMIZED_RE.match(title)),
                    "url": link,
                    "source": "Scrutinize / NY Official Reports",
                    "text": None,
                    "text_source": None,
                }
            )
    decisions.sort(key=lambda d: (-d["year"], d["slip_op"] or ""))
    return decisions


# --------------------------------------------------------------------------
# Source 2: CourtListener (full text + appellate history)
# --------------------------------------------------------------------------

def courtlistener_search(query: str, refresh: bool = False) -> list[dict]:
    """Run a CourtListener opinion search, following pagination."""
    results = []
    url = (
        f"{COURTLISTENER}/search/?type=o&highlight=off"
        f"&q={urllib.parse.quote(query)}&order_by=dateFiled%20desc"
    )
    page = 0
    while url:
        page += 1
        key = f"cl_search_{re.sub(r'[^a-z0-9]+', '_', query.lower())}_{page}"
        payload = fetch_json(url, key, refresh)
        results.extend(payload.get("results", []))
        url = payload.get("next")
    return results


# The First Department decides these appeals by memorandum using a small set of
# fixed phrases. Searching for each phrase alongside the judge's name lets us
# label dispositions from text we can actually see, rather than guessing.
DISPOSITION_PHRASES = [
    "unanimously affirmed",
    "unanimously modified",
    "unanimously reversed",
    "unanimously vacated",
    "appeal unanimously dismissed",
]

DISPOSITION_LABELS = {
    "unanimously affirmed": "affirmed",
    "unanimously modified": "modified",
    "unanimously reversed": "reversed",
    "unanimously vacated": "vacated",
    "appeal unanimously dismissed": "appeal dismissed",
}


def strip_html(html: str) -> str:
    # Search snippets wrap hits in <mark>; drop those without inserting spaces
    # so phrases such as "(Ariel D. Chesler, J.)" survive intact.
    text = re.sub(r"(?i)</?mark>", "", html)
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#039;", "'")
        .replace("&rsquo;", "'")
        .replace("&ldquo;", '"')
        .replace("&rdquo;", '"')
    )
    return re.sub(r"\s+", " ", text).strip()


def normalize_citation(citation: str | None, fallback: str) -> str:
    """CourtListener stores some cites zero-padded and some not."""
    return re.sub(r"Slip Op 0*", "Slip Op ", citation or fallback)


def result_excerpt(result: dict) -> str | None:
    """Longest search snippet across a result's opinions.

    CourtListener's opinion endpoint requires an API token, but the search
    endpoint returns a text snippet anonymously. The snippet is real decision
    text -- just truncated -- so it is stored as an excerpt, never as the
    complete opinion.
    """
    snippets = [strip_html(o.get("snippet") or "") for o in result.get("opinions", [])]
    snippets = [s for s in snippets if s]
    return max(snippets, key=len) if snippets else None


def disposition_index(refresh: bool = False) -> dict[str, list[str]]:
    """Map appellate citation -> disposition phrases found in its text."""
    index: dict[str, list[str]] = {}
    for phrase in DISPOSITION_PHRASES:
        results = courtlistener_search(f'"{JUDGE_NAME}, J." "{phrase}"', refresh)
        for result in results:
            if result.get("court_id") != "nyappdiv":
                continue
            key = normalize_citation(
                (result.get("citation") or [None])[0], result["caseName"]
            )
            index.setdefault(key, [])
            if phrase not in index[key]:
                index[key].append(phrase)
        print(f"    {phrase}: {len(results)}")
    return index


DISPOSITION_TERMS = ["affirmed", "modified", "reversed", "dismissed", "withdrawn"]


def disposition_fallback(citation: str, refresh: bool = False) -> str | None:
    """Resolve a disposition when no standard phrase matched.

    Searches the decision for each bare disposition term. A single hit is
    conclusive; two or more (e.g. "modified ... otherwise affirmed") are
    ambiguous from a snippet alone, so the record stays null and points at the
    linked decision.
    """
    present = []
    for term in DISPOSITION_TERMS:
        results = courtlistener_search(f'"{citation}" "{term}"', refresh)
        if any(r.get("court_id") == "nyappdiv" for r in results):
            present.append(term)
    if len(present) == 1:
        term = present[0]
        return "appeal dismissed" if term == "dismissed" else term
    return None


ORDER_DATE_RE = re.compile(
    r"\(%s,?\s*J\.?\),?\s*(?:entered|dated|rendered)\s*(?:on or about\s*)?"
    r"([A-Z][a-z]+\s+\d{1,2},\s*\d{4})" % re.escape(JUDGE_NAME)
)


def build_appeals(refresh: bool = False) -> list[dict]:
    """Appellate Division decisions reviewing an order of Judge Chesler."""
    raw = courtlistener_search(f'"{JUDGE_NAME}, J."', refresh)
    print("  detecting dispositions...")
    dispositions = disposition_index(refresh)

    appeals, seen = [], set()
    for result in raw:
        if result.get("court_id") != "nyappdiv":
            continue
        citation = (result.get("citation") or [None])[0]
        key = normalize_citation(citation, result["caseName"])
        if key in seen:
            continue
        seen.add(key)

        excerpt = result_excerpt(result)
        official_url = next(
            (o.get("download_url") for o in result.get("opinions", [])
             if o.get("download_url")),
            None,
        )
        matched = dispositions.get(key, [])
        order_date = ORDER_DATE_RE.search(excerpt) if excerpt else None

        if len(matched) == 1:
            disposition, basis = DISPOSITION_LABELS[matched[0]], "standard phrase"
        elif citation:
            disposition = disposition_fallback(citation, refresh)
            basis = "term match" if disposition else None
        else:
            disposition, basis = None, None

        appeals.append(
            {
                "case_name": result["caseName"],
                "date_filed": result.get("dateFiled"),
                "citation": citation,
                "docket": result.get("docketNumber") or None,
                "courtlistener_url": "https://www.courtlistener.com"
                + result["absolute_url"],
                "official_url": (official_url or "").replace(
                    "http://www.", "https://www."
                ) or None,
                "excerpt": excerpt,
                # Empty when none of the standard phrases matched; consult the
                # linked decision in that case.
                "disposition": disposition,
                "disposition_basis": basis,
                "disposition_phrases": matched,
                "reviewed_order_date": order_date.group(1) if order_date else None,
            }
        )

    appeals.sort(key=lambda a: a["date_filed"] or "", reverse=True)
    return appeals


def attach_excerpts(decisions: list[dict], refresh: bool = False) -> None:
    """Attach a text excerpt for the decisions CourtListener actually carries.

    Only officially reported decisions (the 2xxxx slip-opinion series) are
    carried; unreported "(U)" decisions live solely on nycourts.gov, which is
    linked per record instead.
    """
    for decision in decisions:
        if not decision["slip_op"] or not decision["officially_reported"]:
            continue
        cite = decision["slip_op"].replace("(U)", "")
        for result in courtlistener_search(f'"{cite}"', refresh):
            if result.get("court_id") == "nyappdiv":
                continue
            excerpt = result_excerpt(result)
            if not excerpt:
                continue
            decision["text"] = excerpt
            decision["text_source"] = "CourtListener (search excerpt)"
            decision["courtlistener_url"] = (
                "https://www.courtlistener.com" + result["absolute_url"]
            )
            decision["date_filed"] = result.get("dateFiled")
            decision["court_reported"] = result.get("court")
            print(f"    excerpt: {decision['slip_op']}")
            break


# --------------------------------------------------------------------------
# Assignment history (documented; used to label each decision's bench)
# --------------------------------------------------------------------------

ASSIGNMENTS = [
    {
        "from": "2019-01-01",
        "to": "2021-12-31",
        "court": "New York City Civil Court; designated to Family Court, Bronx County",
    },
    {
        "from": "2022-01-01",
        "to": "2024-12-31",
        "court": "Supreme Court, New York County (Acting Justice, Matrimonial Part)",
    },
    {
        "from": "2025-01-01",
        "to": None,
        "court": "Supreme Court, New York County (City IAS Part)",
    },
]


def assignment_for_year(year: int) -> str | None:
    for entry in ASSIGNMENTS:
        start = int(entry["from"][:4])
        end = int(entry["to"][:4]) if entry["to"] else 9999
        if start <= year <= end:
            return entry["court"]
    return None


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="ignore the cache")
    parser.add_argument("--skip-text", action="store_true",
                        help="index only; do not look up decision full text")
    args = parser.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    print("Fetching decision index from Scrutinize...")
    scrutinize = load_scrutinize(args.refresh)
    judge = scrutinize["judge"]
    decisions = build_decisions(scrutinize)
    print(f"  {len(decisions)} decisions indexed")

    for decision in decisions:
        decision["bench_inferred"] = assignment_for_year(decision["year"])

    if not args.skip_text:
        print("Looking up decision excerpts on CourtListener...")
        attach_excerpts(decisions, args.refresh)

    print("Fetching appellate history from CourtListener...")
    appeals = build_appeals(args.refresh)
    print(f"  {len(appeals)} appellate decisions reviewing this judge")

    published = [d for d in decisions if d["category"] == "published"]
    dataset = {
        "judge": {
            "name": judge["name"],
            "scrutinize_id": judge["id"],
            "court": judge["courtType"],
            "county": judge["county"],
            "current_status": judge["currentStatus"],
            "term_start": judge["currentTermStart"],
            "term_end": judge["currentTermEnd"],
            "years_on_bench": judge["yearsOnBench"],
            "judicial_directory_url": judge["link"],
            "assignment_history": ASSIGNMENTS,
        },
        "meta": {
            "generated_by": "scripts/build_dataset.py",
            "index_snapshot": scrutinize["meta"]["updated"],
            "decision_count": len(decisions),
            "published_count": len(published),
            "nyscef_count": len(decisions) - len(published),
            "officially_reported_count": sum(
                1 for d in decisions if d["officially_reported"]
            ),
            "with_excerpt": sum(1 for d in decisions if d["text"]),
            "appeal_count": len(appeals),
            "sources": [
                {
                    "name": "Scrutinize",
                    "url": f"https://judges.scrutinize.org/judge/{JUDGE_ID}",
                    "role": "decision index (caption, year, slip opinion, link)",
                },
                {
                    "name": "CourtListener (Free Law Project)",
                    "url": "https://www.courtlistener.com",
                    "role": "full text where available; appellate history",
                },
                {
                    "name": "New York Official Reports",
                    "url": "https://www.nycourts.gov/reporter/",
                    "role": "canonical text of every decision (linked per record)",
                },
            ],
            "coverage_note": (
                "Covers decisions written to the New York Official Reports "
                "slip-opinion service. Trial-court rulings issued from the "
                "bench or filed only to a case docket are not publicly "
                "indexed and are not included."
            ),
        },
        "decisions": decisions,
        "appeals": appeals,
    }

    out = DATA_DIR / "decisions.json"
    out.write_text(json.dumps(dataset, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nWrote {out.relative_to(ROOT)}")
    print(f"  decisions: {len(decisions)}  (excerpt for {dataset['meta']['with_excerpt']})")
    print(f"  appeals:   {len(appeals)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
