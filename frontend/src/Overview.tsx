import { lazy, Suspense } from "react";
import {
  ArrowRight,
  Bike,
  ChevronRight,
  CircleAlert,
  Dumbbell,
  Footprints,
  Moon,
} from "lucide-react";
import {
  dateKey,
  display,
  duration,
  formatDay,
  metrics,
  sections,
  t,
  type Day,
  type Metric,
  type Summary,
  type Workout,
} from "./metrics";

const Trend = lazy(() => import("./Trend"));

function MetricCard({
  metric,
  days,
  selected,
  choose,
}: {
  metric: Metric;
  days: Day[];
  selected: boolean;
  choose: () => void;
}) {
  const m = metrics[metric];
  const last = days.findLast((day) => day[metric] != null);
  const values = days
    .map((d) => d[metric])
    .filter((n): n is number => n != null);
  const min = m.line ? Math.min(...values) * 0.97 : 0;
  const span = Math.max(Math.max(...values) - min, 0.01);
  return (
    <button
      className={"metric " + m.color}
      aria-pressed={selected}
      onClick={choose}
    >
      <span className="metric-name">
        <m.icon size={19} />
        {m.name}
      </span>
      <strong>
        {display(metric, last?.[metric], false)}{" "}
        {last && <small>{m.unit}</small>}
      </strong>
      <span className="bottom">
        <small>
          {!last
            ? t("Нет данных", "No data")
            : last.date === dateKey(new Date())
              ? t("Сегодня", "Today")
              : formatDay(last.date)}
        </small>
        <span className="spark" aria-hidden="true">
          {days.map((day) => {
            const n = day[metric];
            return (
              <i
                key={day.date}
                style={{
                  height:
                    n == null ? 0 : Math.max(8, (100 * (n - min)) / span) + "%",
                }}
              />
            );
          })}
        </span>
      </span>
    </button>
  );
}

const stages: [string, string, string][] = [
  ["DEEP", t("Глубокий", "Deep"), "#5140ae"],
  ["LIGHT", t("Лёгкий", "Light"), "#9788f4"],
  ["REM", t("Быстрый", "REM"), "#55bad2"],
  ["AWAKE", t("Бодрствование", "Awake"), "#ffb58b"],
  ["ASLEEP", t("Во сне", "Asleep"), "#829ce6"],
  ["RESTLESS", t("Беспокойный", "Restless"), "#e595ba"],
];
function Sleep({ days }: { days: Day[] }) {
  const day = days.findLast((d) => d.sleep != null);
  const known = stages.filter(([key]) => day?.stages?.[key] != null);
  const total = known.reduce((n, [key]) => n + day!.stages![key], 0);
  let progress = 0;
  return (
    <article className="panel sleep">
      <div className="row">
        <h2>
          <Moon size={20} />
          {t("Фазы сна", "Sleep stages")}
        </h2>
        <small>{day && formatDay(day.date)}</small>
      </div>
      {!day ? (
        <Empty />
      ) : (
        <>
          <div className="ring">
            <svg viewBox="0 0 140 140" aria-hidden="true">
              <circle
                cx="70"
                cy="70"
                r="61"
                stroke="#f0eefb"
                strokeWidth="13"
                fill="none"
              />
              {total > 0 &&
                known.map(([key, , color]) => {
                  const length = (100 * day.stages![key]) / total;
                  const start = progress;
                  progress += length;
                  return (
                    <circle
                      key={key}
                      cx="70"
                      cy="70"
                      r="61"
                      pathLength="100"
                      fill="none"
                      strokeWidth="13"
                      stroke={color}
                      strokeDasharray={Math.max(0, length - 0.6) + " 100"}
                      strokeDashoffset={-start}
                    />
                  );
                })}
            </svg>
            <div>
              <b>{duration(day.sleep!)}</b>
              <small>{t("Во сне", "Asleep")}</small>
            </div>
          </div>
          {known.length ? (
            <div className="legend">
              {known.map(([key, name, color]) => (
                <div key={key}>
                  <i style={{ background: color }} />
                  {name}
                  <b>{duration(day.stages![key])}</b>
                </div>
              ))}
            </div>
          ) : (
            <small>{t("Разбивки по фазам нет", "No stage breakdown")}</small>
          )}
        </>
      )}
    </article>
  );
}

function Empty() {
  return (
    <div className="empty">
      {t("За этот период записей нет", "No records for this period")}
    </div>
  );
}

function Workouts({
  items,
  all,
  expand,
}: {
  items: Workout[];
  all: boolean;
  expand: () => void;
}) {
  const names: Record<string, string> = {
    WALKING: t("Ходьба", "Walking"),
    RUNNING: t("Бег", "Running"),
    BIKING: t("Велосипед", "Cycling"),
    CYCLING: t("Велосипед", "Cycling"),
    SWIMMING: t("Плавание", "Swimming"),
    WORKOUT: t("Тренировка", "Workout"),
    STRENGTH_TRAINING: t("Силовая", "Strength"),
  };
  return (
    <article className="panel workouts">
      <div className="row">
        <h2>{t("Тренировки", "Workouts")}</h2>
        {!all && items.length > 0 && (
          <button className="plain" onClick={expand}>
            {t("Все", "All")} · {items.length} <ArrowRight size={17} />
          </button>
        )}
      </div>
      {!items.length && <Empty />}
      {(all ? items : items.slice(0, 4)).map((w, i) => {
        const Icon =
          w.type === "WALKING" || w.type === "RUNNING"
            ? Footprints
            : w.type === "BIKING"
              ? Bike
              : Dumbbell;
        return (
          <div className="workout" key={i}>
            <span>
              <Icon size={20} />
            </span>
            <div>
              <b>
                {names[w.type] ?? w.type.toLowerCase().replaceAll("_", " ")}
              </b>
              <small>
                {formatDay(w.date)} · {w.time}
              </small>
            </div>
            <div>
              {w.minutes == null ? "—" : duration(w.minutes)}
              <small>{display("distance", w.distance)}</small>
            </div>
            <div>
              {display("active", w.kcal)}
              <small>{display("pulse", w.pulse)}</small>
            </div>
          </div>
        );
      })}
    </article>
  );
}

function History({ days, keys }: { days: Day[]; keys: Metric[] }) {
  return (
    <article className="panel history">
      <h2>{t("По дням", "Daily records")}</h2>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>{t("Дата", "Date")}</th>
              {keys.map((k) => (
                <th key={k}>{metrics[k].name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {days.toReversed().map((d) => (
              <tr key={d.date}>
                <td>{formatDay(d.date)}</td>
                {keys.map((k) => (
                  <td key={k}>{display(k, d[k])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );
}

function ChartPanel({ days, metric }: { days: Day[]; metric: Metric }) {
  const m = metrics[metric];
  const valid = days
    .map((d) => d[metric])
    .filter((n): n is number => n != null);
  const mean = valid.reduce((a, b) => a + b, 0) / valid.length;
  return (
    <article className={"panel chart " + m.color}>
      <div className="row">
        <h2>
          <m.icon size={21} />
          {m.name}
        </h2>
        <small>
          {formatDay(days[0].date)} – {formatDay(days.at(-1)!.date)}
        </small>
      </div>
      {valid.length ? (
        <>
          <div className="average">
            <strong>{display(metric, mean)}</strong>
            <small>
              {t("в среднем", "average")} · {valid.length}/{days.length}{" "}
              {t("дн.", "days")}
            </small>
          </div>
          <Suspense fallback={<div className="trend" />}>
            <Trend metric={metric} days={days} />
          </Suspense>
        </>
      ) : (
        <Empty />
      )}
    </article>
  );
}

export function Overview({
  data,
  section,
  metric,
  select,
  open,
}: {
  data: Summary;
  section: number;
  metric: Metric;
  select: (m: Metric) => void;
  open: (s: number) => void;
}) {
  const { days, workouts, partial } = data;
  const keys = sections[section].keys;
  const overview = section === 0;
  const showSleep = overview || section === 2;
  return (
    <>
      {!!partial.length && (
        <div className="notice" role="status">
          <CircleAlert size={18} />
          {t(
            "Часть данных недоступна. Попробуй обновить страницу.",
            "Some records are unavailable. Try refreshing.",
          )}
        </div>
      )}
      <div className="metrics">
        {keys.map((k) => (
          <MetricCard
            key={k}
            metric={k}
            days={days}
            selected={k === metric}
            choose={() => select(k)}
          />
        ))}
      </div>
      <div className={showSleep ? "pair" : "single"}>
        <ChartPanel days={days} metric={metric} />
        {showSleep && <Sleep days={days} />}
      </div>
      {overview && (
        <div className="pair">
          <Workouts items={workouts} all={false} expand={() => open(6)} />
          <article className="panel more">
            <h2>{t("Другие показатели", "More measurements")}</h2>
            {(["distance", "hrv", "weight", "oxygen", "food"] as Metric[]).map(
              (k) => {
                const last = days.findLast((d) => d[k] != null);
                const m = metrics[k];
                return (
                  <button
                    key={k}
                    className={m.color}
                    onClick={() => {
                      open(sections.findIndex((s) => s.keys.includes(k)));
                      select(k);
                    }}
                  >
                    <m.icon size={18} />
                    <span>
                      {m.name}
                      <small>{last && formatDay(last.date)}</small>
                    </span>
                    <b>{display(k, last?.[k])}</b>
                    <ChevronRight size={16} />
                  </button>
                );
              },
            )}
          </article>
        </div>
      )}
      {section === 6 && (
        <Workouts items={workouts} all expand={() => open(6)} />
      )}
      <History days={days} keys={keys} />
    </>
  );
}
