"""Owner-only aggregate usage view. Never render account identifiers or request data."""

from datetime import date, timedelta
from html import escape

from .connection_pages import localized_attr, localized_page, text

PERIODS = ("7", "30", "90")

STYLE = """
.tabs,.periods{display:flex;align-items:center;gap:4px;flex-wrap:wrap}
.tabs{margin:18px 0 24px;border-bottom:1px solid var(--border);gap:22px}
.tabs a,.periods a{text-decoration:none;font-size:15px;font-weight:550;color:var(--muted)}
.tabs a{padding:0 2px 10px;border-bottom:3px solid transparent}
.tabs a[aria-current]{color:var(--accent);border-color:var(--accent)}
.periods{padding:4px;background:var(--surface-muted);border-radius:22px}
.periods a{padding:6px 12px;border-radius:20px;font-size:14px}
.periods a[aria-current]{background:var(--surface);color:var(--accent);box-shadow:0 1px 3px #24283220}
.metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:16px 0}
.metrics div{background:var(--blue-soft);padding:15px 18px;border-radius:20px}
.metrics div:nth-child(2){background:var(--lavender-soft)}.metrics div:nth-child(3){background:var(--peach-soft)}
.metrics b{font:600 30px/1.3 system-ui;letter-spacing:-.03em}.metrics small{color:var(--ink)}
.chart{margin-bottom:20px}.chart h2{margin:0;font-size:18px}
.bars{display:flex;align-items:stretch;gap:clamp(1px,0.2vw,3px);height:132px;margin:18px 0 5px;border-bottom:1px solid var(--border)}
.bars > span{flex:1;min-width:0;display:flex;align-items:end;justify-content:center;cursor:pointer}
.bars i{display:block;width:min(100%,36px);border-radius:8px 8px 0 0;background:#899ddb}
.bars > span:hover i,.bars > span:focus i{background:var(--focus)}
.chart output{font-size:14px;min-height:22px;color:var(--muted);display:block;margin:10px 0 0}
.totals{border-top:1px solid var(--border);padding-top:14px;margin-top:12px}
.totals b{font-size:18px}.totals small{font-size:13px}
.table{padding:6px 16px;overflow:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{text-align:right;font-size:14px;padding:12px 6px;white-space:nowrap}th{font-weight:550;color:var(--muted)}
tr+tr,tbody tr{border-top:1px solid var(--border)}td:first-child,th:first-child{text-align:left}
td code{white-space:normal}td:first-child{white-space:normal;overflow-wrap:anywhere}
@media(max-width:520px){.metrics div{padding:12px 9px}.metrics small{font-size:12px}
.metrics{gap:6px}.metrics b{font-size:24px}.table{padding:5px 8px}td,th{padding:11px 4px;font-size:12px}td code{font-size:12px}
.totals{display:grid;grid-template-columns:1fr 1fr}.chart h2{font-size:16px}}
"""

CHART = """
const detail = document.querySelector('.chart output');
const bars = document.querySelectorAll('.bars span');
if (detail && bars.length) {
  let selected = bars[bars.length - 1];
  const update = () => { detail.textContent = selected.getAttribute('aria-label'); };
  for (const day of bars) {
    const select = () => {
      selected = day;
      update();
    };
    day.addEventListener('focus', select);
    day.addEventListener('pointerenter', select);
    day.addEventListener('click', select);
  }
  document.addEventListener('site-language-change', update);
}
"""


def tabs(*, stats: bool):
    links = (
        ("/admin", text("Приглашения", "Invitations"), not stats),
        ("/admin?view=stats", text("Статистика", "Statistics"), stats),
    )
    items = []
    for url, label, active in links:
        selected = ' aria-current="page"' if active else ""
        items.append(f'<a href="{url}"{selected}>{label}</a>')
    return '<nav class="tabs">' + "".join(items) + "</nav>"


def number(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def chart(report, lang):
    first = date.fromisoformat(report["since"])
    daily = {r["day"]: r for r in report["by_day"]}
    maximum = max((r["calls"] for r in daily.values()), default=0)
    bars = []
    for index in range(report["days"]):
        day = first + timedelta(days=index)
        row = daily.get(day.isoformat(), {})
        calls = row.get("calls", 0)
        users = row.get("active_users", 0)
        height = max(1.5, 100 * calls / maximum) if calls else 0
        ru = f"{day:%d.%m} · Вызовы {number(calls)} · Пользователи {number(users)}"
        en = f"{day:%Y-%m-%d} · Calls {number(calls)} · Users {number(users)}"
        label = localized_attr("aria-label", lang, ru, en)
        bars.append(
            f'<span tabindex="0" role="img" {label}><i style="height:{height:.2f}%"></i></span>'
        )
    return (
        '<div class="line"><h2>'
        + text("Вызовы по дням", "Daily calls")
        + "</h2><small>"
        + text("Пик за день", "Daily peak")
        + f" · {number(maximum)}</small></div>"
        + f'<div class="bars">{"".join(bars)}</div><div class="line"><small>'
        + text(f"{first:%d.%m}", f"{first:%Y-%m-%d}")
        + "</small><small>"
        + text("Сегодня · UTC", "Today · UTC")
        + "</small></div>"
        + f"<output>{text(ru, en)}</output>"
    )


def metric(ru: str, en: str, value: str, *, unit=""):
    return f"<div><small>{text(ru, en)}</small><b>{value}{unit}</b></div>"


def stats_page(lang, report, logout):
    tools = report["by_tool"]
    calls = sum(r["calls"] for r in tools)
    failures = sum(r["errors"] for r in tools)
    latency = sum(r["avg_ms"] * r["calls"] for r in tools)
    periods = []
    for value in PERIODS:
        selected = ' aria-current="true"' if int(value) == report["days"] else ""
        label = text(f"{value} дней", f"{value} days")
        periods.append(f'<a href="/admin?view=stats&amp;days={value}"{selected}>{label}</a>')
    body = [
        tabs(stats=True),
        f'<div class="line"><nav class="periods">{"".join(periods)}</nav>{logout}</div>',
        '<div class="metrics">',
        metric("Вызовы", "Calls", number(calls)),
        metric("Пользователи", "Users", number(len(report["by_user"]))),
        metric("Сбои", "Failures", number(failures)),
        "</div>",
    ]
    if calls:
        columns = (
            ("Название", "Name"),
            ("Вызовы", "Calls"),
            ("Сбои", "Failures"),
            ("Ср. мс", "Avg. ms"),
        )
        body.extend(
            [
                '<section class="chart">',
                chart(report, lang),
                '<div class="line totals">',
                metric(
                    "Запросы к Google",
                    "Google requests",
                    number(sum(t["google_requests"] for t in tools)),
                ),
                metric(
                    "Попадания в кэш", "Cache hits", number(sum(t["cache_hits"] for t in tools))
                ),
                metric(
                    "Среднее время",
                    "Average latency",
                    number(round(latency / calls)),
                    unit=text(" мс", " ms"),
                ),
                "</div></section><h2>" + text("Инструменты", "Tools") + "</h2>",
                '<section class="table"><table><thead><tr>'
                + "".join(f"<th>{text(ru, en)}</th>" for ru, en in columns)
                + "</tr></thead><tbody>",
            ]
        )
        for row in tools:
            body.append(
                f"<tr><td><code>{escape(row['tool'])}</code></td><td>{number(row['calls'])}</td>"
                f"<td>{number(row['errors'])}</td><td>{number(round(row['avg_ms']))}</td></tr>"
            )
        body.append("</tbody></table></section>")
        if report["errors"]:
            body.append(
                "<h2>"
                + text("Причины сбоев", "Failure reasons")
                + '</h2><section class="table"><table>'
            )
            for row in report["errors"]:
                body.append(
                    f"<tr><td><code>{escape(row['error_code'])}</code></td><td>{number(row['count'])}</td></tr>"
                )
            body.append("</table></section>")
        body.append(
            "<small>"
            + text(
                "Сбои включают ошибки, отмены и частичные ответы. Входы и скачивания файлов не учитываются.",
                "Failures include errors, cancellations and partial results. The counts cover tool calls only.",
            )
            + "</small>"
        )
    else:
        body.append(
            "<section>"
            + text(
                "За этот период инструменты ещё не вызывали.",
                "There are no tool calls in this period.",
            )
            + "</section>"
        )
    return localized_page(
        lang, "Статистика", "Statistics", "".join(body), script=CHART, style=STYLE
    )
