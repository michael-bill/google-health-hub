"""Owner-only aggregate usage view. Never render account identifiers or request data."""

from datetime import date, timedelta
from html import escape

from .pages import page

PERIODS = {"7": "7 дней", "30": "30 дней", "90": "90 дней"}

STYLE = """
.tabs,.periods{display:flex;align-items:center;gap:4px;flex-wrap:wrap}
.tabs{margin:18px 0 24px;border-bottom:1px solid #cfe0da;gap:22px}
.tabs a,.periods a{text-decoration:none;font-size:15px;font-weight:550;color:#43625a}
.tabs a{padding:0 2px 10px;border-bottom:3px solid transparent}
.tabs a[aria-current]{color:#006b5d;border-color:#006b5d}
.periods{padding:4px;background:#e1eeea;border-radius:22px}
.periods a{padding:6px 12px;border-radius:20px;font-size:14px}
.periods a[aria-current]{background:white;color:#005747;box-shadow:0 1px 3px #18352d22}
.metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:16px 0}
.metrics div{background:#d9f3e7;padding:15px 18px;border-radius:20px}
.metrics div:nth-child(2){background:#dfeafa}.metrics div:nth-child(3){background:#ece6fa}
.metrics b{font:600 30px/1.3 system-ui;letter-spacing:-.03em}.metrics small{color:#314643}
.chart{margin-bottom:20px}.chart h2{margin:0;font-size:18px}
.bars{display:flex;align-items:stretch;gap:clamp(1px,0.2vw,3px);height:132px;margin:18px 0 5px;border-bottom:1px solid #cbdcd7}
.bars span{flex:1;min-width:0;display:flex;align-items:end;justify-content:center;cursor:pointer}
.bars i{display:block;width:min(100%,36px);border-radius:8px 8px 0 0;background:#54ad97}
.bars span:hover i,.bars span:focus i{background:#006b5d}
.chart output{font-size:14px;min-height:22px;color:#245c4b;display:block;margin:10px 0 0}
.totals{border-top:1px solid #e1e9e5;padding-top:14px;margin-top:12px}
.totals b{font-size:18px}.totals small{font-size:13px}
.table{padding:6px 16px;overflow:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{text-align:right;font-size:14px;padding:12px 6px;white-space:nowrap}th{font-weight:550;color:#506965}
tr+tr,tbody tr{border-top:1px solid #e6efeb}td:first-child,th:first-child{text-align:left}
td code{white-space:normal}td:first-child{white-space:normal;overflow-wrap:anywhere}
@media(max-width:520px){.metrics div{padding:12px 9px}.metrics small{font-size:12px}
.metrics{gap:6px}.metrics b{font-size:24px}.table{padding:5px 8px}td,th{padding:11px 4px;font-size:12px}td code{font-size:12px}
.totals{display:grid;grid-template-columns:1fr 1fr}.chart h2{font-size:16px}}
"""

CHART = """
const detail = document.querySelector('.chart output');
for (const day of document.querySelectorAll('.bars span')) {
  const show = () => { detail.textContent = day.getAttribute('aria-label'); };
  day.addEventListener('focus', show);
  day.addEventListener('pointerenter', show);
  day.addEventListener('click', show);
}
"""


def tabs(*, stats: bool):
    links = (("/admin", "Приглашения", not stats), ("/admin?view=stats", "Статистика", stats))
    items = []
    for url, label, active in links:
        selected = ' aria-current="page"' if active else ""
        items.append(f'<a href="{url}"{selected}>{label}</a>')
    return '<nav class="tabs">' + "".join(items) + "</nav>"


def number(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def chart(report):
    count = report["days"]
    first = date.fromisoformat(report["since"])
    daily = {r["day"]: r for r in report["by_day"]}
    maximum = max((r["calls"] for r in daily.values()), default=0)
    bars = []
    for index in range(count):
        day = first + timedelta(days=index)
        row = daily.get(day.isoformat(), {})
        calls = row.get("calls", 0)
        height = max(1.5, 100 * calls / maximum) if calls else 0
        label = f"{day:%d.%m} · Вызовы {number(calls)} · Пользователи {row.get('active_users', 0)}"
        bars.append(
            f'<span tabindex="0" role="img" aria-label="{label}"><i style="height:{height:.2f}%"></i></span>'
        )
    return (
        '<div class="line"><h2>Вызовы по дням</h2>'
        f"<small>Пик за день · {number(maximum)}</small></div>"
        f'<div class="bars">{"".join(bars)}</div>'
        f'<div class="line"><small>{first:%d.%m}</small><small>Сегодня · UTC</small></div>'
        f"<output>{label}</output>"
    )


def stats_page(report, logout):
    tools = report["by_tool"]
    calls = sum(r["calls"] for r in tools)
    failures = sum(r["errors"] for r in tools)
    latency = sum(r["avg_ms"] * r["calls"] for r in tools)
    periods = []
    for value, label in PERIODS.items():
        current = ' aria-current="true"' if int(value) == report["days"] else ""
        periods.append(f'<a href="/admin?view=stats&amp;days={value}"{current}>{label}</a>')
    body = [
        tabs(stats=True),
        f'<div class="line"><nav class="periods">{"".join(periods)}</nav>{logout}</div>',
        '<div class="metrics">',
        f"<div><small>Вызовы</small><b>{number(calls)}</b></div>",
        f"<div><small>Пользователи</small><b>{number(len(report['by_user']))}</b></div>",
        f"<div><small>Сбои</small><b>{number(failures)}</b></div></div>",
    ]
    if calls:
        body.extend(
            [
                '<section class="chart">',
                chart(report),
                '<div class="line totals">',
                f"<div><small>Запросы к Google</small><b>{number(sum(t['google_requests'] for t in tools))}</b></div>",
                f"<div><small>Попадания в кэш</small><b>{number(sum(t['cache_hits'] for t in tools))}</b></div>",
                f"<div><small>Среднее время</small><b>{number(round(latency / calls))} мс</b></div>",
                "</div></section><h2>Инструменты</h2>",
                '<section class="table"><table><thead><tr><th>Название</th><th>Вызовы</th>'
                "<th>Сбои</th><th>Ср. мс</th></tr></thead><tbody>",
            ]
        )
        for row in tools:
            body.append(
                f"<tr><td><code>{escape(row['tool'])}</code></td><td>{number(row['calls'])}</td>"
                f"<td>{number(row['errors'])}</td><td>{number(round(row['avg_ms']))}</td></tr>"
            )
        body.append("</tbody></table></section>")
        if report["errors"]:
            body.append('<h2>Причины сбоев</h2><section class="table"><table>')
            for row in report["errors"]:
                body.append(
                    f"<tr><td><code>{escape(row['error_code'])}</code></td><td>{number(row['count'])}</td></tr>"
                )
            body.append("</table></section>")
        body.append(
            "<small>Сбои включают ошибки, отмены и частичные ответы. Входы и скачивания файлов не учитываются.</small>"
        )
    else:
        body.append("<section>За этот период инструменты ещё не вызывали.</section>")
    return page("Статистика", "".join(body), script=CHART, lang="ru", style=STYLE)
