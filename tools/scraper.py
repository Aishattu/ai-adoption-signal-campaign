#!/usr/bin/env python3
"""
News Signal for Sentra – Tool 1: Scraper
Scrapes all 13 sites daily for AI adoption signal.

Sources:
  Press release wires (3):  PRNewswire, BusinessWire, GlobeNewsWire
  Vendor customer pages (5): OpenAI, Anthropic, Google Cloud, AWS, Microsoft
  Enterprise AI news (5):    VentureBeat, TechCrunch, AIBusiness, CIODive, CIO.com

Run:   python tools/scraper.py
Output: output/raw_hits_YYYY-MM-DD.csv
"""

from __future__ import annotations
import csv
import datetime as dt
import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import cloudscraper
import feedparser
import requests
from bs4 import BeautifulSoup

BASE = Path(__file__).parent.parent
OUTPUT_DIR = BASE / "output"
STATE_DIR = BASE / "state"
SEEN_FILE = STATE_DIR / "seen_articles.json"

OUTPUT_DIR.mkdir(exist_ok=True)
STATE_DIR.mkdir(exist_ok=True)

TODAY = dt.date.today().isoformat()
YESTERDAY = (dt.date.today() - dt.timedelta(days=1)).isoformat()

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

AI_KEYWORDS = [
    "artificial intelligence", "generative ai", "gen ai", "large language model",
    "llm", "deploys ai", "ai-powered", "partners with openai", "partners with anthropic",
    "openai", "anthropic", "ai integration", "ai platform", "ai strategy",
    "machine learning", "chatgpt", "gpt-4", "claude ai", "ai solution",
    "ai adoption", "ai deployment", "ai tools", "ai assistant", "ai agent",
]


def has_ai_keyword(text: str) -> bool:
    t = text.lower()
    return any(kw in t for kw in AI_KEYWORDS)


def load_seen() -> set:
    if SEEN_FILE.exists():
        return set(json.loads(SEEN_FILE.read_text()))
    return set()


def save_seen(seen: set):
    SEEN_FILE.write_text(json.dumps(sorted(seen), indent=2))


# ─── PRESS RELEASE WIRES ──────────────────────────────────────────────────────
# Try direct RSS; fall back to Google News RSS pinned to domain + AI keywords.

WIRE_SOURCES = [
    {
        "name": "prnewswire",
        "domain": "prnewswire.com",
        "rss": "https://www.prnewswire.com/rss/news-releases-list.rss",
    },
    {
        "name": "businesswire",
        "domain": "businesswire.com",
        "rss": "https://www.businesswire.com/rss/home/?rss=G1",
    },
    {
        "name": "globenewswire",
        "domain": "globenewswire.com",
        "rss": "https://www.globenewswire.com/RssFeed/subjectCode/17",
    },
]

GN_WIRE_KEYWORDS = "generative+AI+OR+%22artificial+intelligence%22+OR+%22deploys+AI%22+OR+%22OpenAI%22+OR+%22Anthropic%22+OR+%22AI+platform%22"


def scrape_wire(source: dict, seen: set) -> list[dict]:
    hits = []
    entries = []

    # Try direct RSS
    try:
        feed = feedparser.parse(source["rss"])
        entries = feed.entries[:100]
    except Exception:
        pass

    # Fallback: Google News RSS pinned to domain + keywords
    if not entries:
        gn_url = (
            f"https://news.google.com/rss/search"
            f"?q=site:{source['domain']}+{GN_WIRE_KEYWORDS}"
            f"&hl=en-US&gl=US&ceid=US:en"
        )
        try:
            feed = feedparser.parse(gn_url)
            entries = feed.entries[:50]
        except Exception:
            pass

    for entry in entries:
        url = entry.get("link", "")
        if not url or url in seen:
            continue
        headline = entry.get("title", "")
        snippet = entry.get("summary", "")[:300]
        if not has_ai_keyword(headline + " " + snippet):
            continue

        date = TODAY
        try:
            pd = entry.get("published_parsed")
            if pd:
                date = dt.date(*pd[:3]).isoformat()
        except Exception:
            pass

        if date < YESTERDAY:
            continue

        hits.append({
            "source": source["name"],
            "source_type": "wire",
            "headline": headline,
            "url": url,
            "date": date,
            "snippet": snippet,
            "company_name_hint": "",
        })
        seen.add(url)

    return hits


# ─── VENDOR CUSTOMER PAGES ────────────────────────────────────────────────────
# Direct HTML scrape; extracts customer company names from card headings.

VENDOR_SOURCES = [
    {
        "name": "openai_stories",
        "url": "https://openai.com/stories",
        "selectors": ["h3", "h2", "[class*='title']", "[class*='headline']", "[class*='story']"],
        "exclude_words": {"openai", "chatgpt", "gpt", "research", "safety", "policy", "blog", "news", "api", "stories", "products", "enterprise"},
    },
    {
        "name": "anthropic_customers",
        "url": "https://www.anthropic.com/customers",
        "selectors": ["h3", "h2", "[class*='title']", "[class*='name']", "[class*='customer']"],
        "exclude_words": {"anthropic", "claude", "research", "team", "about", "model", "stories", "products", "nonprofit", "enterprise"},
    },
    {
        "name": "google_cloud_customers",
        "url": "https://cloud.google.com/customers",
        "selectors": ["h3", "h2", ".customer-name", "[class*='name']", "[class*='title']", "img[alt]"],
        "exclude_words": {"google", "cloud", "case study", "success story", "read more", "filter", "transformation", "capabilities", "enterprise", "gemini", "vertex"},
    },
    {
        "name": "aws_case_studies",
        "url": "https://aws.amazon.com/solutions/case-studies/",
        "selectors": ["h3", "h2", "[class*='title']", "a[href*='case-studies']"],
        "exclude_words": {"amazon", "aws", "read more", "see all", "filter", "solutions", "services"},
    },
    {
        "name": "microsoft_customers",
        "url": "https://www.microsoft.com/en/customers",
        "selectors": ["h3", "h2", "[class*='title']", "[class*='customer']", "[class*='story']"],
        "exclude_words": {"microsoft", "azure", "office", "teams", "read more", "see more", "365"},
    },
]

JUNK_PHRASES = {"read more", "case study", "learn more", "see how", "watch", "download", "contact", "filter"}

# Splits story-title formats: "Acme on how they...", "Acme is using AI...", "Acme: results"
STORY_SPLIT_RE = re.compile(
    r"\s+(?:on |is |are |uses |use |unlocks |builds |builds |explores |helps |launches |drives |transforms |partners |named |wins |achieves |\:)",
    re.I,
)


def extract_company_from_title(text: str) -> str:
    # Strip image-alt suffixes
    text = re.sub(r"\s+(logo|icon|image|photo)$", "", text, flags=re.I).strip()
    # Reject base64 / URL-like strings
    if "/" in text or "=" in text or text.startswith("<") or text.startswith("fill:"):
        return ""
    # "How CompanyName verb..." → extract "CompanyName" (grab capitalised words after "How")
    if re.match(r"^How\s+[A-Z]", text):
        rest = text[4:]
        words = rest.split()
        cap_words = []
        for w in words:
            if w[0].isupper() or w.lower() in {"&", "and"}:
                cap_words.append(w)
            else:
                break
        if cap_words:
            return " ".join(cap_words)
    # If it reads like a sentence/headline, pull the company before the split word
    m = STORY_SPLIT_RE.search(text)
    if m:
        text = text[: m.start()].strip()
    return text


def clean_company_name(text: str, exclude_words: set) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = extract_company_from_title(text)
    if not text or len(text) < 3 or len(text) > 50:
        return ""
    lower = text.lower()
    for ex in exclude_words:
        if ex in lower:
            return ""
    for j in JUNK_PHRASES:
        if j in lower:
            return ""
    # Must start with a capital letter
    if not text[0].isupper():
        return ""
    return text


def scrape_vendor_page(source: dict, scraper, seen: set) -> list[dict]:
    hits = []
    try:
        resp = scraper.get(source["url"], headers=HEADERS, timeout=25)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        found_names: set[str] = set()
        for selector in source["selectors"]:
            for el in soup.select(selector):
                # For img[alt], extract the alt text
                if el.name == "img":
                    raw = el.get("alt", "")
                else:
                    raw = el.get_text(strip=True)

                name = clean_company_name(raw, source["exclude_words"])
                if not name or name in found_names:
                    continue
                found_names.add(name)

                # Try to find a more specific page URL
                url = source["url"]
                link = el.find_parent("a") or el.find("a")
                if link and link.get("href"):
                    href = link["href"]
                    if href.startswith("http"):
                        url = href
                    elif href.startswith("/"):
                        parsed = urlparse(source["url"])
                        url = f"{parsed.scheme}://{parsed.netloc}{href}"

                if url in seen:
                    continue

                hits.append({
                    "source": source["name"],
                    "source_type": "vendor",
                    "headline": f"{name} customer story",
                    "url": url,
                    "date": TODAY,
                    "snippet": "",
                    "company_name_hint": name,
                })
                seen.add(url)

        print(f"  {source['name']}: {len(hits)} customer names")
    except Exception as e:
        print(f"  {source['name']}: ERROR – {e}")

    return hits


# ─── ENTERPRISE AI NEWS ───────────────────────────────────────────────────────
# RSS feed with AI keyword filter; falls back to HTML scraping.

NEWS_SOURCES = [
    {
        "name": "venturebeat_ai",
        "rss": "https://venturebeat.com/ai/feed/",
        "fallback_url": "https://venturebeat.com/ai/",
    },
    {
        "name": "techcrunch_ai",
        "rss": "https://techcrunch.com/category/artificial-intelligence/feed/",
        "fallback_url": "https://techcrunch.com/category/artificial-intelligence/",
    },
    {
        "name": "aibusiness",
        "rss": "https://aibusiness.com/rss.xml",
        "fallback_url": "https://aibusiness.com/",
    },
    {
        "name": "ciodive_ai",
        "rss": "https://www.ciodive.com/feeds/news/",
        "fallback_url": "https://www.ciodive.com/topic/artificial-intelligence/",
    },
    {
        "name": "cio_com_ai",
        "rss": "https://www.cio.com/index.rss",
        "fallback_url": "https://www.cio.com/category/artificial-intelligence/",
    },
]


def scrape_news_site(source: dict, scraper, seen: set) -> list[dict]:
    hits = []
    entries = []

    try:
        feed = feedparser.parse(source["rss"])
        entries = feed.entries[:60]
    except Exception:
        pass

    if not entries:
        try:
            resp = scraper.get(source["fallback_url"], headers=HEADERS, timeout=20)
            soup = BeautifulSoup(resp.text, "lxml")
            for article in soup.select(
                "article, .post, .story, [class*='article'], [class*='post']"
            )[:30]:
                a = article.find("a", href=True)
                h = article.find(["h2", "h3", "h4"])
                if a and h:
                    entries.append({
                        "link": a["href"] if a["href"].startswith("http") else source["fallback_url"] + a["href"],
                        "title": h.get_text(strip=True),
                        "summary": "",
                    })
        except Exception as e:
            print(f"  {source['name']}: fallback ERROR – {e}")

    for entry in entries:
        url = entry.get("link", "")
        if not url or url in seen:
            continue
        headline = entry.get("title", "")
        snippet = entry.get("summary", "")[:300]
        if not has_ai_keyword(headline + " " + snippet):
            continue

        date = TODAY
        try:
            pd = entry.get("published_parsed")
            if pd:
                date = dt.date(*pd[:3]).isoformat()
        except Exception:
            pass

        if date < YESTERDAY:
            continue

        hits.append({
            "source": source["name"],
            "source_type": "news",
            "headline": headline,
            "url": url,
            "date": date,
            "snippet": snippet,
            "company_name_hint": "",
        })
        seen.add(url)

    return hits


# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    print(f"[Scraper] Daily scrape — {TODAY}")
    seen = load_seen()
    scraper = cloudscraper.create_scraper()
    all_hits: list[dict] = []

    print("\n--- Press release wires ---")
    for source in WIRE_SOURCES:
        hits = scrape_wire(source, seen)
        print(f"  {source['name']}: {len(hits)} hits")
        all_hits.extend(hits)
        time.sleep(1)

    print("\n--- Vendor customer pages ---")
    for source in VENDOR_SOURCES:
        hits = scrape_vendor_page(source, scraper, seen)
        all_hits.extend(hits)
        time.sleep(2)

    print("\n--- Enterprise AI news ---")
    for source in NEWS_SOURCES:
        hits = scrape_news_site(source, scraper, seen)
        print(f"  {source['name']}: {len(hits)} hits")
        all_hits.extend(hits)
        time.sleep(1)

    out_file = OUTPUT_DIR / f"raw_hits_{TODAY}.csv"
    fields = ["source", "source_type", "headline", "url", "date", "snippet", "company_name_hint"]
    with open(out_file, "w", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, fieldnames=fields).writeheader()
        csv.DictWriter(f, fieldnames=fields).writerows(all_hits)

    save_seen(seen)
    print(f"\n[Scraper] {len(all_hits)} total hits → {out_file.name}")
    return len(all_hits)


if __name__ == "__main__":
    main()
