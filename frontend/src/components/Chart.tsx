import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { useEffect, useRef, useState } from "react";

echarts.use([LineChart, BarChart, GridComponent, TooltipComponent, LegendComponent, SVGRenderer]);

export type Palette = Record<string, string>;

const TOKENS = ["--text-primary", "--text-secondary", "--text-muted", "--grid", "--line", "--surface-1",
  "--series-1", "--series-2", "--series-3", "--series-4", "--series-5", "--series-6", "--series-7", "--series-8",
  "--series-prev"];

function readPalette(): Palette {
  const style = getComputedStyle(document.documentElement);
  return Object.fromEntries(TOKENS.map((t) => [t.slice(2), style.getPropertyValue(t).trim()]));
}

/** Current colour tokens; updates when the OS or the app switches light/dark. */
export function usePalette(): Palette {
  const [palette, setPalette] = useState(readPalette);
  useEffect(() => {
    const update = () => setPalette(readPalette());
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    media.addEventListener("change", update);
    const observer = new MutationObserver(update);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => {
      media.removeEventListener("change", update);
      observer.disconnect();
    };
  }, []);
  return palette;
}

export const SERIES = ["series-1", "series-2", "series-3", "series-4", "series-5", "series-6", "series-7", "series-8"];

/** Base options every chart shares: Persian font, recessive grid and axes, crosshair tooltip. */
export function baseOption(p: Palette): echarts.EChartsCoreOption {
  return {
    textStyle: { fontFamily: "Vazirmatn, Tahoma, sans-serif", color: p["text-secondary"] },
    grid: { top: 16, bottom: 28, left: 12, right: 12, containLabel: true },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "line", lineStyle: { color: p["text-muted"] } },
      backgroundColor: p["surface-1"], borderColor: p.line,
      textStyle: { color: p["text-primary"], fontFamily: "Vazirmatn, Tahoma, sans-serif" },
      extraCssText: "direction: rtl; text-align: right; box-shadow: 0 4px 12px rgb(0 0 0 / 12%);",
    },
    // Legends are HTML next to the chart (RTL-safe), not drawn by ECharts.
    legend: { show: false },
  };
}

interface Props {
  option: echarts.EChartsCoreOption;
  /** Pixels, or "fill" to take the height left in a flex column. */
  height?: number | "fill";
  ariaLabel: string;
}

export function Chart({ option, height = 320, ariaLabel }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (!ref.current) return;
    chart.current = echarts.init(ref.current, undefined, { renderer: "svg" });
    const observer = new ResizeObserver(() => chart.current?.resize());
    observer.observe(ref.current);
    return () => {
      observer.disconnect();
      chart.current?.dispose();
    };
  }, []);

  useEffect(() => {
    chart.current?.setOption(option, true);
  }, [option]);

  return <div ref={ref} className={`chart${height === "fill" ? " fill" : ""}`} style={height === "fill" ? undefined : { height }} role="img" aria-label={ariaLabel} />;
}
