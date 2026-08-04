# Decisions of Hon. Ariel D. Chesler — searchable database

A searchable index of every decision by **Hon. Ariel D. Chesler** that appears in
the New York Official Reports slip-opinion service, together with the Appellate
Division decisions that reviewed his orders.

**148 decisions** (2019–2025) · **34 appellate decisions** reviewing him ·
index snapshot 2026-06-17.

Open `index.html` in a browser. It is one self-contained file — no server, no
build step, no network access required.

```
judge-chesler-db/
├── index.html                  generated, self-contained searchable page
├── data/decisions.json         the dataset (also usable on its own)
└── scripts/
    ├── build_dataset.py        fetches sources → data/decisions.json
    ├── build_site.py           data + template → index.html
    └── site_template.html      page template
```

## Who this is

Ariel D. Chesler was elected to the New York City Civil Court in 2018 and
designated a Judge of the Family Court (Bronx County). In December 2021 he was
appointed an Acting Supreme Court Justice in New York County, assigned to the
Matrimonial Part, and in January 2025 to a City IAS Part. Much of the docket is
matrimonial and family law, which is why most captions are anonymized to party
initials.

## What you can search and filter

**Decisions tab** — free-text search over caption, slip-opinion citation and
year; filters for Published vs NYSCEF, officially reported vs unreported,
anonymized vs named captions, and year. Every caption links to the canonical
text on nycourts.gov.

**Appellate history tab** — the 34 First Department decisions whose text names
"Ariel D. Chesler, J." as the judge below, filterable by disposition
(affirmed / modified / reversed / appeal dismissed) and year, each showing the
date of the order under review.

## Coverage — read this before drawing conclusions

This covers decisions **written to the Official Reports slip-opinion service**.
That is the complete public record of his written decisions, but it is not every
ruling he has made: rulings issued from the bench, and orders filed only to a
case docket without being sent to the Law Reporting Bureau, are not publicly
indexed anywhere and are not here.

Within that scope the index breaks down as:

| Category | Count | What it means |
| --- | ---: | --- |
| Published | 106 | Sent to the Official Reports. Of these, **9** are *officially reported* (the 2xxxx slip-opinion series, printed in Miscellaneous Reports 3d); the other 97 carry a "(U)" suffix and are unreported. |
| NYSCEF | 42 | Posted through the e-filing system with a 3xxxx(U) slip-opinion number. All are from 2025 — the source's NYSCEF collection does not reach back further. |

Two further limits worth knowing:

- **No full text.** The canonical text of every decision is on nycourts.gov,
  which blocks automated access, and CourtListener's full-text endpoint requires
  an API token. Each record therefore links to its decision rather than
  reproducing it. Free-text search runs over captions, citations and the
  excerpts that are available — searching for a legal topic like "custody" will
  not match a decision whose text is not included.
- **Appellate history is not linked to specific decisions.** An Appellate
  Division decision identifies the order under review by date, not by
  slip-opinion number, and those orders are usually not among the published
  decisions. The two tabs are therefore parallel records, not a join.

## Provenance of every field

Nothing in the dataset is invented. Fields are either read from a source or
derived by a documented rule; where neither was possible the field is `null`.

| Field | Where it comes from |
| --- | --- |
| `title`, `year`, `url`, `category` | Scrutinize's index of the Official Reports |
| `slip_op`, `officially_reported` | Parsed from the reporter URL (`2025_25132.htm` → `2025 NY Slip Op 25132`; the leading digit of the number gives the series) |
| `anonymized_caption` | Caption begins with party initials |
| `bench_inferred` | The judge's documented assignment history mapped onto the decision year — **inferred**, not stated on the record |
| `text`, `text_source` | CourtListener search snippet where available (1 decision); otherwise `null` |
| `appeals[].disposition` | The First Department's standard phrasing ("unanimously affirmed" / "modified" / "reversed") found in the decision's text. 30 of 34 resolved this way; 2 more by a single unambiguous term. The remaining 2 both modified and affirmed in part, so they stay `null` rather than be forced into one bucket. |
| `appeals[].reviewed_order_date` | The "(Ariel D. Chesler, J.), entered …" clause in the appellate text (32 of 34) |

## Sources

- [Scrutinize](https://judges.scrutinize.org/judge/ariel-d-chesler) — a New York
  judicial-transparency nonprofit; supplies the decision index.
- [CourtListener](https://www.courtlistener.com) (Free Law Project) — supplies
  the appellate history and available excerpts.
- [New York Official Reports](https://www.nycourts.gov/reporter/) — the
  canonical text of every decision, linked per record.

## Rebuilding

```sh
python3 scripts/build_dataset.py     # refresh the data (cached; --refresh to force)
python3 scripts/build_site.py        # regenerate index.html
```

`build_dataset.py` needs only the standard library. It throttles itself to stay
inside CourtListener's anonymous rate limit, so a cold run takes a few minutes;
responses are cached under `data/.cache/` (not committed).

---

A research aid, not an official record of the court. Verify against the linked
decision before relying on anything here.
