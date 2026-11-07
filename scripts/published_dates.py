#!/usr/bin/env python3
"""Write the online publication date of each entry into bibliography/publications.bib.

Adds `published = {YYYY-MM-DD}` to every entry that has none: the first full
date among Crossref's `published-online`, `published-print` and `posted` (for
preprints), else Crossref's `created` (DOI registration, close to the online
date) if it falls in the entry's year or the year before, or the arXiv posting date for entries with only an `eprint`.
Entries without a resolvable full date keep just their `year`.

bib2content.py turns the field into the page's `date`, which the RSS feed
uses as pubDate. The visible year stays the print year from `year`.

Usage: python3 scripts/published_dates.py [--force] [KEY ...]
"""
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_abstract as fa  # noqa: E402  (crossref, entries, field_span, set_field, atomic_write)

BIB = fa.ROOT / "bibliography" / "publications.bib"


def full_date(rec: dict, year: int | None = None) -> str | None:
    for k in ("published-online", "published-print", "posted", "created"):
        parts = (rec.get(k) or {}).get("date-parts", [[]])[0]
        if len(parts) == 3 and all(parts):
            # Old DOIs were often registered years later.
            if k == "created" and not (year and year - 1 <= parts[0] <= year):
                continue
            return "%04d-%02d-%02d" % tuple(parts)
    return None


def arxiv_date(eprint: str) -> str | None:
    req = urllib.request.Request(f"https://export.arxiv.org/api/query?id_list={eprint}",
                                 headers={"User-Agent": "florianhartig.github.io date check"})
    with urllib.request.urlopen(req, timeout=30) as r:
        m = re.search(r"<entry>.*?<published>(\d{4}-\d{2}-\d{2})", r.read().decode(), re.S)
    return m.group(1) if m else None


def main(argv: list[str]) -> int:
    force = "--force" in argv
    only = {a for a in argv if not a.startswith("--")}
    text = BIB.read_text(encoding="utf-8")
    out, pos, n_set, n_skip = [], 0, 0, []
    for key, start, end in fa.entries(text):
        body = text[start:end]
        if (only and key not in only) or (fa.field_span(body, "published") and not force):
            continue
        doi = fa.field_span(body, "doi")
        eprint = fa.field_span(body, "eprint")
        date = None
        try:
            if doi:
                yr = fa.field_span(body, "year")
                yr = int(body[yr[0]:yr[1]].strip()) if yr else None
                date = full_date(fa.crossref(body[doi[0]:doi[1]].strip()), yr)
            elif eprint:
                date = arxiv_date(body[eprint[0]:eprint[1]].strip())
        except Exception as e:  # noqa: BLE001
            print(f"{key}: lookup failed ({e})")
        if date:
            new = fa.set_field(body, "published", date)
            out.append(text[pos:start] + new)
            pos = end
            n_set += 1
            print(f"{key}: {date}")
        else:
            n_skip.append(key)
        time.sleep(0.5)
    out.append(text[pos:])
    if n_set:
        fa.atomic_write(BIB, "".join(out))
    print(f"set {n_set}; no full date: {n_skip}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
