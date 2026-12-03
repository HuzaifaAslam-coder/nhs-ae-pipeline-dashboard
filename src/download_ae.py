"""Download monthly NHS England A&E files (CSV, or XLS if no CSV) for the financial years you choose.

Usage (from the project folder):
    python src/download_ae.py 2019-20 2020-21 2025-26 2026-27
    python src/download_ae.py --timeseries        # also fetch the England monthly time series XLS

CSVs go to data/raw/ae_YYYY_MM.csv, XLS-only months to data/raw_xls/ae_YYYY_MM.xls.
Files already downloaded are skipped, so it is safe to re-run.
"""
import re
import sys
import urllib.request
from html import unescape
from pathlib import Path
from urllib.parse import urljoin

BASE = "https://www.england.nhs.uk/statistics/statistical-work-areas/ae-waiting-times-and-activity/"
YEAR_URL = BASE + "ae-attendances-and-emergency-admissions-{year}/"
RAW, RAW_XLS = Path("data/raw"), Path("data/raw_xls")
MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]
LINK = re.compile(r'<a\s[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research project)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def parse_links(html, page_url):
    """Return {(year, month): {"csv": url, "xls": url}} for the monthly provider files."""
    found = {}
    for href, inner in LINK.findall(html):
        text = unescape(re.sub(r"<[^>]+>", "", inner)).strip()
        low, h = text.lower(), href.lower().split("?")[0]
        if not low.startswith("monthly") or "quarter" in low or "time series" in low:
            continue
        m = re.search(r"(%s)\s+(\d{4})" % "|".join(MONTHS), low)
        if not m:
            continue
        ext = "csv" if h.endswith(".csv") else "xls" if h.endswith((".xls", ".xlsx")) else None
        if ext:
            key = (int(m.group(2)), MONTHS.index(m.group(1)) + 1)
            found.setdefault(key, {})[ext] = urljoin(page_url, href)
    return found


def save(url, dest):
    if dest.exists():
        print("  skip (already have)", dest.name)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(fetch(url))
    print("  saved", dest)


def main(args):
    want_ts = "--timeseries" in args
    years = [a for a in args if re.fullmatch(r"\d{4}-\d{2}", a)]
    if not years and not want_ts:
        print(__doc__)
        return
    for y in years:
        url = YEAR_URL.format(year=y)
        print("Year", y, url)
        html = fetch(url).decode("utf-8", "replace")
        files = parse_links(html, url)
        if not files:
            print("  no monthly links found - check the page address")
        for (yr, mo), d in sorted(files.items()):
            name = "ae_%d_%02d" % (yr, mo)
            if "csv" in d:
                save(d["csv"], RAW / (name + ".csv"))
            else:
                print("  %d-%02d has no CSV, taking the XLS" % (yr, mo))
                save(d["xls"], RAW_XLS / (name + ".xls"))
    if want_ts:
        html = fetch(BASE).decode("utf-8", "replace")
        for href, inner in LINK.findall(html):
            text = unescape(re.sub(r"<[^>]+>", "", inner)).lower()
            if "monthly a&e time series" in text and href.lower().split("?")[0].endswith((".xls", ".xlsx")):
                save(urljoin(BASE, href), RAW_XLS / "england_monthly_time_series.xls")
                break
        else:
            print("Time series link not found")


if __name__ == "__main__":
    main(sys.argv[1:])
