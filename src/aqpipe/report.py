"""A self-contained HTML report built from the marts (hand-drawn SVG, no JS, no CDN)."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from html import escape

from aqpipe.config import CITIES, POLLUTANTS
from aqpipe.db import Database
from aqpipe.quality import Check

CITY_NAMES = {c.slug: c.name for c in CITIES}
PALETTE = ["#3157d5", "#d9480f", "#2b8a3e", "#ae3ec9", "#e8590c", "#1098ad", "#c2255c", "#5c940d"]


def _fmt(value: float | None, digits: int = 1) -> str:
    return "–" if value is None else f"{value:.{digits}f}".replace(".", ",")


def _nice_step(raw: float) -> float:
    """Round a tick step up to 1, 2, 2.5 or 5 times a power of ten."""
    magnitude = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    return next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)


def line_chart(series: dict[str, list[tuple[str, float]]], guideline: float, unit: str) -> str:
    """One line per city over time, with the guideline as a dashed red line."""
    width, height = 760, 320
    left, right, top, bottom = 48, 150, 16, 36
    dates = sorted({d for points in series.values() for d, _ in points})
    if not dates:
        return "<p>Pas de données.</p>"
    highest = max([guideline, *(v for pts in series.values() for _, v in pts)])
    step = _nice_step(highest / 5)
    ticks = math.ceil(highest / step)
    y_max = step * ticks * 1.05  # a little room above the top tick
    plot_w, plot_h = width - left - right, height - top - bottom

    def x(day: str) -> float:
        return left + (dates.index(day) / max(len(dates) - 1, 1)) * plot_w

    def y(value: float) -> float:
        return top + plot_h - (value / y_max) * plot_h

    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Évolution journalière">']
    for i in range(ticks + 1):  # horizontal grid on round values
        value = step * i
        parts.append(
            f'<line x1="{left}" x2="{left + plot_w}" y1="{y(value):.1f}" y2="{y(value):.1f}" '
            'stroke="#e5e7eb"/>'
            f'<text x="{left - 6}" y="{y(value) + 4:.1f}" text-anchor="end" '
            f'class="axis">{value:.0f}</text>'
        )
    for day in (dates[0], dates[len(dates) // 2], dates[-1]):
        parts.append(
            f'<text x="{x(day):.1f}" y="{height - 12}" text-anchor="middle" '
            f'class="axis">{day[8:10]}/{day[5:7]}</text>'
        )
    parts.append(
        f'<line x1="{left}" x2="{left + plot_w}" y1="{y(guideline):.1f}" '
        f'y2="{y(guideline):.1f}" stroke="#c92a2a" stroke-dasharray="6 4"/>'
        f'<text x="{left + 6}" y="{y(guideline) - 6:.1f}" '
        f'class="guide">Valeur guide OMS : {_fmt(guideline, 0)} {unit}</text>'
    )
    for i, (city, points) in enumerate(sorted(series.items())):
        color = PALETTE[i % len(PALETTE)]
        coords = " ".join(f"{x(d):.1f},{y(v):.1f}" for d, v in points)
        parts.append(
            f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2"/>'
            f'<text x="{left + plot_w + 10}" y="{top + 14 + i * 18}" fill="{color}" '
            f'class="legend">— {escape(CITY_NAMES.get(city, city))}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def build_report(db: Database, checks: list[Check]) -> str:
    summary = db.query(
        "SELECT city, mean_pm2_5, pollutant_days_above, pm2_5_rank FROM mart_city_summary "
        "ORDER BY pm2_5_rank"
    )
    exceedances = {
        (city, pollutant): (days_above, days)
        for city, pollutant, days_above, days in db.query(
            "SELECT city, pollutant, days_above, days FROM mart_exceedances"
        )
    }
    pm25: dict[str, list[tuple[str, float]]] = {}
    for city, day, value in db.query(
        "SELECT city, measured_date, daily_value FROM mart_daily "
        "WHERE pollutant = 'pm2_5' AND hours >= 20 ORDER BY measured_date"
    ):
        pm25.setdefault(city, []).append((day, value))
    first, last, rows = db.query(
        "SELECT MIN(measured_date), MAX(measured_date), COUNT(*) FROM stg_air_quality"
    )[0]

    header = "".join(f"<th>Jours &gt; OMS {p.label}</th>" for p in POLLUTANTS)
    table_rows = []
    for city, mean_pm25, _, rank in summary:
        cells = "".join(
            "<td>{}/{}</td>".format(*exceedances.get((city, p.code), (0, 0))) for p in POLLUTANTS
        )
        table_rows.append(
            f"<tr><td>{rank}</td><th>{escape(CITY_NAMES.get(city, city))}</th>"
            f"<td>{_fmt(mean_pm25)}</td>{cells}</tr>"
        )
    check_rows = "".join(
        f'<tr class="{c.status}"><td>{escape(c.name)}</td><td>{c.status}</td>'
        f"<td>{escape(c.detail)}</td></tr>"
        for c in checks
    )
    generated = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")
    guideline_pm25 = next(p.guideline for p in POLLUTANTS if p.code == "pm2_5")

    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Qualité de l'air — 8 grandes villes françaises</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 860px; margin: 32px auto; padding: 0 16px;
       color: #1b2130; }}
h1 {{ font-size: 1.5rem; }} .muted {{ color: #667085; }}
table {{ border-collapse: collapse; width: 100%; margin: 12px 0 28px; font-size: .92rem; }}
th, td {{ padding: 6px 8px; border-bottom: 1px solid #e5e7eb; text-align: left; }}
thead th {{ background: #f6f7fb; }}
svg {{ width: 100%; height: auto; }} .axis {{ font-size: 11px; fill: #667085; }}
.legend {{ font-size: 12px; }}
.guide {{ font-size: 11px; fill: #c92a2a; paint-order: stroke; stroke: #fff; stroke-width: 3px; }}
tr.fail td {{ color: #c92a2a; }} tr.warn td {{ color: #b35c00; }}
</style></head><body>
<h1>Qualité de l'air dans 8 grandes villes françaises</h1>
<p class="muted">Du {first} au {last} · {rows} mesures horaires · généré le {generated}</p>

<h2>Particules fines PM2.5, moyenne journalière (µg/m³)</h2>
{line_chart(pm25, guideline_pm25, "µg/m³")}

<h2>Classement des villes</h2>
<p class="muted">Rang selon la moyenne de PM2.5. « x/y » = jours au-dessus de la valeur guide
de l'OMS (2021) sur y jours complets.</p>
<table><thead><tr><th>Rang</th><th>Ville</th><th>PM2.5 moyen</th>{header}</tr></thead>
<tbody>{"".join(table_rows)}</tbody></table>

<h2>Contrôles qualité des données</h2>
<table><thead><tr><th>Contrôle</th><th>Statut</th><th>Détail</th></tr></thead>
<tbody>{check_rows}</tbody></table>

<p class="muted">Données : <a href="https://open-meteo.com/">Open-Meteo</a> (CC BY 4.0), à partir
des modèles du service européen CAMS. Ce sont des estimations de modèle, pas des mesures de
stations. Valeurs guides : OMS 2021.</p>
</body></html>
"""
