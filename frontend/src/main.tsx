import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Languages,
  LogOut,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import {
  dateKey,
  formatDay,
  ru,
  sections,
  t,
  type Metric,
  type Summary,
} from "./metrics";
import { Overview } from "./Overview";
import "./style.css";

const client = new QueryClient();
document.documentElement.lang = t("ru", "en");
document.title = "Google Health Hub";
window.addEventListener("pageshow", (event) => {
  if (event.persisted) location.reload();
});

function Logo() {
  return (
    <div className="brand">
      <span>
        <Activity size={25} strokeWidth={2.5} />
      </span>
      <div>
        Google Health <b>Hub</b>
      </div>
    </div>
  );
}

function Language() {
  return (
    <button
      className="plain"
      onClick={() => {
        localStorage.setItem("health-hub-language", ru ? "en" : "ru");
        location.reload();
      }}
    >
      <Languages size={18} />
      {t("English", "Русский")}
    </button>
  );
}

function Login() {
  return (
    <main className="login">
      <article>
        <Logo />
        <div className="orbit" aria-hidden="true">
          <svg viewBox="0 0 220 220">
            {[91, 71, 51].map((r, i) => (
              <circle
                key={r}
                cx="110"
                cy="110"
                r={r}
                fill="none"
                pathLength="100"
                stroke={["#426ce5", "#9283ea", "#41ad95"][i]}
                strokeWidth="14"
                strokeLinecap="round"
                strokeDasharray={["78 22", "68 32", "56 44"][i]}
                transform={
                  [
                    "rotate(-115 110 110)",
                    "rotate(65 110 110)",
                    "rotate(-70 110 110)",
                  ][i]
                }
              />
            ))}
          </svg>
          <Activity size={42} />
        </div>
        <h1>{t("Твои показатели", "Your health dashboard")}</h1>
        <p>
          {t(
            "Сон, пульс, активность и питание за день, неделю или месяц.",
            "Explore sleep, heart rate, activity and nutrition by day, week or month.",
          )}
        </p>
        <form method="post" action={"/app/login?lang=" + t("ru", "en")}>
          <button className="primary">
            {t("Войти через Google", "Sign in with Google")}
            <ArrowRight size={19} />
          </button>
        </form>
        <small>
          <ShieldCheck size={19} />
          {t(
            "Используй аккаунт, уже подключённый к этому MCP-серверу. Кабинет работает только на чтение.",
            "Use the account linked to this MCP server. The dashboard is read-only.",
          )}
        </small>
        <footer>
          <a href="/">{t("Подключение MCP", "MCP setup")}</a>
          <Language />
        </footer>
      </article>
    </main>
  );
}

function App() {
  const [section, setSection] = useState(0);
  const [metric, setMetric] = useState<Metric>("steps");
  const [date, setDate] = useState(() => dateKey(new Date()));
  const [days, setDays] = useState(7);
  const today = dateKey(new Date());
  const query = useQuery<Summary | null>({
    queryKey: ["overview", date, days],
    queryFn: async ({ signal }) => {
      if (import.meta.env.DEV) return (await import("./demo")).demo(date, days);
      const response = await fetch(
        "/api/v1/summary?date=" + date + "&days=" + days,
        { signal, cache: "no-store", headers: { "X-Health-Hub": "web" } },
      );
      if (response.status === 401) return null;
      if (!response.ok) throw Error();
      const data = await response.json();
      if (!Array.isArray(data.days) || data.days.length !== days) throw Error();
      return data;
    },
    retry: false,
    staleTime: 30000,
    gcTime: 0,
    refetchOnWindowFocus: "always",
  });
  useEffect(() => {
    if (new URLSearchParams(location.search).has("signed-out")) {
      history.replaceState(null, "", "/app/");
      const notify = new BroadcastChannel("health-hub-session");
      notify.postMessage("logout");
      notify.close();
    }
    const onLogout = () => {
      client.clear();
      location.replace("/app/");
    };
    const channel = new BroadcastChannel("health-hub-session");
    channel.onmessage = onLogout;
    return () => channel.close();
  }, []);

  const open = (i: number) => {
    setSection(i);
    setMetric(sections[i].keys[0]);
    window.scrollTo(0, 0);
  };
  const shift = (by: number) => {
    const d = new Date(date + "T12:00:00");
    d.setDate(d.getDate() + by);
    setDate(dateKey(d) > today ? today : dateKey(d));
  };
  if (query.data === null) return <Login />;
  return (
    <div className="layout">
      <aside>
        <Logo />
        <nav>
          {sections.map(({ name, icon: Icon }, i) => (
            <button
              key={name}
              aria-current={section === i ? "page" : undefined}
              onClick={() => open(i)}
            >
              <Icon size={20} />
              {name}
            </button>
          ))}
        </nav>
        <div className="tools">
          <Language />
          {!import.meta.env.DEV && (
            <form action="/app/logout" method="post">
              <button className="plain">
                <LogOut size={18} />
                {t("Выйти", "Sign out")}
              </button>
            </form>
          )}
        </div>
      </aside>
      <main>
        <header>
          <div className="date">
            <button
              onClick={() => shift(-1)}
              aria-label={t("Предыдущий день", "Previous day")}
            >
              <ChevronLeft size={18} />
            </button>
            <label>
              <CalendarDays size={17} />
              {formatDay(date, {
                day: "numeric",
                month: "long",
                year: "numeric",
              })}
              <input
                type="date"
                value={date}
                max={today}
                aria-label={t("Дата", "Date")}
                onChange={(e) => {
                  if (e.target.value && e.target.validity.valid)
                    setDate(e.target.value);
                }}
              />
            </label>
            <button
              onClick={() => shift(1)}
              disabled={date >= today}
              aria-label={t("Следующий день", "Next day")}
            >
              <ChevronRight size={18} />
            </button>
          </div>
          {date !== today && (
            <button className="plain today" onClick={() => setDate(today)}>
              {t("Сегодня", "Today")}
            </button>
          )}
          <button
            className="plain refresh"
            disabled={query.isFetching}
            onClick={() => query.refetch()}
            aria-label={t("Обновить", "Refresh")}
          >
            <RefreshCw size={17} className={query.isFetching ? "spin" : ""} />
            <span>
              {query.isFetching
                ? t("Загрузка…", "Loading…")
                : t("Обновить", "Refresh")}
            </span>
          </button>
        </header>
        <div className="row title">
          <h1>{sections[section].name}</h1>
          <div className="period">
            {[7, 14, 30].map((n) => (
              <button
                key={n}
                aria-pressed={days === n}
                onClick={() => setDays(n)}
              >
                {n} {t("дней", "days")}
              </button>
            ))}
          </div>
        </div>
        {import.meta.env.DEV && (
          <div className="notice">
            {t("Демо · вымышленные данные", "Demo · synthetic data")}
          </div>
        )}
        {query.isError ? (
          <div className="panel empty" role="alert">
            {t(
              "Не удалось получить данные Google Health.",
              "Could not load Google Health data.",
            )}
            <button className="primary" onClick={() => query.refetch()}>
              {t("Повторить", "Retry")}
            </button>
          </div>
        ) : query.data ? (
          <Overview
            section={section}
            metric={metric}
            data={query.data}
            select={setMetric}
            open={open}
          />
        ) : (
          <div className="panel empty" role="status">
            <RefreshCw className="spin" />
            {t("Загружаю показатели…", "Loading measurements…")}
          </div>
        )}
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <App />
  </QueryClientProvider>,
);
