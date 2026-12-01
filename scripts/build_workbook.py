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
    historical = wb.create_sheet("Historical context")
    source = wb.create_sheet("Published sources")
    for sheet, colour in ((calendar, ACCENT), (historical, "4C6276"), (source, "8B9AA7")):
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

    # Excel recalculates on open; values are never stale cached numbers.
    wb.calculation = CalcProperties(fullCalcOnLoad=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return home, history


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
        names = ["workbook-calendar", "workbook-history", "workbook-sources"]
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
