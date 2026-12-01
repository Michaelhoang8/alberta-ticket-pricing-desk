"""Refresh official Calgary schedule and published price rules, without ticket scraping.

Uses two public team pages. Saves only factual extracts and response hashes; does not
repackage the site's HTML, logos, photographs, or marketing copy. Parser checks fail
before replacing any artifact if required source structures or values change.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.request import urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
EVENT_URL = "https://calgaryroughnecks.com/events/"
PRICE_URL = "https://calgaryroughnecks.com/endzone-plus/"
TEAMS = {
    "Halifax": "Halifax Thunderbirds",
    "Colorado": "Colorado Mammoth",
    "Vancouver": "Vancouver Warriors",
    "Saskatchewan": "Saskatchewan Rush",
    "San Diego": "San Diego Seals",
    "Georgia": "Georgia Swarm",
    "Toronto": "Toronto Rock",
    "Oshawa": "Oshawa FireWolves",
    "Rochester": "Rochester Knighthawks",
    "Las Vegas": "Las Vegas Desert Dogs",
    "Buffalo": "Buffalo Bandits",
}


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, text):
        if not self.skip and text.strip():
            self.parts.append(text.strip())


def text_of(html):
    parser = TextExtractor()
    parser.feed(html)
    return " ".join(parser.parts)


def one(pattern, text, label):
    found = re.findall(pattern, text, re.S)
    if len(found) != 1:
        raise ValueError(f"Expected one {label}, found {len(found)}; review source before refresh")
    return found[0]


def parse_events(html: str, observed_at: str):
    chunks = re.split(
        r'<div class="event-grid swiper-slide mpspx-event-griditem-wrapper"[^>]*>', html
    )[1:]
    if not chunks:
        raise ValueError("No official event cards found")
    events, facts = [], []
    for chunk in chunks:
        title = one(r'<a title="(Roughnecks (?:vs|@) [^\"]+)"', chunk, "matchup title")
        display_date = one(r"<span>([A-Z][a-z]+ \d{2}, \d{4})</span>", chunk, "event date")
        display_time = one(r"<span>(\d{1,2}:\d{2} [AP]M)\s*</span>", chunk, "event time")
        local = datetime.strptime(f"{display_date} {display_time}", "%B %d, %Y %I:%M %p")
        home = title.startswith("Roughnecks vs ")
        opponent = title.removeprefix("Roughnecks vs ").removeprefix("Roughnecks @ ")
        full_opponent = TEAMS[opponent]  # Unknown labels require explicit review.
        links = re.findall(r'href="(https://www\.ticketmaster\.ca/[^\"]+)"', chunk)
        ticket_url = unescape(links[0]) if links and home else None
        event_id = f"cgy-{local:%Y%m%d}-{opponent.lower().replace(' ', '-')}"
        start = (
            local.replace(tzinfo=ZoneInfo("America/Edmonton")).astimezone(timezone.utc)
            if home
            else None
        )
        season_start = local.year if local.month >= 9 else local.year - 1
        events.append(
            {
                "event_id": event_id,
                "start_utc": start.isoformat().replace("+00:00", "Z") if start else None,
                "local_date": local.date().isoformat(),
                "local_time": local.strftime("%H:%M"),
                "timezone": "America/Edmonton" if home else None,
                "time_basis": (
                    "Home venue timezone interpretation"
                    if home
                    else "Source display; away timezone unconfirmed"
                ),
                "home_team": "Calgary Roughnecks" if home else full_opponent,
                "away_team": full_opponent if home else "Calgary Roughnecks",
                "venue": "Scotiabank Saddledome" if home else None,
                "season": f"{season_start}-{str(season_start + 1)[-2:]}",
                "status": "scheduled",
                "home_score": None,
                "away_score": None,
                "source_url": EVENT_URL,
                "ticket_url": ticket_url,
                "observed_at": observed_at,
            }
        )
        facts.append(
            {
                "event_id": event_id,
                "matchup": title,
                "display_date": display_date,
                "display_time": display_time,
                "home": home,
                "ticket_url": ticket_url,
            }
        )
    if len({e["event_id"] for e in events}) != len(events):
        raise ValueError("Duplicate official event IDs")
    if not any(e["home_team"] == "Calgary Roughnecks" for e in events):
        raise ValueError("No home events available for pricing")
    return sorted(events, key=lambda e: e["local_date"]), facts


def parse_prices(html: str, observed_at: str, effective_season: str):
    table = one(r"<table\b[^>]*>(.*?)</table>", html, "section price table")
    table_text = text_of(table)
    rows = re.findall(r"((?:\d{3},?\s*)+)Rows\s+(\d+)\+\s+\$(\d+(?:\.\d{1,2})?)", table_text)
    if not rows:
        raise ValueError("No section/row price facts found")
    minimum_rows = {int(row) for _, row, _ in rows}
    if len(minimum_rows) != 1:
        raise ValueError("Multiple row rules need a reviewed schema migration")
    sections = sorted(
        {int(section) for numbers, _, _ in rows for section in re.findall(r"\d{3}", numbers)}
    )
    full_text = text_of(html)
    if "starting Monday" not in full_text or "plus fees and applicable taxes" not in full_text:
        raise ValueError("Price boundary or fee basis changed; review required")
    phases = {
        "advance": r"All Games\s*:\s*\$(\d+(?:\.\d{1,2})?)",
        "game_week": r"Monday:\s*\$(\d+(?:\.\d{1,2})?)",
        "game_day": r"Game Day:\s*\$(\d+(?:\.\d{1,2})?)",
    }
    prices = []
    for phase, pattern in phases.items():
        amount = Decimal(one(pattern, full_text, phase + " price"))
        if not 0 < amount < 1000:
            raise ValueError("Price outside reviewed range")
        prices.append(
            {
                "reference_id": "roughnecks-endzone-" + phase,
                "team": "Calgary Roughnecks",
                "sections": sections,
                "row_rule": str(next(iter(minimum_rows))) + "+",
                "price_cents": int(amount * 100),
                "currency": "CAD",
                "phase": phase,
                "fees_included": False,
                "taxes_included": False,
                "price_basis": "Published primary ticket face value per seat",
                "source_url": PRICE_URL,
                "observed_at": observed_at,
                "effective_season": effective_season,
                "season_basis": "Season inferred from source navigation and published schedule",
            }
        )
    if {int(Decimal(price) * 100) for _, _, price in rows} != {prices[0]["price_cents"]}:
        raise ValueError("Section table and advance price disagree")
    return prices, [
        {
            "sections": [int(v) for v in re.findall(r"\d{3}", sections_text)],
            "minimum_row": int(row),
            "advance_price_cents": int(Decimal(price) * 100),
        }
        for sections_text, row, price in rows
    ]


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--season", default="2026-27", help="Reviewed season for the current published price page"
    )
    parser.add_argument(
        "--html-dir",
        type=Path,
        help="Optional offline raw HTML directory with roughnecks-events.html and roughnecks-pricing.html",
    )
    args = parser.parse_args()
    observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    bodies = {}
    for key, url in (("events", EVENT_URL), ("pricing", PRICE_URL)):
        if args.html_dir:
            bodies[key] = (args.html_dir / f"roughnecks-{key}.html").read_bytes()
        else:
            with urlopen(url, timeout=30) as response:
                bodies[key] = response.read()
    events, event_facts = parse_events(bodies["events"].decode("utf-8"), observed_at)
    if {e["season"] for e in events} != {args.season}:
        raise ValueError(
            "Event season differs from reviewed price season; rerun with reviewed --season"
        )
    prices, table_facts = parse_prices(bodies["pricing"].decode("utf-8"), observed_at, args.season)
    manifest = {
        "retrieved_at_utc": observed_at,
        "retrieval": "offline HTML replay" if args.html_dir else "public HTTPS pages",
        "sources": [
            {
                "source_id": "roughnecks-" + key,
                "url": url,
                "response_sha256": sha256(bodies[key]).hexdigest(),
                "response_bytes": len(bodies[key]),
                "publisher": "Calgary Roughnecks",
                "license": "No open-data license asserted; facts extracted with attribution",
            }
            for key, url in (("events", EVENT_URL), ("pricing", PRICE_URL))
        ],
        "counts": {
            "scheduled_events": len(events),
            "home_events": sum(e["home_team"] == "Calgary Roughnecks" for e in events),
            "price_rules": len(prices),
            "eligible_sections": len(prices[0]["sections"]),
        },
        "not_observed": [
            "ticket sales",
            "remaining seat availability",
            "secondary market prices",
            "purchase cost",
            "realized revenue",
        ],
    }
    # Parse and validate everything before touching existing output artifacts.
    write_json(ROOT / "data/processed/events.json", events)
    write_json(ROOT / "data/processed/primary_prices.json", prices)
    write_json(
        ROOT / "data/raw/source_facts.json",
        {"schedule_rows": event_facts, "section_rows": table_facts},
    )
    write_json(ROOT / "data/source_manifest.json", manifest)
    print(json.dumps(manifest["counts"]))


if __name__ == "__main__":
    main()
