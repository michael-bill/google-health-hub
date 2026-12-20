import { dateKey, type Summary } from "./metrics";

export function demo(last: string, count: number): Summary {
  const days = Array.from({ length: count }, (_, i) => {
    const date = new Date(last + "T12:00:00");
    date.setDate(date.getDate() + i - count + 1);
    const steps = 3400 + ((i * 1773) % 6850);
    const light = 184 + (i % 6) * 12;
    return {
      date: dateKey(date),
      steps,
      active: steps * 0.055,
      distance: steps * 0.0008,
      burned: 1680 + steps * 0.055,
      sleep: light + 185,
      stages: { DEEP: 78, LIGHT: light, REM: 107, AWAKE: 14 },
      pulse: 60 + (i % 5),
      hrv: 44 - (i % 4),
      oxygen: 98,
      weight: 75 - i * 0.04,
      food: 1900 + (i % 5) * 60,
    };
  });
  return { days, partial: [], workouts: [] };
}
