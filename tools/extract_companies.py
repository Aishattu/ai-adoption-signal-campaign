#!/usr/bin/env python3
"""
News Signal for Sentra – Tool 2: Extract Companies
Extracts company names from raw scraper hits and finds their domains.

Waterfall per row:
  vendor hits  → company_name_hint already populated by scraper
  wire/news    → spacy NER extracts ORG entities from headline + snippet

Domain lookup: Clearbit autocomplete API (free, no key required).
Dedup: state/seen_companies.json — skips companies already enriched in prior runs.

Run:   python tools/extract_companies.py
Input: output/raw_hits_YYYY-MM-DD.csv
Output: output/companies_YYYY-MM-DD.csv
"""

from __future__ import annotations
import csv
import datetime as dt
import json
import re
import time
from pathlib import Path

import requests

BASE = Path(__file__).parent.parent
OUTPUT_DIR = BASE / "output"
STATE_DIR = BASE / "state"
SEEN_COMPANIES_FILE = STATE_DIR / "seen_companies.json"

TODAY = dt.date.today().isoformat()

# Noise ORG entities we always drop (AI vendors, wire names, generic words)
NOISE_ORGS = {
    "ai", "gpt", "llm", "openai", "anthropic", "google", "amazon", "aws",
    "microsoft", "azure", "prnewswire", "businesswire", "globenewswire",
    "techcrunch", "venturebeat", "ciodive", "cio", "aibusiness",
    "inc", "llc", "corp", "ltd", "co", "the", "a",
}

nlp = None  # loaded lazily


def get_nlp():
    global nlp
    if nlp is None:
        try:
            import spacy
            nlp = spacy.load("en_core_web_sm")
        except OSError:
            print("  [NER] Model not found. Run: python -m spacy download en_core_web_sm")
            nlp = False
    return nlp


JUNK_PATTERNS = re.compile(
    r"\b(20\d\d|IPO|CTO|CFO|CEO|COO|VP|AI|ML|API|SaaS|B2B|B2C)\b"
    r"|logo|disrupt|conference|award|awards|summit|webinar|newsletter"
    r"|\.webp|\.png|\.jpg|\.svg|fill:|base64",
    re.I,
)


def clean_ner_name(name: str) -> str:
    # Drop possessive compound product names: "Meta's Muse" → drop entirely
    if re.search(r"'s?\s+\w", name):
        return ""
    # Strip trailing possessive: "Meta's" → "Meta"
    name = re.sub(r"'s?\s*$", "", name).strip()
    # Strip leading "The ": "The Kroger" → "Kroger"
    name = re.sub(r"^The\s+", "", name).strip()
    # Strip duplicate words: "Amazon.com Amazon" → "Amazon"
    words = name.split()
    seen_w: list[str] = []
    for w in words:
        if not any(w.lower() == s.lower() for s in seen_w):
            seen_w.append(w)
    return " ".join(seen_w)


def extract_orgs(text: str) -> list[str]:
    model = get_nlp()
    if not model:
        return []
    doc = model(text)
    results = []
    for ent in doc.ents:
        if ent.label_ != "ORG":
            continue
        name = clean_ner_name(ent.text.strip())
        if not name or name.lower() in NOISE_ORGS or len(name) < 3:
            continue
        # Drop names that are just acronyms, years, or junk
        if JUNK_PATTERNS.search(name):
            continue
        # Must contain at least one letter sequence (not pure numbers/symbols)
        if not re.search(r"[A-Za-z]{2,}", name):
            continue
        results.append(name)
    return results


def clearbit_domain(company_name: str) -> str:
    try:
        url = (
            "https://autocomplete.clearbit.com/v1/companies/suggest"
            f"?query={requests.utils.quote(company_name)}"
        )
        resp = requests.get(url, timeout=10)
        if resp.status_code == 200:
            results = resp.json()
            if results:
                return results[0].get("domain", "")
    except Exception:
        pass
    return ""


def load_seen() -> set:
    if SEEN_COMPANIES_FILE.exists():
        return set(json.loads(SEEN_COMPANIES_FILE.read_text()))
    return set()


def save_seen(seen: set):
    SEEN_COMPANIES_FILE.write_text(json.dumps(sorted(seen), indent=2))


def normalize(name: str) -> str:
    # Strip legal suffixes for dedup key
    cleaned = re.sub(r"\b(inc\.?|llc\.?|corp\.?|co\.?|ltd\.?|plc\.?)\b", "", name, flags=re.I)
    return re.sub(r"\s+", " ", cleaned).strip().rstrip(",.")


def main():
    print(f"[Extract Companies] Processing raw hits for {TODAY}")

    raw_file = OUTPUT_DIR / f"raw_hits_{TODAY}.csv"
    if not raw_file.exists():
        print(f"  No raw hits file: {raw_file}")
        return 0

    seen = load_seen()
    companies: list[dict] = []

    with open(raw_file, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    print(f"  {len(rows)} raw hits to process")

    for row in rows:
        source_type = row.get("source_type", "")
        candidates: list[str] = []

        if source_type == "vendor" and row.get("company_name_hint"):
            candidates = [row["company_name_hint"]]
        else:
            text = row.get("headline", "") + " " + row.get("snippet", "")
            candidates = extract_orgs(text)

        for raw_name in candidates:
            name = normalize(raw_name)
            if not name:
                continue
            key = name.lower()
            if key in seen:
                continue

            print(f"  + {name} → looking up domain...")
            domain = clearbit_domain(name)
            time.sleep(0.4)  # be polite to Clearbit

            companies.append({
                "company_name": name,
                "domain": domain,
                "source_name": row["source"],
                "source_type": source_type,
                "article_url": row["url"],
                "article_headline": row["headline"],
                "date_found": TODAY,
            })
            seen.add(key)

    out_file = OUTPUT_DIR / f"companies_{TODAY}.csv"
    fields = [
        "company_name", "domain", "source_name", "source_type",
        "article_url", "article_headline", "date_found",
    ]
    with open(out_file, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(companies)

    save_seen(seen)
    print(f"[Extract Companies] {len(companies)} new companies → {out_file.name}")
    return len(companies)


if __name__ == "__main__":
    main()
