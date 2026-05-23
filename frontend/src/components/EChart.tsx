import * as echarts from "echarts";
import type { EChartsOption } from "echarts";
import { useEffect, useRef } from "react";

/**
 * dataZoom 缩放回调。
 * 入参：当前 X 轴可见区间秒数（已结合 dataZoom 的 start/end 百分比换算为绝对值）。
 * 返回：要增量合并进 ECharts 实例的 option 片段（如 { xAxis: { interval: N } }）。
 * 返回 null/undefined 表示本次缩放无需更新 option。
 *
 * 设计目的：让通用 EChart 组件可承载"缩放后动态调整 axis 形态"的业务需求，
 * 而不在组件内部硬编码任何业务字段。业务语义留在调用方。
 */
export type VisibleRangeAdaptor = (visibleDurationSec: number) => Partial<EChartsOption> | null | undefined;

interface EChartProps {
  className?: string;
  option: EChartsOption;
  onVisibleRangeChange?: VisibleRangeAdaptor;
  /**
   * 可视区下限（秒）。设置后，当 X 轴可视区已收缩到该值时，
   * 滚轮"放大"方向的 wheel 事件会在 capture 阶段被 preventDefault+stopPropagation
   * 拦截，避免 ECharts 在触底状态下把窗口沿轴平移（这是 ECharts dataZoom
   * minValueSpan 触底时的默认行为，非预期）。
   *
   * 设计：滚轮 = 缩放语义；触底就是纹丝不动。想平移请用下方 slider。
   * 该值应与业务在 dataZoom.minValueSpan 上设的下限保持一致。
   */
  minVisibleSec?: number;
}

/**
 * 从 ECharts 实例当前的 dataZoom 状态推断 X 轴可见区间（秒）。
 * dataZoom 既可能提供 startValue/endValue（绝对值），也可能只有 start/end（百分比），需兼容两者。
 * 主 X 轴必须为数值轴且设了 min/max，否则返回 null。
 */
function computeVisibleDurationSec(chart: echarts.ECharts): number | null {
  const option = chart.getOption() as { dataZoom?: Array<Record<string, unknown>>; xAxis?: Array<Record<string, unknown>> | Record<string, unknown> };
  const dataZoomList = option.dataZoom ?? [];
  if (dataZoomList.length === 0) return null;
  const dz = dataZoomList[0] as { startValue?: number; endValue?: number; start?: number; end?: number };

  if (typeof dz.startValue === "number" && typeof dz.endValue === "number") {
    return Math.max(0, dz.endValue - dz.startValue);
  }

  const xAxisRaw = option.xAxis;
  const xAxis = (Array.isArray(xAxisRaw) ? xAxisRaw[0] : xAxisRaw) as { min?: number; max?: number } | undefined;
  if (!xAxis || typeof xAxis.min !== "number" || typeof xAxis.max !== "number") return null;
  const axisSpan = xAxis.max - xAxis.min;
  if (axisSpan <= 0) return null;

  const startPct = typeof dz.start === "number" ? dz.start : 0;
  const endPct = typeof dz.end === "number" ? dz.end : 100;
  return Math.max(0, ((endPct - startPct) / 100) * axisSpan);
}

export function EChart({ className, option, onVisibleRangeChange, minVisibleSec }: EChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const pendingOptionRef = useRef<EChartsOption | null>(option);
  // 用 ref 持有最新的回调，避免回调身份变化触发 init effect 重建
  const adaptorRef = useRef<VisibleRangeAdaptor | undefined>(onVisibleRangeChange);
  adaptorRef.current = onVisibleRangeChange;
  // 同理：minVisibleSec 用 ref 持最新值，wheel 监听不需要因 prop 变化重建
  const minVisibleSecRef = useRef<number | undefined>(minVisibleSec);
  minVisibleSecRef.current = minVisibleSec;

  // 挂载时 init，卸载时 dispose；监听容器/窗口尺寸变化与 dataZoom 事件
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const resize = () => chartRef.current?.resize();

    // dataZoom 事件 trailing debounce：拖动过程中不触发 setOption，
    // 停止 120ms 后才执行一次完整的 X 轴重算。这样可以把拖动期间的主线程
    // 完全留给 ECharts 内部的 slider 渲染管线，确保 slider 100% 跟手。
    // 松手后 120ms 内标签平滑切到新档位，对用户感知接近瞬时。
    const DEBOUNCE_MS = 120;
    let debounceTimer: ReturnType<typeof setTimeout> | null = null;
    const onDataZoom = () => {
      if (debounceTimer !== null) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        debounceTimer = null;
        const chart = chartRef.current;
        const adaptor = adaptorRef.current;
        if (!chart || !adaptor) return;
        const visibleSec = computeVisibleDurationSec(chart);
        if (visibleSec === null) return;
        const patch = adaptor(visibleSec);
        if (!patch) return;
        chart.setOption(patch);
      }, DEBOUNCE_MS);
    };

    const ensureInit = () => {
      if (chartRef.current) return;
      if (container.clientWidth === 0 || container.clientHeight === 0) return;
      const chart = echarts.init(container, undefined, { renderer: "svg" });
      chartRef.current = chart;
      const pending = pendingOptionRef.current;
      if (pending) chart.setOption(pending);
      chart.on("datazoom", onDataZoom);
    };

    // 滚轮触底拦截：当可视区已收缩到 minVisibleSec，且 deltaY < 0（用户继续放大）时，
    // capture 阶段直接吞掉事件，阻止 ECharts/zrender 收到。这样窗口纹丝不动，
    // 也不会出现 ECharts 默认的"触底后窗口沿轴平移"反直觉行为。
    // 浮点误差用 1.0001 倍兜底；其他方向（缩小）一律放行。
    const MIN_SPAN_EPSILON = 1.0001;
    const onWheel = (e: WheelEvent) => {
      const chart = chartRef.current;
      const minSpan = minVisibleSecRef.current;
      if (!chart || !minSpan || minSpan <= 0) return;
      if (e.deltaY >= 0) return;
      const visibleSec = computeVisibleDurationSec(chart);
      if (visibleSec === null) return;
      if (visibleSec <= minSpan * MIN_SPAN_EPSILON) {
        e.preventDefault();
        e.stopPropagation();
      }
    };
    container.addEventListener("wheel", onWheel, { capture: true, passive: false });

    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(() => {
        ensureInit();
        resize();
      });
      observer.observe(container);
    } else {
      window.addEventListener("resize", resize);
    }

    ensureInit();

    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", resize);
      container.removeEventListener("wheel", onWheel, { capture: true });
      if (debounceTimer !== null) clearTimeout(debounceTimer);
      const chart = chartRef.current;
      if (chart) {
        chart.off("datazoom", onDataZoom);
        chart.dispose();
      }
      chartRef.current = null;
    };
  }, []);

  // option 变化时增量 setOption；剔除 dataZoom 字段，避免每次实时数据追加
  // 都触发 dataZoom 与 axis 的内部重连（这会与用户拖动 slider 撞车，
  // 是实时页比报告页明显不跟手的主因之一）。dataZoom 配置是静态的，
  // 初始 setOption 已经设置完毕，后续 merge 不需要再带它。
  useEffect(() => {
    pendingOptionRef.current = option;
    const chart = chartRef.current;
    if (!chart) return;
    const { dataZoom: _omitDataZoom, ...rest } = option as Record<string, unknown>;
    void _omitDataZoom;
    chart.setOption(rest as EChartsOption);
  }, [option]);

  return <div ref={containerRef} className={className} />;
}
