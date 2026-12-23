#!/usr/bin/env python3
"""Build an RSS feed from https://www.headline4hk.com/latest-news

Output: rss/feed.xml  (relative to where the script is run)
Requires: pip install requests beautifulsoup4

Behaviour:
- Retries the download (3 tries, backoff) with browser-like headers.
- On persistent fetch failure or 0 parsed items: prints a clear ::error::
  and exits 1 (run turns red, existing feed.xml is left untouched).
- lastBuildDate = newest item's date, so feed.xml only changes (and the
  workflow only commits) when the news actually changes.
- Writes the file atomically.
"""
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from urllib.parse import urljoin
from xml.sax.saxutils import escape

import requests
from bs4 import BeautifulSoup

URL = "https://www.headline4hk.com/latest-news"
OUT_PATH = os.path.join("rss", "feed.xml")
HKT = timezone(timedelta(hours=8))
MAX_ITEMS = 100

# Optional: keep only headlines containing any of these keywords.
# Leave empty to keep everything, e.g. KEYWORDS = ["立法會", "港股"]
KEYWORDS = []

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-HK,zh;q=0.9,en;q=0.8",
}


def log(msg):
    print(msg, flush=True)


def fetch_html(tries=3):
    last = None
    for i in range(tries):
        try:
            r = requests.get(URL, headers=HEADERS, timeout=20)
            log(f"fetch attempt {i + 1}: HTTP {r.status_code}, {len(r.content)} bytes")
            r.raise_for_status()
            r.encoding = r.apparent_encoding or "utf-8"
            return r.text
        except requests.RequestException as e:
            last = e
            log(f"fetch attempt {i + 1} failed: {e}")
            if i < tries - 1:
                time.sleep(3 * (i + 1))
    log(f"::error::fetch failed after {tries} tries: {last}")
    return None


def parse_time(text, now):
    """Parse 'MM-DD HH:MM' (HKT). Handle year rollover in early January."""
    m = re.search(r"(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})", text or "")
    if not m:
        return now
    mo, d, hh, mm = map(int, m.groups())
    try:
        dt = datetime(now.year, mo, d, hh, mm, tzinfo=HKT)
    except ValueError:
        return now
    if dt > now + timedelta(days=1):
        dt = dt.replace(year=now.year - 1)
    return dt


def is_article_link(a):
    return "/article/" in a.get("href", "") and a.get_text(strip=True)


def parse_items(html):
    soup = BeautifulSoup(html, "html.parser")
    now = datetime.now(HKT)
    items, seen = [], set()

    def add(title, link, source, when):
        if link in seen:
            return
        if KEYWORDS and not any(k in title for k in KEYWORDS):
            return
        seen.add(link)
        items.append({"title": title, "link": link, "source": source, "date": when})

    # Primary: table rows  (time | ... | ... | source)
    for tr in soup.select("tr"):
        a = next((x for x in tr.find_all("a", href=True) if is_article_link(x)), None)
        if not a:
            continue
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        source = cells[3] if len(cells) > 3 else ""
        when = parse_time(cells[0] if cells else "", now)
        add(a.get_text(strip=True), urljoin(URL, a["href"]), source, when)

    # Fallback: any article link on the page (if the table layout changed)
    if not items:
        log("table parse found nothing; trying generic article-link fallback")
        for a in soup.find_all("a", href=True):
            if is_article_link(a):
                parent_text = a.parent.get_text(" ", strip=True) if a.parent else ""
                add(a.get_text(strip=True), urljoin(URL, a["href"]), "",
                    parse_time(parent_text, now))

    items.sort(key=lambda i: i["date"], reverse=True)
    return items[:MAX_ITEMS]


def build_rss(items):
    newest = items[0]["date"] if items else datetime.now(HKT)
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0"><channel>',
        "<title>Headline4HK 即時新聞（個人用）</title>",
        "<link>https://www.headline4hk.com</link>",
        "<description>Unofficial personal feed built from headline4hk.com</description>",
        "<language>zh-HK</language>",
        f"<lastBuildDate>{format_datetime(newest)}</lastBuildDate>",
    ]
    for i in items:
        label = f"[{i['source']}] " if i["source"] else ""
        parts.append(
            "<item>"
            f"<title>{escape(label + i['title'])}</title>"
            f"<link>{escape(i['link'])}</link>"
            f'<guid isPermaLink="true">{escape(i["link"])}</guid>'
            f"<pubDate>{format_datetime(i['date'])}</pubDate>"
            "</item>"
        )
    parts.append("</channel></rss>")
    return "".join(parts)


def write_atomic(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def main():
    html = fetch_html()
    if html is None:
        sys.exit(1)  # visible failure; existing feed.xml untouched

    items = parse_items(html)
    if not items:
        log("::error::No items parsed; page structure may have changed "
            "or the response is a block/challenge page.")
        log("--- first 500 chars of response ---")
        log(html[:500].replace("\n", " "))
        sys.exit(1)

    write_atomic(OUT_PATH, build_rss(items))
    log(f"Wrote {len(items)} items to {OUT_PATH} (newest: {items[0]['date']:%Y-%m-%d %H:%M} HKT)")


if __name__ == "__main__":
    main()
