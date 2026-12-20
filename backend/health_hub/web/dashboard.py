"""Owner-only aggregate usage view. Never render account identifiers or request data."""

from datetime import date, timedelta
from html import escape
from importlib.resources import files

from .connection_pages import icon, localized_attr, localized_page, text

PERIODS = ("7", "30", "90")

STYLE = files(__package__).joinpath("admin.css").read_text(encoding="utf-8")

CHART = """
const detail = document.querySelector('.chart output');
const bars = document.querySelectorAll('.bars span');
if (detail && bars.length) {
  let selected = bars[bars.length - 1];
  const update = () => {
    detail.textContent = selected.getAttribute('aria-label');
    selected.setAttribute('data-selected', '');
  };
  update();
  for (const day of bars) {
    const select = () => {
      selected.removeAttribute('data-selected');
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


def toolbar(logout, *, stats: bool):
    links = (
        ("/admin", icon("invite", 17) + text("Приглашения", "Invitations"), not stats),
        ("/admin?view=stats", icon("chart", 17) + text("Статистика", "Statistics"), stats),
    )
    items = []
    for url, label, active in links:
        selected = ' aria-current="page"' if active else ""
        items.append(f'<a href="{url}"{selected}>{label}</a>')
    return (
        '<div class="line toolbar"><nav class="tabs">'
        + "".join(items)
        + "</nav>"
        + logout
        + "</div>"
    )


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


def metric(ru: str, en: str, value: str, *, unit="", symbol=""):
    mark = icon(symbol, 18) if symbol else ""
    return f"<div><small>{mark}{text(ru, en)}</small><b>{value}{unit}</b></div>"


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
        toolbar(logout, stats=True),
        f'<div class="line period-line"><h2>{text("Вызовы MCP", "MCP usage")}</h2><nav class="periods">{"".join(periods)}</nav></div>',
        '<div class="metrics">',
        metric("Вызовы", "Calls", number(calls), symbol="activity"),
        metric("Пользователи", "Users", number(len(report["by_user"])), symbol="invite"),
        metric("Сбои", "Failures", number(failures), symbol="alert"),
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
                "</div></section>",
                '<section class="table"><h2>'
                + text("Инструменты", "Tools")
                + "</h2><table><thead><tr>"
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
                '<section class="table"><h2>'
                + text("Причины сбоев", "Failure reasons")
                + "</h2><table>"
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
        lang,
        "Управление доступом",
        "Manage access",
        "".join(body),
        script=CHART,
        style=STYLE,
        layout="admin",
    )
