#!/usr/bin/env python3
"""Checks on the built site (run after `hugo -d public`; used by CI).

    python scripts/ci_check.py [public]

- internal links and their #anchors point to built pages and existing ids
  (links to other sites on the same host, e.g. /DHARMa/, whose top folder
  is not part of this build, are skipped);
- every JSON-LD block parses as JSON;
- sitemap.xml parses and lists only built pages.
Exits 1 and prints the problems if any check fails. Standard library only.
"""
import json
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "public")
BASE = "https://florianhartig.github.io"


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.ids, self.ld, self._in_ld = [], set(), [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("name"):
            self.ids.add(a["name"])
        for k in ("href", "src"):
            if a.get(k) and not (tag == "link" and a.get("rel") in ("canonical", "alternate")):
                self.links.append(a[k])
        self._in_ld = tag == "script" and a.get("type") == "application/ld+json"
        if self._in_ld:
            self.ld.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_ld = False

    def handle_data(self, data):
        if self._in_ld:
            self.ld[-1] += data


def target(path: str) -> Path | None:
    """The built file a site path refers to, or None."""
    p = ROOT / unquote(path).lstrip("/")
    for cand in (p, p / "index.html"):
        if cand.is_file():
            return cand
    return None


def main() -> int:
    pages = {f: Page() for f in ROOT.rglob("*.html")}
    for f, pg in pages.items():
        pg.feed(f.read_text(encoding="utf-8", errors="replace"))
    problems = []
    for f, pg in pages.items():
        rel = "/" + f.relative_to(ROOT).as_posix()
        for i, block in enumerate(pg.ld):
            try:
                json.loads(block)
            except json.JSONDecodeError as e:
                problems.append(f"{rel}: JSON-LD block {i + 1} does not parse ({e})")
        for link in pg.links:
            u = urlsplit(link)
            if u.scheme or u.netloc:
                if not link.startswith(BASE):
                    continue
                u = urlsplit(link[len(BASE):])
            top = u.path.strip("/").split("/")[0] if u.path.startswith("/") else ""
            if top and not (ROOT / unquote(top)).exists():
                continue  # another repository's site on the same host
            dest = f if not u.path else target(u.path if u.path.startswith("/") else str(Path(rel).parent / u.path))
            if dest is None:
                problems.append(f"{rel}: broken link {link}")
            elif u.fragment and dest.suffix == ".html" and unquote(u.fragment) not in pages[dest].ids:
                problems.append(f"{rel}: missing anchor {link}")
    sm = ROOT / "sitemap.xml"
    try:
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        for loc in ET.parse(sm).getroot().iterfind("s:url/s:loc", ns):
            if target(urlsplit(loc.text).path) is None:
                problems.append(f"sitemap.xml: {loc.text} is not a built page")
    except (ET.ParseError, OSError) as e:
        problems.append(f"sitemap.xml: {e}")
    print("\n".join(problems) or f"ok: {len(pages)} pages checked")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
