#!/usr/bin/env python3
"""
News Signal for Sentra – Tool 3: Contact Finder & Enricher
Finds CEO/Founder and COO for each company, then finds their email.

Contact finder waterfall (per company, per role):
  1. Clay search   — query Clay's free people database by domain + job title
  2. About page    — scrape /about /team /leadership for C-suite names
  3. DDG search    — "{name}" "{company}" "{title}" site:linkedin.com/in

Email lookup:
  - If HUNTER_API_KEY is set: Hunter.io email finder (verified)
  - Else: guessed from common firstname.lastname@domain pattern

Run:   python tools/enrich.py
Input: output/companies_YYYY-MM-DD.csv
Output: appends rows to output/master_contacts.csv
"""

from __future__ import annotations
import csv
import datetime as dt
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

BASE = Path(__file__).parent.parent
OUTPUT_DIR = BASE / "output"
MASTER_CSV = OUTPUT_DIR / "master_contacts.csv"

TODAY = dt.date.today().isoformat()
HUNTER_KEY = os.getenv("HUNTER_API_KEY", "").strip()

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

TARGET_ROLES = [
    ("CEO", ["CEO", "Chief Executive Officer", "Founder", "Co-Founder"]),
    ("COO", ["COO", "Chief Operating Officer", "Chief Operations Officer"]),
]

MASTER_FIELDS = [
    "date_found", "company_name", "domain",
    "contact_name", "contact_title", "contact_role",
    "linkedin_url", "email", "email_source",
    "article_headline", "source_name", "contact_source",
]

TITLE_RE = re.compile(
    r"\b(CEO|Chief Executive Officer|Founder|Co-Founder|COO|Chief Operating Officer|President)\b",
    re.I,
)


# ─── STEP 1: CLAY SEARCH ──────────────────────────────────────────────────────

def clay_search(domain: str, titles: list[str]) -> dict | None:
    for title in titles:
        query = (
            f'select from people where experiences.any('
            f'is_current = true and company_website contains "{domain}" '
            f'and job_title contains ("{title}"))'
        )
        try:
            create = subprocess.run(
                ["clay", "search", "query-mode", "create", "--query", query],
                capture_output=True, text=True, timeout=30,
            )
            if create.returncode != 0 or not create.stdout.strip():
                continue
            data = json.loads(create.stdout)
            search_id = data.get("searchId") or data.get("id")
            if not search_id:
                continue

            run = subprocess.run(
                ["clay", "search", "query-mode", "run", search_id],
                capture_output=True, text=True, timeout=30,
            )
            if run.returncode != 0 or not run.stdout.strip():
                continue
            results = json.loads(run.stdout)
            people = results.get("results", [])
            if people:
                p = people[0]
                return {
                    "name": f"{p.get('first_name', '')} {p.get('last_name', '')}".strip(),
                    "title": p.get("job_title", title),
                    "linkedin": p.get("linkedin_url", ""),
                    "email": p.get("email", ""),
                }
        except Exception:
            continue
    return None


# ─── STEP 2: ABOUT PAGE SCRAPE ────────────────────────────────────────────────

ABOUT_PATHS = [
    "/about", "/about-us", "/team", "/leadership",
    "/our-team", "/management", "/company", "/company/team",
]


def scrape_about_page(domain: str, wanted_titles: list[str]) -> dict | None:
    for path in ABOUT_PATHS:
        url = f"https://{domain}{path}"
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
            if resp.status_code != 200:
                continue
            soup = BeautifulSoup(resp.text, "lxml")

            # Walk small blocks of text looking for title keyword near a person name
            for el in soup.find_all(["div", "section", "article", "li", "p"], limit=300):
                text = el.get_text(" ", strip=True)
                if not TITLE_RE.search(text) or len(text) > 400 or len(text) < 5:
                    continue

                # Check if this block contains one of our wanted titles
                matched_title = ""
                for t in wanted_titles:
                    if t.lower() in text.lower():
                        matched_title = t
                        break
                if not matched_title:
                    continue

                # Look for "First Last" pattern before or after the title
                name_match = re.search(r"\b([A-Z][a-z]+(?:\s[A-Z][a-z]+)+)\b", text)
                if name_match:
                    name = name_match.group(1)
                    # Sanity: must not be the company name words
                    if len(name.split()) >= 2:
                        return {"name": name, "title": matched_title, "linkedin": "", "email": ""}

        except Exception:
            continue
    return None


# ─── STEP 3: DDG LINKEDIN SEARCH ──────────────────────────────────────────────

def ddg_linkedin(company: str, title: str, name: str = "") -> str:
    try:
        from duckduckgo_search import DDGS

        if name:
            query = f'"{name}" "{company}" "{title}" site:linkedin.com/in'
        else:
            query = f'"{company}" {title} site:linkedin.com/in'

        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=5))

        for r in results:
            href = r.get("href", "")
            if "linkedin.com/in/" in href:
                return href.split("?")[0]  # strip tracking params
    except Exception:
        pass
    return ""


# ─── EMAIL LOOKUP ────────────────────────────────────────────────────────────

def find_email(first: str, last: str, domain: str) -> tuple[str, str]:
    # Hunter.io email finder (if key provided)
    if HUNTER_KEY:
        try:
            resp = requests.get(
                "https://api.hunter.io/v2/email-finder",
                params={
                    "domain": domain,
                    "first_name": first,
                    "last_name": last,
                    "api_key": HUNTER_KEY,
                },
                timeout=10,
            )
            if resp.status_code == 200:
                data = resp.json().get("data", {})
                email = data.get("email", "")
                if email:
                    score = data.get("score", 0)
                    return email, f"hunter (score {score})"
        except Exception:
            pass

    # Guess most common pattern
    f, l = first.lower().replace(" ", ""), last.lower().replace(" ", "")
    return f"{f}.{l}@{domain}", "guessed"


def parse_name(full_name: str) -> tuple[str, str]:
    parts = full_name.strip().split()
    if len(parts) >= 2:
        return parts[0], parts[-1]
    return full_name, ""


# ─── MASTER CSV ───────────────────────────────────────────────────────────────

def ensure_master_csv():
    if not MASTER_CSV.exists():
        with open(MASTER_CSV, "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=MASTER_FIELDS).writeheader()


def append_contacts(rows: list[dict]):
    with open(MASTER_CSV, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MASTER_FIELDS, extrasaction="ignore")
        w.writerows(rows)


# ─── ENRICHMENT PER COMPANY ───────────────────────────────────────────────────

def enrich_company(row: dict) -> list[dict]:
    company = row["company_name"]
    domain = row.get("domain", "").strip()
    contacts: list[dict] = []

    if not domain:
        print(f"    Skipping — no domain")
        return contacts

    for role_label, titles in TARGET_ROLES:
        contact: dict | None = None
        contact_source = ""

        # 1 — Clay
        print(f"    [{role_label}] Clay...", end=" ", flush=True)
        contact = clay_search(domain, titles)
        if contact:
            contact_source = "clay"
            print("found")
        else:
            print("not found")
        time.sleep(1)

        # 2 — About page
        if not contact:
            print(f"    [{role_label}] About page...", end=" ", flush=True)
            contact = scrape_about_page(domain, titles)
            if contact:
                contact_source = "about_page"
                print("found")
            else:
                print("not found")

        # 3 — DDG LinkedIn search
        linkedin_url = ""
        if not contact:
            print(f"    [{role_label}] DDG search...", end=" ", flush=True)
            linkedin_url = ddg_linkedin(company, titles[0])
            if linkedin_url:
                contact = {"name": "", "title": titles[0], "linkedin": linkedin_url, "email": ""}
                contact_source = "google_search"
                print("found")
            else:
                print("not found")
            time.sleep(2)

        if not contact:
            continue

        name = contact.get("name", "")
        title = contact.get("title", titles[0])
        linkedin = contact.get("linkedin", "") or linkedin_url

        # Find LinkedIn if we have a name but no URL yet
        if not linkedin and name:
            linkedin = ddg_linkedin(company, title, name)
            time.sleep(1)

        # Find email
        email = contact.get("email", "")
        email_source = "clay" if email and contact_source == "clay" else ""
        if not email and name:
            first, last = parse_name(name)
            if first and last:
                email, email_source = find_email(first, last, domain)

        contacts.append({
            "date_found": TODAY,
            "company_name": company,
            "domain": domain,
            "contact_name": name,
            "contact_title": title,
            "contact_role": role_label,
            "linkedin_url": linkedin,
            "email": email,
            "email_source": email_source,
            "article_headline": row.get("article_headline", ""),
            "source_name": row.get("source_name", ""),
            "contact_source": contact_source,
        })

    return contacts


# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    print(f"[Enrich] Starting contact enrichment for {TODAY}")
    ensure_master_csv()

    companies_file = OUTPUT_DIR / f"companies_{TODAY}.csv"
    if not companies_file.exists():
        print(f"  No companies file: {companies_file}")
        return 0

    with open(companies_file, encoding="utf-8") as f:
        companies = list(csv.DictReader(f))

    print(f"  {len(companies)} companies to enrich\n")
    total = 0

    for i, row in enumerate(companies, 1):
        print(f"  [{i}/{len(companies)}] {row['company_name']} ({row.get('domain', 'no domain')})")
        contacts = enrich_company(row)
        if contacts:
            append_contacts(contacts)
            total += len(contacts)
        time.sleep(2)

    print(f"\n[Enrich] {total} contacts added → {MASTER_CSV.name}")
    return total


if __name__ == "__main__":
    main()
