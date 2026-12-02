"""Build the editable Excel review workbook from committed public facts.

Requires openpyxl. With LibreOffice (``soffice``) on PATH it also recalculates
every formula headlessly, verifies date boundaries and historical statistics,
renders PNG previews (with ``pdftoppm``) and writes tests/workbook-validation.json.
No network access is needed.

    python scripts/build_workbook.py            # build, verify and render
    python scripts/build_workbook.py --no-verify
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.workbook.properties import CalcProperties
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "reports/ticket-pricing-review.xlsx"
DEFAULT_REVIEW_DATE = date(2026, 11, 25)
INK, MUTED, RULE, PALE, ACCENT, INPUT, BLUE = (
    "172432",
    "586777",
    "D9E0E6",
    "F4F6F8",
    "B63C28",
    "FFF1C8",
    "174C8C",
)
MONEY = '"C$"0.00'
DATE = "dd mmm yyyy"
PHASES = ("advance", "game_week", "game_day")


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def font(size=11, bold=False, color=INK):
    return Font(name="Arial", size=size, bold=bold, color=color)


def title(sheet, text, subtitle, last_col):
    sheet["A2"] = text
    sheet["A2"].font = font(17, True)
    for col in range(1, last_col + 1):
        sheet.cell(3, col).border = Border(bottom=Side("thin", color=ACCENT))
    sheet["A4"] = subtitle
    sheet["A4"].font = font(color=MUTED)


def header(sheet, row, labels):
    for col, label in enumerate(labels, 1):
        cell = sheet.cell(row, col, label)
        cell.font = font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=INK)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    sheet.row_dimensions[row].height = 30


def stripe(sheet, first, last, last_col):
    for row in range(first, last + 1):
        for col in range(1, last_col + 1):
            cell = sheet.cell(row, col)
            if (row - first) % 2 == 0:
                cell.fill = PatternFill("solid", fgColor=PALE)
            if row == last:
                cell.border = Border(bottom=Side("thin", color=RULE))


def widths(sheet, values):
    for col, width in values.items():
        sheet.column_dimensions[col].width = width


def notes(sheet, start, lines):
    for offset, text in enumerate(lines):
        sheet.cell(start + offset, 1, text).font = font(color=MUTED)


def build(review_date=DEFAULT_REVIEW_DATE, path=OUTPUT):
    events = load("data/processed/events.json")
    prices = {row["phase"]: row for row in load("data/processed/primary_prices.json")}
    manifest = load("data/source_manifest.json")
    history = load("data/processed/historical_context.json")
    home = [(18 + i, e) for i, e in enumerate(events) if e["home_team"] == "Calgary Roughnecks"]
    if len(events) != 18 or len(home) != 9 or set(prices) != set(PHASES) or len(history) != 9:
        raise ValueError("Source coverage changed; review the workbook layout before rebuilding")

    wb = Workbook()
    calendar = wb.active
    calendar.title = "Price calendar"
    review = wb.create_sheet("Pricing review")
    quotes = wb.create_sheet("Competitor quotes")
    historical = wb.create_sheet("Historical context")
    source = wb.create_sheet("Published sources")
    for sheet, colour in (
        (calendar, ACCENT),
        (review, BLUE),
        (quotes, "2E7D5B"),
        (historical, "4C6276"),
        (source, "8B9AA7"),
    ):
        sheet.sheet_view.showGridLines = False
        sheet.sheet_properties.tabColor = colour
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True

    # Published facts stay separate from the date-driven review.
    widths(source, {"A": 18, "B": 27, "C": 27, "D": 40, "E": 33})
    title(source, "Published source facts", prices["advance"]["source_url"], 5)
    source["A4"] = "Price rules: " + prices["advance"]["source_url"]
    source["A5"] = (
        f"Retrieved {manifest['retrieved_at_utc']}; 2026–27 season inferred from source navigation."
    )
    source["A5"].font = font(color=MUTED)
    header(
        source, 7, ["Phase", "Base price / seat", "Starts", "Eligible sections", "Fees and taxes"]
    )
    starts = {
        "advance": "Before game-week Monday",
        "game_week": "Monday of game week",
        "game_day": "Game date",
    }
    for row, phase in enumerate(PHASES, 8):
        rule = prices[phase]
        values = [
            phase.replace("_", " "),
            rule["price_cents"] / 100,
            starts[phase],
            ", ".join(map(str, rule["sections"])),
            "Excluded",
        ]
        for col, value in enumerate(values, 1):
            source.cell(row, col, value).font = font()
        source.cell(row, 2).number_format = MONEY
        source.cell(row, 2).alignment = Alignment(horizontal="center")
    stripe(source, 8, 10, 5)
    notes(
        source,
        12,
        [
            "Eligible rows: 9 and above. Prices are published primary base fares, not observed transactions.",
            "Schedule: " + events[0]["source_url"],
            "Home start times use America/Edmonton. Away timezones and venues are unconfirmed.",
            "No remaining inventory, secondary prices, sales, purchase costs, or realized revenue were observed.",
        ],
    )
    header(source, 17, ["Local date", "Home team", "Away team", "Venue", "Start (UTC)"])
    for row, event in enumerate(events, 18):
        start = event["start_utc"]
        values = [
            date.fromisoformat(event["local_date"]),
            event["home_team"],
            event["away_team"],
            event["venue"] or "Not confirmed",
            datetime.fromisoformat(start.replace("Z", "")) if start else "Not resolved",
        ]
        for col, value in enumerate(values, 1):
            source.cell(row, col, value).font = font()
        source.cell(row, 1).number_format = DATE
        source.cell(row, 1).alignment = Alignment(horizontal="center")
        source.cell(row, 5).number_format = "dd mmm yyyy hh:mm"
        source.cell(row, 5).alignment = Alignment(horizontal="center")
    stripe(source, 18, 17 + len(events), 5)

    # One editable review date drives every home-game price and deadline.
    widths(calendar, {"A": 17, "B": 27, "C": 18, "D": 12, "E": 17, "F": 14, "G": 17, "H": 14})
    title(
        calendar,
        "Calgary ticket price calendar",
        "Roughnecks home games, 2026–27. CAD per seat, before fees and taxes.",
        8,
    )
    calendar["A6"] = "Review date"
    calendar["A6"].font = font(bold=True)
    calendar["B6"] = review_date
    calendar["B6"].number_format = DATE
    calendar["B6"].font = font(bold=True, color=BLUE)
    calendar["B6"].fill = PatternFill("solid", fgColor=INPUT)
    calendar["C6"] = "Edit amber cell"
    calendar["C6"].font = font(color=MUTED)
    calendar["F6"] = "Home games"
    calendar["F6"].font = font(color=MUTED)
    calendar["G6"] = "=COUNT(A9:A17)"
    calendar["G6"].font = font(bold=True)
    validation = DataValidation(
        type="date",
        operator="between",
        formula1="DATE(2026,1,1)",
        formula2="DATE(2030,12,31)",
        showErrorMessage=True,
        errorTitle="Review date",
        error="Enter a date between 2026 and 2030.",
    )
    calendar.add_data_validation(validation)
    validation.add("B6")
    header(
        calendar,
        8,
        [
            "Game date",
            "Opponent",
            "Game-week Monday",
            "Days left",
            "Price phase",
            "Base price",
            "Next change",
            "Next price",
        ],
    )
    for r, (s, _event) in enumerate(home, 9):
        formulas = [
            f"='Published sources'!A{s}",
            f"='Published sources'!C{s}",
            f"=A{r}-WEEKDAY(A{r},2)+1",
            f'=IF(ISNUMBER($B$6),A{r}-INT($B$6),"")',
            f'=IF(NOT(ISNUMBER($B$6)),"Enter date",IF(INT($B$6)>A{r},"Event passed",'
            f'IF(INT($B$6)=A{r},"Game day",IF(INT($B$6)>=C{r},"Game week","Advance"))))',
            f'=IF(E{r}="Advance",\'Published sources\'!$B$8,IF(E{r}="Game week",'
            f"'Published sources'!$B$9,IF(E{r}=\"Game day\",'Published sources'!$B$10,\"\")))",
            f'=IF(E{r}="Advance",C{r},IF(E{r}="Game week",A{r},""))',
            f'=IF(E{r}="Advance",\'Published sources\'!$B$9,IF(E{r}="Game week",'
            f"'Published sources'!$B$10,\"\"))",
        ]
        for col, formula in enumerate(formulas, 1):
            cell = calendar.cell(r, col, formula)
            cell.font = font(bold=col == 6)
            if col in (1, 3, 4, 7):
                cell.alignment = Alignment(horizontal="center")
        for col in (1, 3, 7):
            calendar.cell(r, col).number_format = DATE
        calendar.cell(r, 4).number_format = "0"
        calendar.cell(r, 6).number_format = MONEY
        calendar.cell(r, 8).number_format = MONEY
        calendar.row_dimensions[r].height = 23
    stripe(calendar, 9, 17, 8)
    for text, fill, colour in (
        ("Game week", "FFF1C8", "814500"),
        ("Game day", "FBE0DA", "9B2C1F"),
        ("Enter date", "FBE0DA", "9B2C1F"),
    ):
        calendar.conditional_formatting.add(
            "E9:E17",
            FormulaRule(
                formula=[f'NOT(ISERROR(SEARCH("{text}",E9)))'],
                fill=PatternFill("solid", fgColor=fill, bgColor=fill),
                font=Font(bold=True, color=colour),
            ),
        )
    calendar["A20"] = "Eligible endzone seats"
    calendar["A20"].font = font(bold=True)
    notes(
        calendar,
        21,
        [
            "Sections 205, 206, 207, 217, 218, 219, 220, 221. Rows 9 and above.",
            "",
            "Calendar dates use Calgary local time. Game-week changes begin Monday; "
            "game-day pricing takes priority.",
            "Published price rules do not confirm seat availability. "
            "This workbook does not estimate resale demand.",
            "Refresh source facts when schedules or prices change, then rebuild this workbook.",
        ],
    )

    # Reported attendance is context, not paid sales or a demand forecast.
    widths(historical, {"A": 23, "B": 30, "C": 13, "D": 13, "E": 14, "F": 15, "G": 13, "H": 16})
    title(
        historical,
        "Historical home attendance",
        "Calgary Roughnecks, 2024–25 regular season. All nine home games.",
        8,
    )
    stats = [
        ("Home games", "=COUNT(A21:A29)"),
        ("Home wins", '=COUNTIF(E21:E29,"Win")'),
        ("Mean attendance", "=AVERAGE(F21:F29)"),
        ("Median attendance", "=MEDIAN(F21:F29)"),
        ("Lowest attendance", "=MIN(F21:F29)"),
        ("Highest attendance", "=MAX(F21:F29)"),
    ]
    for row, (label, formula) in enumerate(stats, 6):
        historical.cell(row, 1, label).font = font()
        cell = historical.cell(row, 2, formula)
        cell.font = font(bold=True)
        cell.number_format = "#,##0"
    header(
        historical,
        20,
        ["Game date", "Opponent", "CGY goals", "Away goals", "Result", "Attendance", "Source page"],
    )
    for row, game in enumerate(history, 21):
        values = [
            date.fromisoformat(game["local_date"]),
            game["away_team"],
            game["home_score"],
            game["away_score"],
            f'=IF(C{row}>D{row},"Win",IF(C{row}<D{row},"Loss","Tie"))',
            game["reported_attendance"],
            game["source_page"],
        ]
        for col, value in enumerate(values, 1):
            cell = historical.cell(row, col, value)
            cell.font = font()
            if col != 2:
                cell.alignment = Alignment(horizontal="center")
        historical.cell(row, 1).number_format = DATE
        historical.cell(row, 6).number_format = "#,##0"
    stripe(historical, 21, 29, 7)
    notes(
        historical,
        31,
        [
            "Source: NLL Record Book 2025-26 (2025 season results), printed pages 271–272. "
            + history[0]["source_url"],
            "Reported attendance includes no breakdown of paid tickets, revenue, or remaining seats.",
            "This past-season sample is not current form and is not used to estimate price elasticity.",
        ],
    )
    # Bars, not a line: games are separate events, so nothing lies between them.
    chart = BarChart()
    chart.type = "col"
    chart.title = "Reported attendance by home game"
    chart.legend = None
    chart.y_axis.number_format = "#,##0"
    chart.y_axis.majorGridlines = None
    chart.x_axis.number_format = "dd mmm"
    chart.add_data(Reference(historical, min_col=6, min_row=21, max_row=29), titles_from_data=False)
    chart.set_categories(Reference(historical, min_col=1, min_row=21, max_row=29))
    chart.series[0].graphicalProperties.solidFill = ACCENT
    chart.series[0].graphicalProperties.line.solidFill = ACCENT
    chart.gapWidth = 60
    chart.width, chart.height = 16, 6.6
    historical.add_chart(chart, "D6")

    pricing_sheets(review, quotes)

    # Excel recalculates on open; values are never stale cached numbers.
    wb.calculation = CalcProperties(fullCalcOnLoad=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return home, history


REVIEW_FIRST = 8  # first lot row on "Pricing review"
QUOTE_FIRST = 8  # first quote row on "Competitor quotes"
STAMP = "dd mmm yyyy hh:mm"


def utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)


def pricing_sheets(review, quotes):
    """The pricing policy as live formulas: edit a cost, ask or quote and it reprices.

    Mirrors ticketdesk.engine.review_lot (policy-v2); verify() checks every lot and
    quote against the engine after a LibreOffice recalculation.
    """
    cases = load("data/scenarios/practice.json")["cases"]
    title(
        review,
        "Pricing review",
        "Practice lots priced by the shipped rules: median qualifying competitor quote less C$1, "
        "within 15% a review (35% on game day), never below the floor for the time left. "
        "Yellow cells are inputs.",
        24,
    )
    title(
        quotes,
        "Competitor quotes",
        "Every comparison quote for every lot. A quote counts only if it matches the lot's "
        "event, section and row, has enough seats together, is in CAD, is fresh and is "
        "marked comparable.",
        14,
    )
    labels = [
        "Lot",
        "Case",
        "Event",
        "Section",
        "Row",
        "Seats",
        "Cost (C$)",
        "Ask now (C$)",
        "Seller deductions (%)",
        "Minimum margin (%)",
        "Review time (UTC)",
        "Game start (UTC)",
        "Hours to game",
        "Floor tier",
        "Max quote age (h)",
        "Floor (C$)",
        "Lowest allowed (C$)",
        "Highest allowed (C$)",
        "Qualifying quotes",
        "Median quote (C$)",
        "Target (C$)",
        "Suggested (C$)",
        "Action",
        "Below cost?",
        "Break-even (C$)",
    ]
    header(review, REVIEW_FIRST - 1, labels)
    header(
        quotes,
        QUOTE_FIRST - 1,
        [
            "Lot",
            "Quote",
            "Source",
            "Event",
            "Section",
            "Row",
            "Seats",
            "Currency",
            "All-in price",
            "Observed (UTC)",
            "Marked comparable",
            "Counts?",
            "Why not",
            "Price if counted (C$)",
        ],
    )
    q = QUOTE_FIRST
    for index, case in enumerate(cases):
        r = REVIEW_FIRST + index
        lot, event = case["lot"], case["event"]
        values = [
            lot["lot_id"],
            case["label"],
            lot["event_id"],
            lot["section"],
            lot["row"],
            lot["quantity"],
            lot["unit_cost_cents"] / 100,
            lot["asking_price_cents"] / 100,
            lot["seller_fee_bps"] / 100,
            lot["floor_margin_bps"] / 100,
            utc(case["as_of"]),
            utc(event["start_time"]),
        ]
        for col, value in enumerate(values, 1):
            review.cell(r, col, value).font = font()
        cost, ask, fee, margin = (
            f"ROUND(G{r}*100,0)",
            f"ROUND(H{r}*100,0)",
            f"I{r}*100",
            f"J{r}*100",
        )
        formulas = {
            13: f"=(L{r}-K{r})*24",
            14: f'=IF(M{r}<=0,"Closed",IF(M{r}>72,"Standard",IF(M{r}>24,"Break-even","Salvage")))',
            15: f'=IF(N{r}="Salvage",6,24)',
            16: (
                f'=IF(N{r}="Closed","",IF(N{r}="Standard",'
                f"MAX(1,ROUNDUP(ROUND({cost}*10000/(10000-{fee}-{margin}),6),0)),"
                f'IF(N{r}="Break-even",Y{r}*100,1))/100)'
            ),
            17: f'=MAX(1,ROUNDUP(ROUND({ask}*(10000-IF(N{r}="Salvage",3500,1500))/10000,6),0))/100',
            18: f"=ROUNDDOWN(ROUND({ask}*11500/10000,6),0)/100",
            25: f"=MAX(1,ROUNDUP(ROUND({cost}*10000/(10000-{fee}),6),0))/100",
        }
        first = q
        for quote in case["quotes"]:
            row = [
                lot["lot_id"],
                quote["quote_id"],
                quote.get("source", "Practice quote"),
                quote["event_id"],
                quote["section"],
                quote["row"],
                quote["quantity"],
                quote["currency"],
                quote["price_cents"] / 100,
                utc(quote["observed_at"]),
                "Yes" if quote.get("comparable") is True else "No",
            ]
            for col, value in enumerate(row, 1):
                quotes.cell(q, col, value).font = font()
            L = f"'Pricing review'!"
            age = f"(({L}$K${r}-J{q})*24)"
            # Column O holds the raw reason list; M trims the trailing separator.
            quotes.cell(q, 15).value = (
                f'=IF(D{q}<>{L}$C${r},"different event; ","")'
                f'&IF(E{q}<>{L}$D${r},"different section; ","")'
                f'&IF(F{q}<>{L}$E${r},"different row; ","")'
                f'&IF(K{q}<>"Yes","not marked comparable; ","")'
                f'&IF(H{q}<>"CAD","not in CAD; ","")'
                f'&IF(G{q}<{L}$F${r},"not enough seats together; ","")'
                f'&IF({age}<0,"observed after the review; ",'
                f'IF({age}>{L}$O${r},"over "&{L}$O${r}&" h old; ",""))'
            )
            quotes.cell(q, 13).value = f'=IF(O{q}="","",LEFT(O{q},LEN(O{q})-2))'
            quotes.cell(q, 12).value = f'=IF(O{q}="","Yes","No")'
            quotes.cell(q, 14).value = f'=IF(L{q}="Yes",I{q},"")'
            q += 1
        if q > first:
            span = f"'Competitor quotes'!N{first}:N{q - 1}"
            formulas[19] = f"=COUNT({span})"
            formulas[20] = f'=IF(S{r}=0,"",MEDIAN({span}))'
        else:
            formulas[19] = 0
            formulas[20] = '=""'
        formulas[21] = f'=IF(S{r}=0,"",MAX(1,ROUND(ROUND(T{r}*100,4)-100,0))/100)'
        blocked = f'OR(N{r}="Closed",P{r}>R{r},S{r}=0,T{r}<P{r})'
        formulas[22] = f'=IF({blocked},"",MIN(R{r},MAX(P{r},Q{r},U{r})))'
        formulas[23] = (
            f'=IF(N{r}="Closed","Do not price",IF(P{r}>R{r},"Escalate: floor above the 15% rise limit",'
            f'IF(S{r}=0,"Collect comparables",IF(T{r}<P{r},"Escalate: market below floor",'
            f'IF(V{r}=H{r},"Hold",IF(V{r}>H{r},"Raise","Lower"))))))'
        )
        formulas[24] = f'=IF(V{r}="","",IF(V{r}<Y{r},"Yes: loss mitigation","No"))'
        for col, value in formulas.items():
            review.cell(r, col, value).font = font(bold=col in (22, 23))
        for col in (7, 8, 16, 17, 18, 20, 21, 22, 25):
            review.cell(r, col).number_format = MONEY
        for col in (11, 12):
            review.cell(r, col).number_format = STAMP
        review.cell(r, 13).number_format = "0.0"
        for col in (7, 8, 9, 10, 11):
            review.cell(r, col).fill = PatternFill("solid", fgColor=INPUT)
    last_lot = REVIEW_FIRST + len(cases) - 1
    for row in range(QUOTE_FIRST, q):
        quotes.cell(row, 9).number_format = "0.00"
        quotes.cell(row, 10).number_format = STAMP
        quotes.cell(row, 14).number_format = MONEY
        for col in (9, 10, 11):
            quotes.cell(row, col).fill = PatternFill("solid", fgColor=INPUT)
    quotes.column_dimensions["O"].hidden = True
    review.freeze_panes = review.cell(REVIEW_FIRST, 2)
    quotes.freeze_panes = quotes.cell(QUOTE_FIRST, 3)
    widths(review, {"A": 11, "B": 22, "C": 22, "K": 17, "L": 17, "N": 11, "W": 34, "X": 18})
    for col in "DEFGHIJMOPQRSTUVY":
        review.column_dimensions[col].width = 12
    widths(
        quotes,
        {
            "A": 11,
            "B": 19,
            "C": 17,
            "D": 22,
            "H": 10,
            "I": 9,
            "J": 19,
            "K": 12,
            "L": 9,
            "M": 30,
            "N": 13,
        },
    )
    notes(
        review,
        last_lot + 2,
        [
            "Floor: cost plus margin over 72 hours out, break-even from 72 to 24 hours, then a "
            "C$0.01 salvage minimum. Floors round up, the 15% rise limit rounds down.",
            "Lots and costs are practice positions. Quotes are invented except PAPER-005's, "
            "which are resale listings read by hand from StubHub and SeatGeek (market log).",
            "Mirrors the app's engine (policy-v2); the build checks every lot against it.",
        ],
    )
    notes(
        quotes,
        q + 1,
        [
            "USD prices are kept as seen and never converted: the rules count CAD quotes only.",
            "Freshness is measured at the lot's review time: 24 hours, or 6 hours inside the final day.",
        ],
    )


def soffice():
    return shutil.which("soffice") or shutil.which("libreoffice")


def recalculated(path, workdir):
    """Recalculate with headless LibreOffice and return the cached-value workbook."""
    out = workdir / "recalculated"
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            soffice(),
            "--headless",
            "--calc",
            "--convert-to",
            "xlsx",
            "--outdir",
            str(out),
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    return load_workbook(out / path.name, data_only=True)


ACTIONS = {
    "Lower": "LOWER",
    "Raise": "RAISE",
    "Hold": "HOLD",
    "Collect comparables": "COLLECT_COMPARABLES",
    "Do not price": "DO_NOT_PRICE",
}


def verify_pricing(wb, check):
    """The workbook's formulas must reach the same decision as the app's engine."""
    import sys

    sys.path.insert(0, str(ROOT))
    from ticketdesk.engine import review_lot

    review, quotes = wb["Pricing review"], wb["Competitor quotes"]
    counted = {
        quotes.cell(row, 2).value: quotes.cell(row, 12).value == "Yes"
        for row in range(QUOTE_FIRST, quotes.max_row + 1)
        if quotes.cell(row, 2).value and quotes.cell(row, 12).value in ("Yes", "No")
    }
    for index, case in enumerate(load("data/scenarios/practice.json")["cases"]):
        r = REVIEW_FIRST + index
        result = review_lot(case["lot"], case["quotes"], case["event"], case["as_of"])
        action = review.cell(r, 23).value
        suggested = review.cell(r, 22).value
        check(
            f"{case['lot']['lot_id']} matches the engine",
            [
                ACTIONS.get(
                    action, "REVIEW_FLOOR" if str(action).startswith("Escalate") else action
                ),
                None if suggested in (None, "") else round(suggested * 100),
                round(review.cell(r, 16).value * 100),
            ],
            [result["action"], result["suggested_price_cents"], result["floor_price_cents"]],
        )
        check(
            f"{case['lot']['lot_id']} quotes counted as the engine counts them",
            sorted(q["quote_id"] for q in case["quotes"] if counted.get(q["quote_id"])),
            sorted(result["included_quote_ids"]),
        )


def verify(home, history):
    checks = []

    def check(label, actual, expected):
        passed = actual == expected
        checks.append({"label": label, "actual": actual, "expected": expected, "pass": passed})
        if not passed:
            raise AssertionError(f"{label}: got {actual!r}, expected {expected!r}")

    def day(value):
        return value.date().isoformat() if isinstance(value, datetime) else value

    def row(sheet, number, first="D", last="H"):
        return [day(cell.value) for cell in sheet[f"{first}{number}:{last}{number}"][0]]

    with tempfile.TemporaryDirectory() as temporary:
        workdir = Path(temporary)
        cases = [
            ("2026-11-25", 9, [24, "Advance", 32, "2026-12-14", 36]),
            ("2026-12-13", 9, [6, "Advance", 32, "2026-12-14", 36]),
            ("2026-12-14", 9, [5, "Game week", 36, "2026-12-19", 39]),
            ("2026-12-19", 9, [0, "Game day", 39, None, None]),
            ("2026-12-20", 9, [-1, "Event passed", None, None, None]),
            ("2026-11-25", 17, [143, "Advance", 32, "2027-04-12", 36]),
        ]
        for review, number, expected in cases:
            path = workdir / f"review-{review}.xlsx"
            build(date.fromisoformat(review), path)
            wb = recalculated(path, workdir / review)
            calendar = wb["Price calendar"]
            check(f"Row {number} on {review}", row(calendar, number), expected)
            if review == "2026-11-25" and number == 9:
                check("Home games counted", calendar["G6"].value, 9)
                check(
                    "First game, opponent and Monday",
                    row(calendar, 9, "A", "C"),
                    ["2026-12-19", "Colorado Mammoth", "2026-12-14"],
                )
                stats = [c[0].value for c in wb["Historical context"]["B6:B11"]]
                check(
                    "Historical statistics",
                    [round(v, 2) for v in stats],
                    [9, 3, 12086.33, 11759, 8854, 16443],
                )
                check(
                    "Attendance column matches source",
                    [c[0].value for c in wb["Historical context"]["F21:F29"]],
                    [g["reported_attendance"] for g in history],
                )
                check(
                    "Results derived from scores",
                    [c[0].value for c in wb["Historical context"]["E21:E29"]],
                    ["Win" if g["home_score"] > g["away_score"] else "Loss" for g in history],
                )
                verify_pricing(wb, check)
                check(
                    "Published fares intact",
                    [c[0].value for c in wb["Published sources"]["B8:B10"]],
                    [32, 36, 39],
                )
                errors = [
                    f"{sheet.title}!{cell.coordinate}"
                    for sheet in wb
                    for line in sheet.iter_rows()
                    for cell in line
                    if isinstance(cell.value, str) and cell.value.startswith("#")
                ]
                check("No formula errors", errors, [])
        path = workdir / "blank.xlsx"
        build(None, path)
        calendar = recalculated(path, workdir / "blank")["Price calendar"]
        check(
            "Blank date does not become zero",
            row(calendar, 9),
            [None, "Enter date", None, None, None],
        )
        path = workdir / "typed.xlsx"
        build("not a date", path)
        calendar = recalculated(path, workdir / "typed")["Price calendar"]
        check(
            "Typed text is flagged, not priced",
            row(calendar, 9),
            [None, "Enter date", None, None, None],
        )
    return checks


def render():
    """PDF via LibreOffice, then one PNG per sheet's first page."""
    if not shutil.which("pdftoppm"):
        return []
    shots = ROOT / "docs/screenshots"
    with tempfile.TemporaryDirectory() as temporary:
        workdir = Path(temporary)
        names = [
            "workbook-calendar",
            "workbook-pricing-review",
            "workbook-competitor-quotes",
            "workbook-history",
            "workbook-sources",
        ]
        for index, name in enumerate(names):
            # Hide, don't delete, other sheets: cross-sheet formulas must still resolve.
            wb = load_workbook(OUTPUT)
            wb.active = index
            for position, sheet in enumerate(wb.worksheets):
                sheet.sheet_state = "visible" if position == index else "hidden"
                sheet.sheet_view.tabSelected = position == index
            single = workdir / f"{name}.xlsx"
            wb.save(single)
            subprocess.run(
                [
                    soffice(),
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(workdir),
                    str(single),
                ],
                check=True,
                capture_output=True,
                timeout=120,
            )
            subprocess.run(
                [
                    "pdftoppm",
                    "-png",
                    "-r",
                    "110",
                    "-singlefile",
                    "-f",
                    "1",
                    str(workdir / f"{name}.pdf"),
                    str(shots / name),
                ],
                check=True,
            )
        return [f"docs/screenshots/{name}.png" for name in names]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-verify", action="store_true", help="Skip LibreOffice checks")
    args = parser.parse_args()
    home, history = build()
    result = {"workbook": str(OUTPUT.relative_to(ROOT)), "home_games": len(home)}
    if not args.no_verify:
        if not soffice():
            raise SystemExit("LibreOffice (soffice) is required to verify; use --no-verify to skip")
        checks = verify(home, history)
        screenshots = render()
        evidence = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "builder": "scripts/build_workbook.py (openpyxl)",
            "recalculation": "LibreOffice headless; workbook also sets fullCalcOnLoad for Excel",
            "native_excel_executed": False,
            "source_retrieved_at": load("data/source_manifest.json")["retrieved_at_utc"],
            "checks_passed": len(checks),
            "checks": checks,
            "screenshots": screenshots,
        }
        (ROOT / "tests/workbook-validation.json").write_text(
            json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
        )
        result["checks_passed"] = len(checks)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
