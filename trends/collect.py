#!/usr/bin/env python3
"""SPIDER trend probe. Only explicit one-shot requests; no paid APIs."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import unicodedata
import urllib.parse as urlparse
import urllib.request as request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

SOURCES = {
    "google": "https://trends.google.com/trending/rss?geo=JP",
    "yahoo": "https://search.yahoo.co.jp/realtime",
}
MAX_BYTES = 2_000_000
MAX_ITEMS = 100
SCHEMA_VERSION = 1


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split())


def keyword(value: str) -> str:
    value = normalize(value)
    if not value or len(value) > 200 or any(unicodedata.category(c) == "Cc" for c in value):
        raise ValueError("Invalid trend keyword")
    return value


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def download(source: str) -> bytes:
    # One request, bounded body/timeout, no retries or access-control bypass.
    req = request.Request(SOURCES[source], headers={
        "User-Agent": "SPIDER-Trend-POC/0.1",
        "Accept": "application/rss+xml, application/xml, text/html;q=0.8",
    })
    with request.urlopen(req, timeout=20) as response:
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("Response exceeds size limit")
        return data


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def get_text(item: ET.Element, name: str) -> str | None:
    for child in item:
        if local_name(child.tag) == name and child.text:
            return child.text.strip()
    return None


def parse_google(data: bytes) -> list[dict]:
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", data, re.I):
        raise ValueError("DTD/entity declarations are not accepted")
    root = ET.fromstring(data)
    if local_name(root.tag) != "rss":
        raise ValueError("Expected Google Trends RSS")
    topics, seen = [], set()
    for position, item in enumerate(root.findall("./channel/item")[:MAX_ITEMS], 1):
        title = get_text(item, "title")
        if not title:
            continue
        term = keyword(title)
        if term.casefold() in seen:
            continue
        seen.add(term.casefold())
        topics.append({
            "keyword": term, "list": "feed", "position": position,
            "approx_traffic": get_text(item, "approx_traffic"),
            "published_at_raw": get_text(item, "pubDate"),
        })
    if not topics:
        raise ValueError("No Google Trends items; feed format may have changed")
    return topics


class YahooParser(HTMLParser):
    """Read server-rendered trend links, not account data or popular-post text."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.topics: list[dict] = []
        self.positions: set[tuple[str, int]] = set()

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        attrs = dict(attrs)
        fields = dict(part.split(":", 1) for part in
                      attrs.get("data-cl-params", "").split(";") if ":" in part)
        group = {"atk": "ranking", "bzword": "rising"}.get(fields.get("_cl_link"))
        if not group:
            return
        try:
            position = int(fields.get("_cl_position", "0"))
            if not 1 <= position <= MAX_ITEMS:
                return
            parsed = urlparse.urlsplit(urlparse.urljoin(SOURCES["yahoo"], attrs.get("href", "")))
            if parsed.scheme != "https" or parsed.hostname != "search.yahoo.co.jp" or parsed.path != "/realtime/search":
                return
            terms = urlparse.parse_qs(parsed.query).get("p", [])
            if len(terms) != 1:
                return
            term = keyword(terms[0])
        except ValueError:
            return
        key = (group, position)
        if key not in self.positions:
            self.positions.add(key)
            self.topics.append({"keyword": term, "list": group, "position": position})


def parse_yahoo(data: bytes) -> list[dict]:
    p = YahooParser()
    p.feed(data.decode("utf-8", errors="strict"))
    p.close()
    if not any(x["list"] == "ranking" for x in p.topics):
        raise ValueError("Yahoo trend ranking missing; the page format or access may have changed")
    return sorted(p.topics, key=lambda x: (x["list"], x["position"]))


def annotate(topics: list[dict], previous: dict | None) -> list[dict]:
    prior = {(t["list"], t["keyword"].casefold()): t["position"]
             for t in (previous or {}).get("topics", [])}
    result = []
    for topic in topics:
        key = (topic["list"], topic["keyword"].casefold())
        previous_position = prior.get(key)
        result.append({
            **topic,
            "previous_position": previous_position,
            "position_delta": None if previous_position is None else previous_position - topic["position"],
            "status": "baseline" if previous is None else "new" if previous_position is None else "continuing",
        })
    return result


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def collect(source: str, output: Path, *, data: bytes | None = None, at: str | None = None) -> dict:
    if data is None:
        data = download(source)
    if len(data) > MAX_BYTES:
        raise ValueError("Input exceeds size limit")
    parsed = (parse_google if source == "google" else parse_yahoo)(data)
    latest = output / "latest" / f"{source}.json"
    previous = json.loads(latest.read_text(encoding="utf-8")) if latest.exists() else None
    if previous is not None and (previous.get("source") != source or previous.get("schema_version") != SCHEMA_VERSION):
        raise ValueError("Incompatible previous snapshot")
    observed = at or utc_now()
    snapshot = {
        "schema_version": SCHEMA_VERSION,
        "source": source,
        "source_url": SOURCES[source],
        "observed_at": observed,
        "previous_observed_at": previous["observed_at"] if previous else None,
        "topic_count": len(parsed),
        "topics": annotate(parsed, previous),
    }
    day = observed[:10]
    history = output / "history" / source / f"{day}.jsonl"
    history.parent.mkdir(parents=True, exist_ok=True)
    with history.open("a", encoding="utf-8") as f:
        f.write(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")) + "\n")
    atomic_json(latest, snapshot)
    return snapshot


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=SOURCES, default="google")
    parser.add_argument("--input", type=Path, help="Parse a saved response instead of making a request")
    parser.add_argument("--output", type=Path, default=Path("private/trends"))
    parser.add_argument("--show", action="store_true", help="Print the parsed snapshot; otherwise counts only")
    args = parser.parse_args(argv)
    try:
        data = args.input.read_bytes() if args.input is not None else None
        snapshot = collect(args.source, args.output, data=data)
        print(json.dumps(snapshot if args.show else {
            "source": args.source, "topic_count": snapshot["topic_count"],
            "groups": {group: sum(t["list"] == group for t in snapshot["topics"])
                       for group in sorted({t["list"] for t in snapshot["topics"]})},
            "observed_at": snapshot["observed_at"],
        }, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, ET.ParseError) as exc:
        print(f"{args.source}: collection failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
