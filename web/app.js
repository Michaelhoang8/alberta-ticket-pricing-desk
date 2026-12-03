"use strict";
const $ = (s) => document.querySelector(s);
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const money = (n) =>
  n == null
    ? "—"
    : new Intl.NumberFormat("en-CA", {
        style: "currency",
        currency: "CAD",
        currencyDisplay: "narrowSymbol",
      }).format(n / 100);
const cad = (n) => (n == null ? "—" : `C${money(n)}`);
const DAY = 86_400_000;
const toDay = (iso) => new Date(iso + "T12:00:00Z");
const date = (v, opt = { month: "short", day: "numeric" }) =>
  toDay(v).toLocaleDateString("en-CA", { timeZone: "UTC", ...opt });
const iso = (d) => d.toISOString().slice(0, 10);
const PHASES = ["advance", "game_week", "game_day"];
const PHASE_LABEL = {
  advance: "Advance",
  game_week: "Game week",
  game_day: "Game day",
  closed: "Played",
};
const FLOOR_LABELS = {
  standard: "Cost + margin floor",
  break_even: "Break-even floor (inside 72 h)",
  salvage: "Salvage floor (final 24 h)",
  closed: "Game started",
};
// Dark by default; the topbar button switches to the light theme and remembers the choice.
(() => {
  const root = document.documentElement;
  const button = document.getElementById("theme-toggle");
  let saved = null;
  try {
    saved = localStorage.getItem("ticketdesk-theme");
  } catch {}
  const apply = (theme) => {
    if (theme === "light") root.setAttribute("data-theme", "light");
    else root.removeAttribute("data-theme");
    if (button) {
      button.textContent = theme === "light" ? "Light" : "Dark";
      button.setAttribute("aria-pressed", String(theme !== "light"));
      button.title = theme === "light" ? "Switch to the dark theme" : "Switch to the light theme";
    }
  };
  apply(saved === "light" ? "light" : "dark");
  button?.addEventListener("click", () => {
    const next = root.getAttribute("data-theme") === "light" ? "dark" : "light";
    apply(next);
    try {
      localStorage.setItem("ticketdesk-theme", next);
    } catch {}
  });
})();

// Links a rule to the published research behind it (data/research.json).
const researchLinks = (rule) => {
  const r = data?.research;
  const papers = r?.rules[rule]?.papers || [];
  return papers
    .map((id) => r.papers.find((p) => p.id === id))
    .map(
      (p) =>
        `<a href="${esc(p.url)}" target="_blank" rel="noreferrer" title="${esc(p.finding)}">${esc(p.short)}</a>`,
    )
    .join(", ");
};
const researchLine = (r) => {
  const rules = [r.floor_tier, "secondary_median"];
  if (r.demand_context) rules.push("demand_context");
  const parts = rules
    .filter((k) => data?.research?.rules[k])
    .map((k) => `${esc(data.research.rules[k].label)}: ${researchLinks(k)}`);
  return parts.length
    ? `<p class="research-line"><b>Research behind these rules.</b> ${parts.join("; ")}.</p>`
    : "";
};
function renderResearch() {
  const r = data?.research;
  if (!r) return;
  $("#research-list").innerHTML = Object.values(r.rules)
    .map((rule) => {
      const papers = rule.papers.map((id) => r.papers.find((p) => p.id === id));
      return `<tr><th scope="row">${esc(rule.label)}</th><td>${papers.map((p) => `<a href="${esc(p.url)}" target="_blank" rel="noreferrer">${esc(p.short)}</a>`).join("<br>")}</td></tr>`;
    })
    .join("");
  $("#research-papers").innerHTML = r.papers
    .map(
      (p) =>
        `<li><a href="${esc(p.url)}" target="_blank" rel="noreferrer">${esc(p.short)}</a><p>${esc(p.finding)}</p><p><b>Applied:</b> ${esc(p.applied)}</p><p class="muted"><b>Limit:</b> ${esc(p.limit)}</p></li>`,
    )
    .join("");
}
const words = (s) => {
  let value = String(s).replaceAll("_", " ");
  if (value === value.toUpperCase()) value = value.toLowerCase();
  return value.replace(/^./, (c) => c.toUpperCase());
};
const city = (team) => team.replace(/ (Desert Dogs|[^ ]+)$/, "");

let data,
  practice,
  selected = 0,
  currentCase = 0,
  currentResult = null,
  reviewedInputs = null,
  reviewVersion = 0,
  calendarVersion = 0;

function invalidateReview() {
  reviewVersion++;
  currentResult = null;
  reviewedInputs = null;
  $("#decision-form button").disabled = true;
}
async function api(path, body) {
  const response = await fetch(
    path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const value = await response.json();
  if (!response.ok) throw Error(value.error || "Request failed");
  return value;
}
function error(err) {
  $("#error").hidden = false;
  $("#error").textContent = err.message || err;
}
function clearError() {
  $("#error").hidden = true;
}

/* Tabs, with arrow-key navigation. */
function setTab(name) {
  document.querySelectorAll(".panel").forEach((p) => (p.hidden = p.id !== name));
  document.querySelectorAll(".tab").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === name);
    b.setAttribute("aria-selected", b.dataset.tab === name);
    b.tabIndex = b.dataset.tab === name ? 0 : -1;
  });
  if (name === "log") loadLog().catch(error);
  if (name === "history") renderHistory();
}
$(".tabs").setAttribute("role", "tablist");
document.querySelectorAll(".tab").forEach((tab, index) => {
  tab.setAttribute("role", "tab");
  tab.id = `tab-${tab.dataset.tab}`;
  tab.setAttribute("aria-controls", tab.dataset.tab);
  tab.tabIndex = index === 0 ? 0 : -1;
  const panel = document.getElementById(tab.dataset.tab);
  panel.setAttribute("role", "tabpanel");
  panel.setAttribute("aria-labelledby", tab.id);
  tab.addEventListener("click", () => {
    clearError();
    setTab(tab.dataset.tab);
  });
  tab.addEventListener("keydown", (event) => {
    const tabs = [...document.querySelectorAll(".tab")];
    let next;
    if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
    else if (event.key === "ArrowLeft") next = (index + tabs.length - 1) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    if (next !== undefined) {
      event.preventDefault();
      tabs[next].focus();
      tabs[next].click();
    }
  });
});

/* Charts are drawn at their container's width so labels stay legible on phones. */
function chartWidth(selector) {
  // Content width, without padding, so the chart is drawn at 1:1 and text keeps its size.
  const el = document.querySelector(selector);
  if (!el || !el.clientWidth) return 640;
  const style = getComputedStyle(el);
  const inner = el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  return Math.round(Math.min(640, Math.max(280, inner)));
}
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    if (data) renderCalendar();
    if (currentResult && reviewedInputs) {
      const holder = document.createElement("div");
      holder.innerHTML = priceRail(currentResult, reviewedInputs.quotes);
      $(".rail")?.replaceWith(holder.firstElementChild);
    }
  }, 150);
});

/* Saddledome seating chart, drawn in the app's own style (not to scale).
   200 level: venue seating map (208-216 east, 221-228 and 201-203 west, so 204-207
   and 217-220 at the ends). 100-level and press-level positions: third-party seating
   chart (RateYourSeats), checked against Ticketmaster's event map on 1 Dec 2026. Each
   list runs clockwise from the top-left corner: east side, south end, west side,
   north end; the bottom side is drawn right to left. */
const ARENA_ORDER = [
  [216, 215, 214, 213, 212, 211, 210, 209, 208],
  [207, 206, 205, 204],
  [203, 202, 201, 228, 227, 226, 225, 224, 223, 222, 221],
  [220, 219, 218, 217],
];
const LOWER_ORDER = [
  [112, 111, 110, 109, 108, 107],
  [106, 105, 104, 103, 102],
  [101, 122, 121, 120, 119],
  [118, 117, 116, 115, 114, 113],
];
const PRESS_EAST = [10, 11, 12, 13, 14, 15, 16, 17, 18];
const PRESS_WEST = [1, 2, 3, 4, 5, 6, 7, 8, 9];
// Terrace sections have about 24 rows (third-party seating guides; corners run to 26).
const ARENA_ROWS = 24;
function stadiumPoint(cx, cy, a, r, side, f) {
  // Point on a stadium track: straight sides of half-length a, semicircular ends of
  // radius r. side: 0 top (east), 1 right end (south), 2 bottom (west), 3 left end (north).
  if (side === 0) return [cx - a + 2 * a * f, cy - r];
  if (side === 2) return [cx + a - 2 * a * f, cy + r];
  const t = side === 1 ? -Math.PI / 2 + Math.PI * f : Math.PI / 2 + Math.PI * f;
  const ox = side === 1 ? cx + a : cx - a;
  return [ox + r * Math.cos(t), cy + r * Math.sin(t)];
}
function arenaMap({
  highlight = new Set(),
  phase = "advance",
  minRow = 9,
  mark = null,
  markRow = null,
  compact = false,
  prices = null,
}) {
  // prices: {section: {all, front, back}} in cents; colours sections by price tier.
  const tiers = prices
    ? [...new Set(Object.values(prices).flatMap((p) => Object.values(p)))].sort((x, y) => y - x)
    : [];
  const priceAt = (section, part) => {
    const p = prices && prices[section];
    return p ? (p[part] ?? p.all ?? null) : null;
  };
  const tierClass = (cents) =>
    cents == null ? "price unseen" : `price tier-${tiers.indexOf(cents)}`;
  const priceNote = (cents) =>
    prices ? (cents == null ? ", not checked" : `, ${cad(cents)}`) : "";
  const W = 700,
    H = 400,
    cx = 350,
    cy = 200,
    a = 150,
    lowIn = 50,
    lowOut = 86,
    rIn = 96,
    rOut = 152,
    pressIn = 160,
    pressOut = 186;
  const rowR = (row) => rIn + ((rOut - rIn) * (row - 1)) / ARENA_ROWS;
  const rSplit = rowR(minRow);
  const fmt = (pt) => pt.map((v) => v.toFixed(1)).join(",");
  const arc = (side, f0, f1, r, steps) => {
    const pts = [];
    for (let k = 0; k <= steps; k++)
      pts.push(stadiumPoint(cx, cy, a, r, side, f0 + ((f1 - f0) * k) / steps));
    return pts;
  };
  const band = (side, f0, f1, r0, r1, steps) =>
    [...arc(side, f0, f1, r1, steps), ...arc(side, f0, f1, r0, steps).reverse()].map(fmt).join(" ");
  const label = [];
  const text = (x, y, value, cls) =>
    label.push(
      `<text class="${cls}" x="${x.toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="middle">${value}</text>`,
    );
  let svg = `<svg viewBox="0 0 ${W} ${H}" class="arena-svg${compact ? " compact" : ""}" role="img" aria-label="Scotiabank Saddledome seating chart, rows ${minRow} and above outside the dashed line`;
  svg += highlight.size ? `; Endzone Plus sections ${[...highlight].join(", ")}` : "";
  svg += mark
    ? `; this lot is in section ${esc(mark)}${markRow ? `, row ${esc(markRow)}` : ""}`
    : "";
  svg += `">`;

  // Press levels: boxes above the east (top) and west (bottom) sides.
  [
    [PRESS_EAST, 0],
    [PRESS_WEST, 2],
  ].forEach(([boxes, side]) => {
    boxes.forEach((n, i) => {
      const f0 = i / boxes.length,
        f1 = (i + 1) / boxes.length;
      svg += `<polygon class="press" points="${band(side, f0 + 0.004, f1 - 0.004, pressIn, pressOut, 1)}"><title>Press level ${n}</title></polygon>`;
      if (!compact) {
        const [tx, ty] = stadiumPoint(cx, cy, a, (pressIn + pressOut) / 2, side, (f0 + f1) / 2);
        text(tx, ty, `PL${n}`, "press-label");
      }
    });
  });

  // Playing floor.
  svg += `<rect class="floor" x="${cx - a - 22}" y="${cy - 34}" width="${2 * a + 44}" height="68" rx="28"/>`;
  svg += `<line class="floor-line" x1="${cx}" x2="${cx}" y1="${cy - 34}" y2="${cy + 34}"/>`;
  svg += `<circle class="floor-line" cx="${cx}" cy="${cy}" r="12"/>`;
  for (const dx of [-1, 1])
    svg += `<rect class="floor-line" x="${cx + dx * (a - 6) - 9}" y="${cy - 9}" width="18" height="18" rx="9"/>`;

  // 100 level (no row detail published).
  LOWER_ORDER.forEach((group, side) => {
    group.forEach((section, i) => {
      const f0 = i / group.length,
        f1 = (i + 1) / group.length,
        steps = side % 2 ? 5 : 1;
      const cents = priceAt(section, "all"),
        tier = prices ? tierClass(cents) : "";
      svg += `<polygon class="section lower ${tier}" points="${band(side, f0, f1, lowIn, lowOut, steps)}"><title>Section ${section}${priceNote(cents)}</title></polygon>`;
      if (!compact) {
        const [tx, ty] = stadiumPoint(cx, cy, a, (lowIn + lowOut) / 2, side, (f0 + f1) / 2);
        text(tx, ty, section, `lower-label ${tier}`);
      }
    });
  });

  // 200 level, split at the first Endzone Plus row.
  let rowLines = "",
    split = "",
    rowMark = "";
  ARENA_ORDER.forEach((group, side) => {
    group.forEach((section, i) => {
      const f0 = i / group.length,
        f1 = (i + 1) / group.length,
        steps = side % 2 ? 6 : 1;
      const marked = String(section) === String(mark);
      const plus = highlight.has(section);
      const frontCents = priceAt(section, "front"),
        backCents = priceAt(section, "back");
      const back = prices ? tierClass(backCents) : marked ? "marked" : plus ? `hl ${phase}` : "";
      const front = prices ? tierClass(frontCents) : marked ? "marked-front" : "";
      svg += `<polygon class="section front ${front}" points="${band(side, f0, f1, rIn, rSplit, steps)}"><title>Section ${section}, rows 1–${minRow - 1}${priceNote(frontCents)}</title></polygon>`;
      svg += `<polygon class="section back ${back}" points="${band(side, f0, f1, rSplit, rOut, steps)}"><title>Section ${section}, rows ${minRow}–${ARENA_ROWS}${plus ? " (Endzone Plus)" : ""}${priceNote(backCents)}</title></polygon>`;
      if (!compact)
        for (let row = 2; row <= ARENA_ROWS; row++)
          if (row !== minRow)
            rowLines += `M${arc(side, f0, f1, rowR(row), steps).map(fmt).join("L")}`;
      split += `M${arc(side, f0, f1, rSplit, steps).map(fmt).join("L")}`;
      if (marked && markRow) {
        const r = rowR(Math.min(Math.max(Number(markRow), 1), ARENA_ROWS) + 0.5);
        rowMark = `<path class="row-mark" d="M${arc(side, f0, f1, r, steps).map(fmt).join("L")}"/>`;
      }
      if (!compact) {
        const [tx, ty] = stadiumPoint(cx, cy, a, (rSplit + rOut) / 2, side, (f0 + f1) / 2);
        text(tx, ty, section, `section-label ${back}`);
      }
    });
  });
  if (rowLines) svg += `<path class="row-lines" d="${rowLines}"/>`;
  svg += `<path class="row-split" d="${split}"/>` + rowMark;
  if (compact && mark)
    text(
      cx,
      cy + 6,
      `Section ${esc(mark)}${markRow ? `, row ${esc(markRow)}` : ""}`,
      "floor-label",
    );
  else if (!compact) text(cx, cy + 25, "Floor", "bowl-label");
  return svg + label.join("") + "</svg>";
}

/* Price calendar. */
const DRAW_NOTE = {
  weaker: " Weaker draw: expect slower sales and review lots more often.",
  stronger: " Stronger draw.",
};
function ordinal(n) {
  const s = ["th", "st", "nd", "rd"],
    v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}
function countdownText(days) {
  if (days < 0) return "Game played";
  if (days === 0) return "Game day";
  return days === 1 ? "1 day to game" : `${days} days to game`;
}

function renderStaircase(e, prices) {
  // Box-office price steps for one game, with the review date marked.
  const W = chartWidth("#staircase"),
    left = 46,
    right = 16,
    top = 24;
  const asOf = toDay(data.as_of),
    monday = toDay(e.game_week_monday),
    game = toDay(e.local_date);
  const start = new Date(Math.min(asOf - DAY * 3, monday - 21 * DAY));
  const end = new Date(Math.max(game.getTime() + DAY, asOf.getTime() + DAY));
  const x = (d) => left + ((d - start) / (end - start)) * (W - left - right);
  // Far-off games squeeze game week into a few pixels: stack the two right-hand
  // date labels on separate lines instead of letting them overlap.
  const narrow = W < 480 || x(game) - x(monday) < 130,
    H = narrow ? 250 : 230,
    bottom = narrow ? 58 : 40;
  const values = PHASES.map((p) => prices[p].price_cents);
  const lo = Math.min(...values) * 0.85,
    hi = Math.max(...values) * 1.06;
  const y = (c) => top + (1 - (c - lo) / (hi - lo)) * (H - top - bottom);
  const steps = [
    ["advance", start, monday],
    ["game_week", monday, game],
    ["game_day", game, new Date(game.getTime() + DAY)],
  ];
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Box-office price steps for this game: ${values
    .map((v, i) => `${PHASE_LABEL[PHASES[i]]} ${cad(v)}`)
    .join(", ")}">`;
  for (const c of [...new Set(values)]) {
    svg += `<line class="grid" x1="${left}" x2="${W - right}" y1="${y(c)}" y2="${y(c)}"/>`;
    svg += `<text class="axis" x="${left - 8}" y="${y(c) + 4}" text-anchor="end">${money(c).replace(".00", "")}</text>`;
  }
  steps.forEach(([phase, a, b], i) => {
    const c = prices[phase].price_cents;
    svg += `<rect class="fill ${phase}" x="${x(a)}" y="${y(c)}" width="${x(b) - x(a)}" height="${H - bottom - y(c)}"/>`;
    svg += `<line class="step ${phase}" x1="${x(a)}" x2="${x(b)}" y1="${y(c)}" y2="${y(c)}"/>`;
    if (i > 0) {
      const prev = prices[steps[i - 1][0]].price_cents;
      svg += `<line class="riser" x1="${x(a)}" x2="${x(a)}" y1="${y(prev)}" y2="${y(c)}"/>`;
    }
  });
  svg += `<line class="baseline" x1="${left}" x2="${W - right}" y1="${H - bottom}" y2="${H - bottom}"/>`;
  for (const [d, label, anchor, row] of [
    [start, date(iso(start)), "start", 0],
    [monday, `Mon ${date(e.game_week_monday)}`, narrow ? "end" : "middle", 0],
    [game, `Game ${date(e.local_date)}`, narrow ? "end" : "middle", narrow ? 1 : 0],
  ]) {
    const ax = narrow && anchor === "end" ? Math.min(x(d) + 4, W - 2) : x(d);
    svg += `<line class="tick" x1="${x(d)}" x2="${x(d)}" y1="${H - bottom}" y2="${H - bottom + 5 + row * 16}"/>`;
    svg += `<text class="axis" x="${ax}" y="${H - bottom + 20 + row * 18}" text-anchor="${anchor}">${esc(label)}</text>`;
  }
  if (e.published_base_cents != null) {
    const tx = x(asOf),
      ty = y(e.published_base_cents);
    svg += `<line class="today" x1="${tx}" x2="${tx}" y1="${top - 8}" y2="${H - bottom}"/>`;
    svg += `<circle class="today-dot ${e.phase}" cx="${tx}" cy="${ty}" r="6"/>`;
    const labelLeft = tx > W - 150;
    svg += `<text class="today-label" x="${tx + (labelLeft ? -10 : 10)}" y="${top + 2}" text-anchor="${labelLeft ? "end" : "start"}">Review date, ${esc(date(data.as_of))}</text>`;
  }
  return svg + "</svg>";
}

/* Seat prices: hand-recorded box-office prices by section for one game. */
let mapMode = "offer";
const SEAT_PRICE_EVENT = "cgy-20261219-colorado";
function seatPriceView() {
  const rows = (data.seat_prices || []).filter((r) => r.event_id === SEAT_PRICE_EVENT);
  const primary = rows.filter((r) => r.channel === "primary");
  const prices = {};
  primary.forEach((r) => {
    const p = (prices[r.section] ||= {});
    p[r.band] = Math.min(p[r.band] ?? Infinity, r.price_cents);
  });
  // The largest price step across the row-9 line inside one section.
  const span = (rows) => {
    const [lo, hi] = String(rows).split("-").map(Number);
    return (hi || lo || 0) - (lo || 0);
  };
  let step = null;
  primary
    .filter((r) => r.band === "front")
    .forEach((front) => {
      const back = primary.find((r) => r.section === front.section && r.band === "back");
      if (!back) return;
      const drop = 1 - back.price_cents / front.price_cents;
      if (
        !step ||
        drop > step.drop ||
        (drop === step.drop && span(front.rows) >= span(step.front.rows))
      )
        step = { front, back, drop };
    });
  const resale = rows.filter((r) => r.channel === "secondary").map((r) => r.price_cents);
  return { prices, step, resale, observed: primary.length ? primary[0].observed_at_local : null };
}
function renderArena(prices) {
  const view = mapMode === "prices" ? seatPriceView() : null;
  $("#arena-map").innerHTML = arenaMap({
    highlight: new Set(prices.advance.sections),
    phase: data.events[selected].phase,
    minRow: parseInt(prices.advance.row_rule, 10) || 9,
    prices: view ? view.prices : null,
  });
  document
    .querySelectorAll("[data-map]")
    .forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.map === mapMode)));
  $(".offer-text").hidden = !!view;
  $(".price-text").hidden = !view;
  if (!view) {
    $("#map-legend").innerHTML = "";
    return;
  }
  const tiers = [...new Set(Object.values(view.prices).flatMap((p) => Object.values(p)))].sort(
    (x, y) => y - x,
  );
  $("#map-legend").innerHTML =
    tiers.map((c, i) => `<span><i class="swatch tier-${i}"></i>${cad(c)}</span>`).join("") +
    '<span><i class="swatch unseen"></i>Not checked</span>';
  const s = view.step;
  const rowText = (rows) => esc(String(rows).replace("-", "–"));
  let insight = s
    ? `Section ${esc(s.front.section)}: rows ${rowText(s.front.rows)} are ${cad(s.front.price_cents)} at the box office, rows ${rowText(s.back.rows)} are ${cad(s.back.price_cents)}. One row further back costs ${Math.round(s.drop * 100)}% less.`
    : "";
  if (view.resale.length) {
    const lo = Math.min(...view.resale),
      hi = Math.max(...view.resale);
    insight += ` On StubHub, the cheapest resale in those Endzone Plus rows was ${hi > lo ? `${cad(lo)} to ${cad(hi)}` : cad(lo)}, above the box office for the same seats.`;
  }
  $(".price-insight").textContent = insight;
  if (view.observed) {
    const day = view.observed.slice(0, 10);
    $(".price-text h3 + p").textContent =
      `Dec 19 vs Colorado, as listed on Ticketmaster ${date(day, { month: "short" })} ${date(day, { day: "numeric" })}`;
  }
}

/* Buy or pass: is an advance box-office seat worth buying to resell? */
function boxOfficeAllIn(base) {
  const c = data.observed_checkout;
  return Math.round(base * (1 + c.gst_rate)) + c.flat_fee_cents_per_ticket;
}
function buyCap() {
  const day = data.primary_prices.find((p) => p.phase === "game_day");
  return boxOfficeAllIn(day.price_cents);
}
function renderBuy(resetResale = false) {
  const e = data.events[selected],
    c = data.observed_checkout;
  if (!c) return;
  if (resetResale || !$("#buy-resale").value) $("#buy-resale").value = (buyCap() / 100).toFixed(2);
  const resale = Math.round(Number($("#buy-resale").value) * 100),
    share = Math.min(Math.max(Number($("#buy-sell").value), 0), 100) / 100,
    fee = Math.min(Math.max(Number($("#buy-fee").value), 0), 50) / 100;
  const out = $("#buy-result");
  if (e.published_base_cents == null || e.phase === "game_day") {
    out.innerHTML = `<p class="buy-verdict pass">Nothing to buy below the cap</p><p>${e.published_base_cents == null ? "Box-office pricing has closed for this game." : "On game day the box office is already at its top price, so there is no spread to buy into."}</p>`;
    $("#buy-basis").textContent = "";
    return;
  }
  const cost = boxOfficeAllIn(e.published_base_cents),
    net = resale * (1 - fee),
    breakEven = net > 0 ? cost / net : Infinity,
    expected = share * net - cost,
    best = net - cost;
  const verdict =
    breakEven > 1
      ? ["pass", "Pass: it loses money even if every ticket sells"]
      : share >= breakEven
        ? ["buy", "Buy: the expected sell-through clears break-even"]
        : ["pass", `Pass: it needs ${(breakEven * 100).toFixed(1)}% of tickets to sell`];
  const signed = (v) => `${v < 0 ? "−" : ""}${cad(Math.abs(Math.round(v)))}`;
  out.innerHTML =
    `<p class="buy-verdict ${verdict[0]}">${verdict[1]}</p>` +
    `<div class="buy-stats">` +
    `<div><span>Cost today, all-in</span><b>${cad(cost)}</b></div>` +
    `<div><span>Kept per sale after deductions</span><b>${cad(Math.round(net))}</b></div>` +
    `<div><span>Break-even sell-through</span><b>${breakEven > 1 ? "Never" : `${(breakEven * 100).toFixed(1)}%`}</b></div>` +
    `<div><span>Profit if every ticket sells</span><b class="${best < 0 ? "loss" : ""}">${signed(best)}</b></div>` +
    `<div><span>Expected profit at ${Math.round(share * 100)}% sold</span><b class="${expected < 0 ? "loss" : ""}">${signed(expected)}</b></div>` +
    `</div>`;
  const checkout = c.observed_at_local.slice(0, 10);
  $("#buy-basis").textContent =
    `Cost is the box-office price on the review date plus 5% GST and C$${(c.flat_fee_cents_per_ticket / 100).toFixed(2)} a ticket in flat fees (service fee and a share of the order fee), from a real checkout on ${date(checkout, { month: "short" })} ${date(checkout, { day: "numeric" })}. ` +
    `The default resale price is the cap: while the box office has seats, a buyer can pay ${cad(buyCap())} there on game day, so resale listings above it rarely sell. Unsold tickets are worth nothing.`;
}

/* Market watch: the hand-recorded checks for the selected game. */
function renderWatch() {
  const e = data.events[selected];
  const rows = (data.market_watch || []).filter((r) => r.event_id === e.event_id);
  if (!rows.length) {
    $("#watch").innerHTML =
      '<tr><td colspan="6">No market checks logged for this game yet. The routine is in data/market-log/README.md.</td></tr>';
    $("#watch-summary").textContent = "";
    return;
  }
  const day = (r) => r.observed_at_local.slice(0, 10);
  const boxOn = (d) =>
    rows.find((r) => r.channel === "primary" && day(r) === d && r.all_in_cents != null);
  const when = (r) =>
    `${date(day(r), { month: "short" })} ${date(day(r), { day: "numeric" })}, ${r.observed_at_local.slice(11)}`;
  $("#watch").innerHTML = rows
    .map((r) => {
      const box = boxOn(day(r));
      const vs =
        r.channel === "secondary" && r.all_in_cents != null && box
          ? `${r.all_in_cents >= box.all_in_cents ? "+" : "−"}${Math.round(Math.abs(r.all_in_cents / box.all_in_cents - 1) * 100)}%`
          : "";
      const price =
        r.all_in_cents == null
          ? r.channel === "secondary"
            ? "No resale listed"
            : "—"
          : `${/US\$/.test(r.notes) ? "≈ " : ""}${cad(r.all_in_cents)}`;
      const supply =
        r.listings == null
          ? ""
          : r.channel === "primary"
            ? `${r.listings} box-office pairs`
            : r.listings === 0
              ? ""
              : `${r.listings} listings`;
      return `<tr title="${esc(r.notes)}"><td>${when(r)}</td><td>${esc(r.channel === "primary" ? "Box office" : r.source)}</td><td>${esc(r.section.replace(/-/g, "–"))}${r.row ? `, row ${esc(r.row)}` : ""}</td><td class="num">${price}</td><td class="num">${vs}</td><td>${esc(supply)}</td></tr>`;
    })
    .join("");
  const latest = rows[0].observed_at_local.slice(0, 10);
  const box = boxOn(latest);
  const resale = rows
    .filter((r) => day(r) === latest && r.channel === "secondary" && r.all_in_cents != null)
    .map((r) => r.all_in_cents);
  $("#watch-summary").textContent =
    box && resale.length
      ? `Latest check: resale starts ${Math.round((Math.min(...resale) / box.all_in_cents - 1) * 100)}% above the box office's ${cad(box.all_in_cents)} all-in${box.listings ? `, with ${box.listings} box-office pairs still for sale` : ""}. Listings are asks; while the box office has seats, they rarely clear above it.`
      : "";
}

function renderCalendar() {
  const prices = Object.fromEntries(data.primary_prices.map((p) => [p.phase, p]));
  document.querySelectorAll("[data-phase]").forEach((node) => {
    node.querySelector("strong").textContent = cad(prices[node.dataset.phase].price_cents).replace(
      ".00",
      "",
    );
  });
  const increase = (prices.game_day.price_cents / prices.advance.price_cents - 1) * 100;
  document.querySelector(".calendar-footer span:nth-child(2) b").textContent =
    `${increase.toFixed(1)}%`;
  renderArena(prices);
  renderBuy();
  renderWatch();
  $(".section-chips").innerHTML = prices.advance.sections
    .map((section) => `<span>${esc(section)}</span>`)
    .join("");
  document.querySelector(".offer-text h3 + p").textContent =
    `Rows ${prices.advance.row_rule.replace("+", "")} and above`;
  const observed = prices.advance.observed_at.slice(0, 10),
    stamp = `${date(observed, { day: "numeric" })} ${date(observed, { month: "short" })} ${observed.slice(0, 4)}`;
  $(".snapshot small").textContent = `Source snapshot ${stamp}`;
  document.querySelector("footer span:last-child").textContent = `CAD. Source snapshot ${stamp}`;
  $(".edition").textContent = `Calgary Roughnecks, ${data.events[0].season.replace("-", "–")}`;
  $("#upcoming-count").textContent = data.events.length;

  // Rebuilding the strip resets its scroll, so keep the position and only nudge the
  // selected game into view.
  const board = $("#event-list"),
    keepScroll = board.scrollLeft;
  board.innerHTML = data.events
    .map(
      (e, i) =>
        `<button class="stub ${e.phase} ${i === selected ? "selected" : ""}" data-event="${i}" aria-pressed="${i === selected}">` +
        `<span class="stub-date"><span class="stub-month">${date(e.local_date, { month: "short" })}</span><span class="stub-day">${date(e.local_date, { day: "numeric" })}</span></span>` +
        `<span class="stub-opp">${esc(city(e.away_team))}</span>` +
        `<span class="stub-price">${e.published_base_cents == null ? "Played" : money(e.published_base_cents).replace(".00", "")}</span>` +
        `<span class="stub-phase">${PHASE_LABEL[e.phase] || ""}${e.days_to_event > 0 ? `, ${e.days_to_event} d` : ""}</span></button>`,
    )
    .join("");
  board.scrollLeft = keepScroll;
  document.querySelectorAll("[data-event]").forEach((b) =>
    b.addEventListener("click", () => {
      selected = Number(b.dataset.event);
      renderCalendar();
      const stub = document.querySelector(`[data-event="${selected}"]`);
      stub.focus({ preventScroll: true });
    }),
  );

  const e = data.events[selected];
  $("#event-date").textContent = date(e.local_date, {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  });
  $("#opponent").textContent = `vs ${e.away_team}`;
  $("#venue").textContent = `${e.venue}, ${e.local_time} Calgary time`;
  const form = e.opponent_last_season,
    meta = data.opponent_standings;
  $("#opponent-form").textContent = form
    ? `${city(e.away_team)} last season (${meta.season.replace("-", "–")}): ${form.wins}–${form.losses}, ${ordinal(form.rank)} of ${meta.teams_in_league}. ${form.postseason}.${DRAW_NOTE[e.draw] || ""} Demand context, not a price input.`
    : "";
  $("#race").textContent = data.playoff_race
    ? `Roughnecks ${data.playoff_race.season.replace("-", "–")}: ${data.playoff_race.text}`
    : "";
  $("#countdown").textContent = countdownText(e.days_to_event);
  $("#countdown").className = `countdown ${e.phase}`;
  $("#current-price").innerHTML =
    e.published_base_cents == null
      ? "Closed"
      : `C$${Math.floor(e.published_base_cents / 100)}<span>.${String(e.published_base_cents % 100).padStart(2, "0")}</span>`;
  $("#current-price").className = `big-price ${e.phase}`;
  $("#next-price").textContent =
    e.next_base_cents == null ? "No later step" : cad(e.next_base_cents);
  $("#next-date").textContent = e.next_change_date
    ? date(e.next_change_date, { weekday: "short", month: "long", day: "numeric" })
    : "Game day is the last published step";
  $("#advance-until").textContent = `Until ${date(e.game_week_monday)}`;
  $("#week-start").textContent = `From ${date(e.game_week_monday)}`;
  $("#game-day").textContent = date(e.local_date);
  document
    .querySelectorAll("[data-phase]")
    .forEach((p) => p.classList.toggle("current", p.dataset.phase === e.phase));
  $("#staircase").innerHTML = renderStaircase(e, prices);
  $("#ticket-link").href = e.ticket_url || e.source_url;
}

/* Inventory review. */
function showCase() {
  const c = practice.cases[currentCase],
    l = c.lot;
  invalidateReview();
  $("#case-list").innerHTML = practice.cases
    .map((x, i) => {
      const ev = data.events.find((e) => e.event_id === x.lot.event_id);
      return (
        `<button class="case-button ${i === currentCase ? "selected" : ""}" data-case="${i}" aria-pressed="${i === currentCase}">` +
        `<strong>${esc(x.label)}</strong><span>${esc(x.lot.lot_id)}, ${x.lot.quantity} tickets${ev ? `, vs ${esc(city(ev.away_team))}` : ""}</span></button>`
      );
    })
    .join("");
  document.querySelectorAll("[data-case]").forEach((b) =>
    b.addEventListener("click", () => {
      currentCase = Number(b.dataset.case);
      clearError();
      showCase();
    }),
  );
  const event = data.events.find((e) => e.event_id === l.event_id);
  $("#lot-id").textContent = l.lot_id;
  $("#lot-event").textContent = event ? `vs ${event.away_team}` : l.event_id;
  $("#case-note").textContent =
    c.data_kind === "observed_quotes"
      ? "Real competitor prices: these quotes are resale listings read by hand from StubHub and SeatGeek on Nov 30 and Dec 1 and logged in the market log, kept in the currency shown. The holding is a paper position bought at the real box-office price."
      : "";
  $("#lot-seat").textContent =
    `Section ${l.section}, row ${l.row}, ${l.quantity} tickets${event ? `, ${date(event.local_date, { month: "short", day: "numeric", year: "numeric" })}` : ""}`;
  $("#lot-map").innerHTML = arenaMap({
    highlight: new Set(data.primary_prices.find((p) => p.phase === "advance").sections),
    minRow: parseInt(data.primary_prices.find((p) => p.phase === "advance").row_rule, 10) || 9,
    mark: l.section,
    markRow: l.row,
    compact: true,
  });
  $("#unit-cost").value = (l.unit_cost_cents / 100).toFixed(2);
  $("#asking-price").value = (l.asking_price_cents / 100).toFixed(2);
  $("#seller-fee").value = l.seller_fee_bps / 100;
  $("#floor-margin").value = l.floor_margin_bps / 100;
  $("#decision-note").value = "";
  $("#saved-status").textContent = "";
  $("#import-status").textContent = "An import replaces the practice quotes for the selected case.";
  runReview().catch(error);
}
function inputs() {
  const c = structuredClone(practice.cases[currentCase]);
  c.lot.unit_cost_cents = Math.round(Number($("#unit-cost").value) * 100);
  c.lot.asking_price_cents = Math.round(Number($("#asking-price").value) * 100);
  c.lot.seller_fee_bps = Math.round(Number($("#seller-fee").value) * 100);
  c.lot.floor_margin_bps = Math.round(Number($("#floor-margin").value) * 100);
  return c;
}

function priceRail(r, quotes) {
  // One line: the floor, the allowed move, the market, the current ask and the suggestion.
  const W = chartWidth("#review-result"),
    narrow = W < 520,
    H = narrow ? 156 : 136,
    pad = 28,
    axisY = 64;
  const included = new Set(r.included_quote_ids);
  const comps = quotes.filter((q) => included.has(q.quote_id) && q.channel === "secondary");
  const points = [
    r.current_price_cents,
    r.lower_change_bound_cents,
    r.upper_change_bound_cents,
    ...comps.map((q) => q.price_cents),
  ];
  if (r.floor_price_cents > 1) points.push(r.floor_price_cents);
  if (r.suggested_price_cents != null) points.push(r.suggested_price_cents);
  const lo = Math.min(...points) * 0.94,
    hi = Math.max(...points) * 1.04;
  const x = (c) => pad + ((c - lo) / (hi - lo)) * (W - 2 * pad);
  let svg = `<svg viewBox="0 0 ${W} ${H}" class="rail" role="img" aria-label="Price rail: floor ${cad(r.floor_price_cents)}, current ask ${cad(r.current_price_cents)}, suggested ${cad(r.suggested_price_cents)}">`;
  if (r.floor_price_cents > lo) {
    svg += `<rect class="below-floor" x="${pad}" y="${axisY - 14}" width="${Math.max(0, x(r.floor_price_cents) - pad)}" height="28"/>`;
  }
  svg += `<rect class="band" x="${x(r.lower_change_bound_cents)}" y="${axisY - 4}" width="${x(r.upper_change_bound_cents) - x(r.lower_change_bound_cents)}" height="8" rx="4"/>`;
  svg += `<line class="rail-axis" x1="${pad}" x2="${W - pad}" y1="${axisY}" y2="${axisY}"/>`;
  if (r.floor_price_cents > lo) {
    svg += `<line class="floor-line" x1="${x(r.floor_price_cents)}" x2="${x(r.floor_price_cents)}" y1="${axisY - 20}" y2="${axisY + 20}"/>`;
  }
  const moving =
    r.suggested_price_cents != null && r.suggested_price_cents !== r.current_price_cents;
  if (moving) {
    const sx = x(r.suggested_price_cents),
      cx = x(r.current_price_cents);
    svg += `<line class="move" x1="${cx}" x2="${sx}" y1="${axisY}" y2="${axisY}"/>`;
  }
  for (const q of comps)
    svg += `<circle class="quote" cx="${x(q.price_cents)}" cy="${axisY}" r="5"><title>${esc(q.quote_id)} ${cad(q.price_cents)}</title></circle>`;
  svg += `<circle class="ask" cx="${x(r.current_price_cents)}" cy="${axisY}" r="8"/>`;
  if (moving) {
    const sx = x(r.suggested_price_cents),
      cx = x(r.current_price_cents);
    svg += `<circle class="suggest" cx="${sx}" cy="${axisY}" r="9"/>`;
  }
  // Place labels in the first row (above, below, higher) where they don't overlap.
  const labels = [];
  if (moving)
    labels.push([x(r.suggested_price_cents), `Suggest ${cad(r.suggested_price_cents)}`, "strong"]);
  labels.push([x(r.current_price_cents), `Now ${cad(r.current_price_cents)}`, ""]);
  if (r.floor_price_cents > lo)
    labels.push([x(r.floor_price_cents), `Floor ${cad(r.floor_price_cents)}`, ""]);
  const rows = [axisY - 24, axisY + 36, axisY - 44];
  const taken = rows.map(() => []);
  for (const [lx, text, cls] of labels) {
    const half = (text.length * 7.4 + 8) / 2;
    const cxl = Math.min(Math.max(lx, pad + half - 20), W - pad - half + 20);
    const row = rows.findIndex(
      (_, i) => !taken[i].some(([a, b]) => cxl - half < b && cxl + half > a),
    );
    const k = row === -1 ? 1 : row;
    taken[k].push([cxl - half, cxl + half]);
    svg += `<text class="rail-label ${cls}" x="${cxl}" y="${rows[k]}" text-anchor="middle">${text}</text>`;
  }
  svg += `<g class="rail-legend" transform="translate(${pad},${H - (narrow ? 28 : 8)})"><circle class="quote" cx="4" cy="-4" r="4"/><text x="14" y="0">Comparable quote</text><rect class="band" x="140" y="-8" width="22" height="8" rx="4"/><text x="170" y="0">Allowed move this review</text>${r.floor_price_cents > lo ? `<rect class="below-floor" x="${narrow ? 0 : 340}" y="${narrow ? 10 : -10}" width="22" height="12"/><text x="${narrow ? 30 : 370}" y="${narrow ? 20 : 0}">Below the floor</text>` : ""}</g>`;
  return svg + "</svg>";
}

/* Stress test: the real policy re-run with the market and the clock moved. */
const STRESS_LABEL = { REVIEW_FLOOR: "Escalate", COLLECT_COMPARABLES: "No comps", HOLD: "Hold" };
function hoursText(h) {
  if (h >= 48) return `${Math.round(h / 24)} days`;
  return `${Math.round(h)} hours`;
}
function stressCell(x) {
  if (x.suggested_price_cents == null)
    return {
      cls: x.action === "COLLECT_COMPARABLES" ? "none" : "escalate",
      text: STRESS_LABEL[x.action] || words(x.action),
    };
  const cls = x.below_cost
    ? "loss"
    : x.action === "RAISE"
      ? "raise"
      : x.action === "HOLD"
        ? "hold"
        : "lower";
  return { cls, text: cad(x.suggested_price_cents) };
}
function stressSentence(grid) {
  const col = grid.shifts_pct.indexOf(-20);
  if (col < 0 || grid.rows.length < 2) return "";
  const first = grid.rows[0],
    last = grid.rows[grid.rows.length - 1];
  const say = (x) =>
    x.suggested_price_cents == null
      ? x.action === "COLLECT_COMPARABLES"
        ? "has no comparables to act on"
        : `holds and escalates rather than go below its ${cad(x.floor_price_cents)} floor`
      : `${x.action === "RAISE" ? "raises" : x.action === "HOLD" ? "holds" : "cuts"} to ${cad(x.suggested_price_cents)}${x.below_cost ? ", below cost to recover cash" : ""}`;
  return `If comparable prices fall 20%: with ${hoursText(first.hours_to_event)} to go the desk ${say(first.cells[col])}; with ${hoursText(last.hours_to_event)} to go it ${say(last.cells[col])}.`;
}
function renderStress(grid) {
  const head =
    "<tr><th>Time to game</th>" +
    grid.shifts_pct
      .map(
        (s) =>
          `<th class="${s === 0 ? "now" : ""}">${s === 0 ? "Market now" : `${s > 0 ? "+" : "−"}${Math.abs(s)}%`}</th>`,
      )
      .join("") +
    "</tr>";
  const body = grid.rows
    .map(
      (row) =>
        `<tr><th scope="row">${hoursText(row.hours_to_event)}${row.hours == null ? " <span>as reviewed</span>" : ""}</th>` +
        row.cells
          .map((x) => {
            const c = stressCell(x);
            return `<td class="${c.cls} ${x.shift_pct === 0 ? "now" : ""}" title="Floor ${cad(x.floor_price_cents)} (${esc(words(x.floor_tier))})">${c.text}</td>`;
          })
          .join("") +
        "</tr>",
    )
    .join("");
  $("#stress").innerHTML =
    `<table class="stress-grid"><thead>${head}</thead><tbody>${body}</tbody></table>`;
  $("#stress-note").textContent = stressSentence(grid);
}

async function runReview() {
  clearError();
  invalidateReview();
  const version = reviewVersion;
  $("#saved-status").textContent = "";
  const c = inputs();
  const [r, grid] = await Promise.all([api("/api/review", c), api("/api/stress", c)]);
  if (version !== reviewVersion) return;
  renderStress(grid);
  currentResult = r;
  // In server-clock mode the server replaces the case time; save what was reviewed.
  reviewedInputs = { ...structuredClone(c), as_of: r.as_of };
  const reviewedAt = new Date(r.as_of).toLocaleString("en-CA", {
    timeZone: "UTC",
    dateStyle: "medium",
    timeStyle: "short",
  });
  $("#review-clock").textContent =
    r.clock === "server"
      ? `Reviewed at ${reviewedAt} UTC (server clock).`
      : `Reviewed as of ${reviewedAt} UTC, the case's fixed practice time.`;
  const blocked = !["PRICE_CHANGE", "HOLD"].includes(r.status);
  $("#review-result").className = `review-result ${blocked ? "blocked" : "ok"}`;
  $("#review-result").innerHTML =
    `<div class="result-top"><div><div class="result-status"><span class="priority ${esc(r.priority)}">${esc(words(r.priority))} priority</span> ${esc(words(r.status))}</div>` +
    `<div class="result-price">${r.suggested_price_cents == null ? "Analyst review required" : `${cad(r.suggested_price_cents)} <span class="basis">per ticket</span>`}</div></div>` +
    `<div class="result-floor"><span>${esc(FLOOR_LABELS[r.floor_tier] || "Price floor")}</span><strong>${cad(r.floor_price_cents)}</strong>${r.below_cost ? '<span class="below-cost">Below cost: loss mitigation</span>' : ""}</div></div>` +
    priceRail(r, c.quotes) +
    `<ul class="result-reasons">${[...r.reasons, ...r.warnings].map((reason) => `<li>${esc(reason)}</li>`).join("")}</ul>` +
    (r.demand_context
      ? `<p class="demand-line"><b>Demand context.</b> ${esc(r.demand_context.opponent_line)}${r.demand_context.race ? ` Roughnecks: ${esc(r.demand_context.race.text)}` : ""}${r.box_office_supply ? ` Box office: ${r.box_office_supply.pairs_left} Endzone Plus pairs left at the ${date(r.box_office_supply.checked_at_local.slice(0, 10), { month: "short" })} ${date(r.box_office_supply.checked_at_local.slice(0, 10), { day: "numeric" })} check; ${cad(r.box_office_supply.game_day_all_in_cents)} all-in on game day.` : ""} Shown for judgment; it doesn't change the price.</p>`
      : "") +
    researchLine(r);
  const included = new Set(r.included_quote_ids);
  $("#quotes").innerHTML = c.quotes.length
    ? c.quotes
        .map(
          (q) =>
            `<tr><td>${esc(q.quote_id)}</td><td>${q.data_kind === "practice_assumption" ? "Practice quote" : esc(q.source || words(q.channel))}</td><td>${esc(q.section)}, row ${esc(q.row)}, ${esc(q.quantity)} seats</td><td class="num">${q.currency && q.currency !== "CAD" ? `${esc(q.currency)} ` : ""}${money(q.price_cents)}</td><td class="${included.has(q.quote_id) ? "eligible" : "excluded"}">${included.has(q.quote_id) ? "Used" : esc(words((r.excluded_quotes.find((x) => x.quote_id === q.quote_id)?.reasons || ["Context only"]).join(", ")))}</td></tr>`,
        )
        .join("")
    : '<tr><td colspan="5">No comparable quotes yet, so there is no suggested price. Import a quote CSV to review this lot.</td></tr>';
  const context = r.primary_context;
  $("#primary-context").textContent = context.endzone_plus_eligible
    ? context.published_base_cents == null
      ? "Endzone Plus seat. Box-office pricing has closed for this game."
      : `Endzone Plus seat: the box office charges ${cad(context.published_base_cents)} (${words(context.phase).toLowerCase()} price) before fees and tax on this date. Shown for context; it is not an all-in resale comparable.`
    : "Not an Endzone Plus seat, so no published box-office price applies.";
  const breakEven = r.break_even_sale_probability;
  $("#sensitivity-basis").textContent =
    `Priced at ${cad(r.sensitivity_price_cents)}, the ${r.sensitivity_price_basis === "suggested" ? "suggested price" : "current ask (there is no compliant suggestion)"}. ` +
    (breakEven == null
      ? "A sale at this price recovers nothing."
      : Number(breakEven) > 1
        ? "The lot loses money even if every ticket sells."
        : `The lot breaks even if it sells ${(Number(breakEven) * 100).toFixed(2)}% of the time.`);
  $("#ack-label").hidden = !r.below_cost;
  $("#ack-below-cost").checked = false;
  $("#sensitivity").innerHTML =
    `<div class="sensitivity-grid">${r.sensitivity.map((x) => `<div><span>${Number(x.sale_probability) * 100}% chance it sells</span><b>${money(x.expected_proceeds_cents)}</b><span>cash recovered</span><span class="profit ${x.expected_net_profit_cents < 0 ? "loss" : ""}">${money(x.expected_net_profit_cents)} lot profit</span></div>`).join("")}</div>`;
  $("#disposition").value = blocked ? "escalate" : "accept";
  $('#disposition option[value="accept"]').disabled = blocked;
  $("#decision-form button").disabled = false;
}
$("#review-form").addEventListener("submit", (e) => {
  e.preventDefault();
  runReview().catch(error);
});
document.querySelectorAll(".fields input").forEach((input) =>
  input.addEventListener("input", () => {
    invalidateReview();
    $("#saved-status").textContent = "Inputs changed. Run the review again before saving.";
  }),
);
$("#decision-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!currentResult || !reviewedInputs) return error("Run the review before saving.");
  const version = reviewVersion;
  const button = $("#decision-form button");
  button.disabled = true;
  try {
    const payload = {
      ...structuredClone(reviewedInputs),
      note: $("#decision-note").value,
      disposition: $("#disposition").value,
      acknowledge_below_cost: $("#ack-below-cost").checked,
    };
    const result = await api("/api/decisions", payload);
    if (version === reviewVersion) {
      $("#saved-status").textContent = `Decision #${result.decision_id} saved.`;
      clearError();
    }
  } catch (err) {
    error(err);
  } finally {
    if (version === reviewVersion) button.disabled = false;
  }
});
$("#quote-file").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const target = currentCase;
  invalidateReview();
  try {
    if (file.size > 60000) throw Error("Quote CSV must be under 60 KB.");
    const result = await api("/api/import-quotes", { csv: await file.text() });
    practice.cases[target].quotes = result.quotes;
    if (currentCase === target) {
      $("#import-status").textContent =
        `${result.quotes.length} user-supplied quotes imported. The review checks each one.`;
      await runReview();
    }
  } catch (err) {
    error(err);
  } finally {
    e.target.value = "";
  }
});

/* Decision log. */
async function loadLog() {
  const entries = await api("/api/decisions");
  $("#decision-log").innerHTML = entries.length
    ? entries
        .map(
          (x) =>
            `<article class="log-entry ${esc(x.disposition)}"><header><strong>#${x.id} ${esc(x.lot_id)}</strong><span class="disposition">${esc(words(x.disposition))}</span><time>${esc(new Date(x.recorded_at).toLocaleString("en-CA", { timeZone: "UTC" }))} UTC</time></header>` +
            `<p>${esc(x.note)}</p><p class="muted">${esc(words(x.result.status))}, ${esc(FLOOR_LABELS[x.result.floor_tier] || "floor")}, suggested ${cad(x.result.suggested_price_cents)}${x.result.below_cost ? ", below cost (acknowledged)" : ""}. Policy ${esc(x.result.method)}.</p>` +
            `<div class="hash">Input SHA-256 ${esc(x.result.input_hash)}</div></article>`,
        )
        .join("")
    : '<div class="empty-state"><h3>No decisions yet</h3><p>Review a lot in the inventory tab and save a reason to start the log.</p></div>';
}

/* Attendance. */
const CAPACITY = 19289;
function renderHistory() {
  const rows = data.historical_context || [];
  if (!Array.isArray(rows) || !rows.length) return;
  const total = rows.reduce((sum, r) => sum + r.reported_attendance, 0),
    max = Math.max(...rows.map((r) => r.reported_attendance)),
    wins = rows.filter((r) => r.home_score > r.away_score).length;
  $("#history-summary").innerHTML =
    `<div><strong>${Math.round(total / rows.length).toLocaleString("en-CA")}</strong><span>Average reported attendance</span></div>` +
    `<div><strong>${Math.round((total / rows.length / CAPACITY) * 100)}%</strong><span>Of Saddledome capacity on average</span></div>` +
    `<div><strong>${max.toLocaleString("en-CA")}</strong><span>Largest crowd</span></div>` +
    `<div><strong>${wins}–${rows.length - wins}</strong><span>Home record</span></div>`;
  $("#history-chart").innerHTML = rows
    .map(
      (r) =>
        `<div class="history-row"><time>${date(r.local_date, { month: "short", day: "numeric" })}</time><span>${esc(r.away_team)}</span>` +
        `<div class="history-bar-track"><div class="history-bar" style="width:${((r.reported_attendance / CAPACITY) * 100).toFixed(1)}%"></div></div>` +
        `<b>${r.reported_attendance.toLocaleString("en-CA")}</b><span class="history-score ${r.home_score > r.away_score ? "win" : "loss"}">${r.home_score > r.away_score ? "W" : "L"} ${r.home_score}–${r.away_score}</span></div>`,
    )
    .join("");
}

/* Review date. */
["#buy-resale", "#buy-sell", "#buy-fee"].forEach((id) =>
  $(id).addEventListener("input", () => renderBuy()),
);
$("#buy-reset").addEventListener("click", () => renderBuy(true));
document.querySelectorAll("[data-map]").forEach((button) =>
  button.addEventListener("click", () => {
    mapMode = button.dataset.map;
    renderCalendar();
  }),
);
$("#as-of").addEventListener("change", async (e) => {
  const version = ++calendarVersion;
  try {
    const next = await api("/api/workbench?as_of=" + encodeURIComponent(e.target.value));
    if (version !== calendarVersion) return;
    data = next;
    renderCalendar();
    clearError();
  } catch (err) {
    if (version === calendarVersion) error(err);
  }
});

(async () => {
  try {
    [data, practice] = await Promise.all([api("/api/workbench"), api("/api/practice")]);
    renderCalendar();
    renderResearch();
    $("#case-count").textContent = practice.cases.length;
    showCase();
  } catch (err) {
    error(err);
  }
})();
