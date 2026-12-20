import { useEffect, useRef } from "react";
import { init, use } from "echarts/core";
import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import {
  display,
  formatDay,
  formatNumber,
  metrics,
  t,
  type Day,
  type Metric,
} from "./metrics";

use([BarChart, LineChart, GridComponent, TooltipComponent, SVGRenderer]);

export default function Trend({
  days,
  metric,
}: {
  days: Day[];
  metric: Metric;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const m = metrics[metric];
  useEffect(() => {
    const node = ref.current!;
    const chart = init(node, undefined, { renderer: "svg" });
    const accent = getComputedStyle(node).getPropertyValue("--accent").trim();
    const label = (index: number) =>
      formatDay(
        days[index].date,
        days.length === 7
          ? { weekday: "short", day: "numeric" }
          : { day: "numeric", month: "short" },
      );
    const value = (n: number) =>
      metric === "sleep" || metric === "training"
        ? display(metric, n)
        : formatNumber(n, m.digits);
    chart.setOption({
      animationDuration: 350,
      textStyle: { fontFamily: "system-ui" },
      grid: { left: 4, top: 15, bottom: 3, right: 14, containLabel: true },
      tooltip: {
        trigger: "axis",
        confine: true,
        renderMode: "richText",
        backgroundColor: "#18243e",
        textStyle: { color: "#fff", fontSize: 13 },
        padding: [10, 13],
        borderWidth: 0,
        axisPointer: {
          type: m.line ? "line" : "shadow",
          shadowStyle: { color: "#94a7ca13" },
        },
        formatter: (params: { dataIndex: number }[]) => {
          const day = days[params[0].dataIndex];
          return formatDay(day.date) + "   " + display(metric, day[metric]);
        },
      },
      xAxis: {
        type: "category",
        data: days.map((_, i) => label(i)),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: {
          color: "#63718a",
          margin: 14,
          hideOverlap: true,
          interval: days.length === 7 ? 0 : "auto",
        },
      },
      yAxis: {
        type: "value",
        scale: m.line,
        minInterval: m.digits ? 0.1 : 1,
        splitNumber: 4,
        axisLabel: { color: "#63718a", margin: 12, formatter: value },
        splitLine: { lineStyle: { color: "#e5eaf2", type: "dashed" } },
      },
      series: [
        {
          type: m.line ? "line" : "bar",
          data: days.map((d) => d[metric] ?? null),
          barMaxWidth: 45,
          symbol: "circle",
          symbolSize: 8,
          connectNulls: false,
          lineStyle: { width: 3 },
          itemStyle: { color: accent, borderRadius: [8, 8, 2, 2] },
          areaStyle: m.line ? { color: accent, opacity: 0.08 } : undefined,
        },
      ],
    });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(node);
    return () => {
      observer.disconnect();
      chart.dispose();
    };
  }, [days, metric, m]);
  return (
    <div
      ref={ref}
      className="trend"
      role="img"
      aria-label={m.name + " · " + t("по дням", "by day")}
    />
  );
}
