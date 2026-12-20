import {
  Activity,
  Apple,
  BedDouble,
  Bike,
  BicepsFlexed,
  ChartNoAxesColumn,
  Droplets,
  Flame,
  Footprints,
  Gauge,
  HeartPulse,
  LayoutGrid,
  Moon,
  Scale,
  Timer,
  Utensils,
  Wind,
  Route,
  Thermometer,
  Weight,
  Wheat,
  GlassWater,
  Dumbbell,
} from "lucide-react";

function preferredLanguage() {
  const match = document.cookie.match(
    /(?:^|; *)__Host-health-language=(ru|en)(?:;|$)/,
  );
  if (match) return match[1];
  try {
    const saved = localStorage.getItem("health-hub-language");
    if (saved === "ru" || saved === "en") return saved;
  } catch {
    // Browsers can disable local storage.
  }
  return (
    (navigator.languages || [navigator.language])
      .map((language) => language.split("-")[0].toLowerCase())
      .find((language) => language === "ru" || language === "en") ?? "en"
  );
}

export const ru = preferredLanguage() === "ru";
export function changeLanguage() {
  const language = ru ? "en" : "ru";
  document.cookie =
    "__Host-health-language=" +
    language +
    "; Path=/; Max-Age=31536000; SameSite=Lax; Secure";
  try {
    localStorage.setItem("health-hub-language", language);
  } catch {
    // The preference cookie also covers the server-rendered pages.
  }
  location.reload();
}

export const t = (russian: string, english: string) => (ru ? russian : english);
export const locale = t("ru-RU", "en-GB");
export const dateKey = (date: Date) => {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
};
export const formatDay = (
  day: string,
  options: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" },
) => new Date(day + "T12:00:00").toLocaleDateString(locale, options);
export const formatNumber = (n: number, precision = 0) =>
  n.toLocaleString(locale, { maximumFractionDigits: precision });
export const duration = (n: number) => {
  const minutes = Math.round(n);
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return (h ? h + t(" ч ", " h ") : "") + m + t(" мин", " min");
};

type Color = "sky" | "iris" | "berry" | "mint" | "amber";
const metric = (
  name: string,
  unit: string,
  icon: typeof Activity,
  color: Color,
  digits = 0,
  line = false,
) => ({ name, unit, icon, color, digits, line });
const kcal = t("ккал", "kcal");
const grams = t("г", "g");
export const metrics = {
  steps: metric(t("Шаги", "Steps"), "", Footprints, "sky"),
  sleep: metric(t("Сон", "Sleep"), "", Moon, "iris"),
  pulse: metric(
    t("Пульс в покое", "Resting HR"),
    t("уд/мин", "bpm"),
    HeartPulse,
    "berry",
    0,
    true,
  ),
  active: metric(t("Активные калории", "Active energy"), kcal, Flame, "amber"),
  distance: metric(
    t("Расстояние", "Distance"),
    t("км", "km"),
    Route,
    "mint",
    2,
  ),
  burned: metric(t("Расход энергии", "Total energy"), kcal, Flame, "amber"),
  zone: metric(
    t("В активных зонах", "Active zone"),
    t("мин", "min"),
    Timer,
    "iris",
  ),
  hrv: metric(
    t("Вариабельность пульса", "HRV"),
    t("мс", "ms"),
    Activity,
    "mint",
    1,
    true,
  ),
  oxygen: metric(
    t("Кислород в крови", "Blood oxygen"),
    "%",
    Droplets,
    "sky",
    1,
    true,
  ),
  respiration: metric(
    t("Частота дыхания", "Respiration"),
    t("вдохов/мин", "br/min"),
    Wind,
    "iris",
    1,
    true,
  ),
  temperature: metric(
    t("Температура кожи", "Skin temperature"),
    "°C",
    Thermometer,
    "amber",
    1,
    true,
  ),
  weight: metric(t("Вес", "Weight"), t("кг", "kg"), Scale, "sky", 1, true),
  bodyFat: metric(t("Доля жира", "Body fat"), "%", Gauge, "iris", 1, true),
  food: metric(t("Калорийность", "Intake"), kcal, Apple, "mint"),
  protein: metric(t("Белки", "Protein"), grams, BicepsFlexed, "sky", 1),
  fat: metric(t("Жиры", "Fat"), grams, Droplets, "amber", 1),
  carbs: metric(t("Углеводы", "Carbs"), grams, Wheat, "iris", 1),
  water: metric(t("Вода", "Water"), t("мл", "ml"), GlassWater, "sky"),
  training: metric(t("Время тренировок", "Workout time"), "", Timer, "mint"),
  sessions: metric(t("Тренировки", "Workouts"), "", Dumbbell, "sky"),
};
export type Metric = keyof typeof metrics;
export type Day = Partial<Record<Metric, number | null>> & {
  date: string;
  stages?: Record<string, number>;
};
export type Workout = {
  date: string;
  time: string;
  type: string;
  minutes: number | null;
  distance: number | null;
  kcal: number | null;
  pulse: number | null;
};
export type Summary = { days: Day[]; workouts: Workout[]; partial: string[] };
export function display(
  key: Metric,
  n: number | null | undefined,
  units = true,
) {
  if (n == null) return "—";
  if (key === "sleep" || key === "training") return duration(n);
  const m = metrics[key];
  return formatNumber(n, m.digits) + (units && m.unit ? " " + m.unit : "");
}
export const sections: {
  name: string;
  icon: typeof Activity;
  keys: Metric[];
}[] = [
  {
    name: t("Обзор", "Overview"),
    icon: LayoutGrid,
    keys: ["steps", "sleep", "pulse", "active"],
  },
  {
    name: t("Активность", "Activity"),
    icon: ChartNoAxesColumn,
    keys: ["steps", "distance", "active", "burned", "zone"],
  },
  {
    name: t("Сон", "Sleep"),
    icon: BedDouble,
    keys: ["sleep", "hrv", "respiration", "temperature"],
  },
  {
    name: t("Сердце", "Heart"),
    icon: HeartPulse,
    keys: ["pulse", "hrv", "oxygen", "respiration"],
  },
  {
    name: t("Тело", "Body"),
    icon: Weight,
    keys: ["weight", "bodyFat", "temperature"],
  },
  {
    name: t("Питание", "Nutrition"),
    icon: Utensils,
    keys: ["food", "protein", "fat", "carbs", "water"],
  },
  {
    name: t("Тренировки", "Workouts"),
    icon: Bike,
    keys: ["training", "sessions"],
  },
];
