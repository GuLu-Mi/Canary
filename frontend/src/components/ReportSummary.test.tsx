import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { sessionDetailFixture } from "../test/fixtures";
import { ReportSummary } from "./ReportSummary";

afterEach(cleanup);

it("uses report-wide averages and the final cumulative value instead of its peak", () => {
  render(<ReportSummary detail={{
    ...sessionDetailFixture,
    summary: {
      ...sessionDetailFixture.summary,
      cpu_usage: { avg: 5.67, max: 20.78 },
      app_energy_impact: { avg: 32027.08, max: 40000 },
    },
  }} />);
  const summary = screen.getByRole("region", { name: "报告总结" });
  expect(summary).toHaveTextContent("已完成");
  expect(summary).toHaveTextContent("4321");
  expect(summary).toHaveTextContent("5.67%");
  expect(summary).toHaveTextContent("峰值 20.78%");
  expect(summary).toHaveTextContent("32027.08分");
  expect(summary).toHaveTextContent("累计总量");
  expect(summary).not.toHaveTextContent("40000");
});

it("keeps zero readings and marks missing samples instead of inventing zeroes", () => {
  render(<ReportSummary detail={{
    ...sessionDetailFixture,
    session: { ...sessionDetailFixture.session, pid: null },
    summary: { cpu_usage: { avg: 0, max: 0 }, app_fps: { avg: NaN, max: Infinity } },
  }} />);
  const summary = screen.getByRole("region", { name: "报告总结" });
  expect(summary).toHaveTextContent("0.00%");
  expect(summary).toHaveTextContent("暂无有效采样");
  expect(summary).not.toHaveTextContent("NaN");
  expect(summary).not.toHaveTextContent("Infinity");
  expect(within(summary).getByText("PID").nextElementSibling).toHaveTextContent("—");
});

it("uses recorded metric definitions for extra metrics and hides network direction duplicates", () => {
  const temperature = { ...sessionDetailFixture.definitions![0], metric_id: "battery_temperature", label: "电池温度", unit: "°C", order: 80 };
  const network = { ...temperature, metric_id: "android_uid_rx_kibps", label: "网络接收", unit: "KiB/s" };
  render(<ReportSummary detail={{
    ...sessionDetailFixture,
    definitions: [temperature, network],
    summary: { battery_temperature: { avg: 33.77, max: 36 } },
  }} />);
  const summary = screen.getByRole("region", { name: "报告总结" });
  expect(summary).toHaveTextContent("电池温度");
  expect(summary).toHaveTextContent("33.77°C");
  expect(summary).toHaveTextContent("峰值 36.00°C");
  expect(summary).not.toHaveTextContent("网络接收");
  expect(summary).not.toHaveTextContent("CPU");
});
