"""Published primary price rules, interpreted in the home venue's timezone."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

VENUE_TZ = ZoneInfo("America/Edmonton")


def price_phase(event_date: str, as_of: str, prices=None) -> dict:
    prices = prices or {"advance": 3200, "game_week": 3600, "game_day": 3900}
    game = date.fromisoformat(event_date)
    today = date.fromisoformat(as_of)
    monday = game - timedelta(days=game.weekday())
    if today > game:
        phase, amount, next_date, next_amount = "closed", None, None, None
    elif today == game:
        phase, amount, next_date, next_amount = "game_day", prices["game_day"], None, None
    elif today >= monday:
        phase, amount, next_date, next_amount = (
            "game_week",
            prices["game_week"],
            game.isoformat(),
            prices["game_day"],
        )
    else:
        phase, amount, next_date, next_amount = (
            "advance",
            prices["advance"],
            monday.isoformat(),
            prices["game_week"],
        )
    return dict(
        phase=phase,
        published_base_cents=amount,
        next_change_date=next_date,
        next_base_cents=next_amount,
        game_week_monday=monday.isoformat(),
        days_to_event=(game - today).days,
        fees_included=False,
    )


def eligible_seat(section, row) -> bool:
    try:
        return int(section) in {205, 206, 207, 217, 218, 219, 220, 221} and int(row) >= 9
    except (ValueError, TypeError):
        return False


def utc_to_venue_date(timestamp: str) -> str:
    value = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Timestamp must have a timezone")
    return value.astimezone(VENUE_TZ).date().isoformat()
