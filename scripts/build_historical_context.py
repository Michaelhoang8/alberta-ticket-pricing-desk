"""Validate and normalize the attributed, manually reviewed historical facts."""

from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]


def main():
    source_path = ROOT / "data/raw/historical_home_results.json"
    source = json.loads(source_path.read_text(encoding="utf-8"))
    games = []
    for row in source["rows"]:
        if len(row) != len(source["columns"]):
            raise ValueError("Invalid historical fact row width")
        game = dict(zip(source["columns"], row))
        game_date = date.fromisoformat(game["local_date"])
        if not date(2024, 11, 1) <= game_date <= date(2025, 4, 30):
            raise ValueError("Historical game outside 2025 regular season")
        if any(
            type(game[key]) is not int or game[key] < 0
            for key in ("home_score", "away_score", "reported_attendance")
        ):
            raise ValueError("Historical counts must be nonnegative integers")
        if game["home_score"] == game["away_score"]:
            raise ValueError("Final NLL result cannot be tied")
        game.update(
            event_id="history-cgy-" + game_date.strftime("%Y%m%d"),
            home_team="Calgary Roughnecks",
            season="2024-25",
            status="final",
            venue="Scotiabank Saddledome",
            source_url=source["source_url"],
            attendance_basis="Reported attendance in NLL record book; paid tickets and ticket revenue not observed",
        )
        games.append(game)
    if len(games) != 9 or len({g["event_id"] for g in games}) != 9:
        raise ValueError("Expected nine distinct Calgary home games")
    wins = sum(g["home_score"] > g["away_score"] for g in games)
    if wins != 3:
        raise ValueError("Extract does not reconcile to official 3-6 home record")
    counts = [g["reported_attendance"] for g in games]
    summary = {
        "games": len(games),
        "home_wins": wins,
        "home_losses": len(games) - wins,
        "attendance_total": sum(counts),
        "attendance_mean": round(mean(counts), 2),
        "attendance_median": median(counts),
        "attendance_min": min(counts),
        "attendance_max": max(counts),
    }
    output = ROOT / "data/processed/historical_context.json"
    output.write_text(json.dumps(games, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "source_url": source["source_url"],
        "source_title": source["source_title"],
        "printed_pages": source["printed_pages"],
        "extraction_method": source["extraction_method"],
        "curated_input_sha256": sha256(source_path.read_bytes()).hexdigest(),
        "source_response_sha256": None,
        "source_download_limitation": source["sha256_note"],
        "scope": "2025 Calgary home regular-season games only; not a full league dataset or a current form indicator",
        "summary": summary,
    }
    (ROOT / "data/historical_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
