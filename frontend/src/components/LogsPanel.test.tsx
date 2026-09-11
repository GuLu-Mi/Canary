import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { sessionDetailFixture } from "../test/fixtures";
import { LogsPanel } from "./LogsPanel";

afterEach(cleanup);

it("shows only the latest 200 logs in reverse append order without changing the source array", () => {
  const logs = Array.from({ length: 201 }, (_, index) => ({
    ...sessionDetailFixture.logs[0],
    message: `Log ${index + 1}`,
  }));
  const original = [...logs];
  Object.freeze(logs);

  const { container } = render(
    <LogsPanel detail={{ ...sessionDetailFixture, logs }} />,
  );
  const lines = container.querySelectorAll(".log-line");
  expect(lines).toHaveLength(200);
  expect(lines[0]).toHaveTextContent(/Log 201$/);
  expect(lines[199]).toHaveTextContent(/Log 2$/);
  expect([...lines].some(line => /Log 1$/.test(line.textContent ?? ""))).toBe(false);
  expect(logs).toEqual(original);
});

it("places a newly appended live log above the existing entries on rerender", () => {
  const logs = [
    { ...sessionDetailFixture.logs[0], message: "First event" },
    { ...sessionDetailFixture.logs[0], message: "Second event" },
  ];
  Object.freeze(logs);
  const detail = { ...sessionDetailFixture, live: true, logs };
  const { container, rerender } = render(<LogsPanel detail={detail} />);
  expect(container.querySelector(".log-line")).toHaveTextContent("Second event");

  rerender(<LogsPanel detail={{
    ...detail,
    logs: [...logs, { ...sessionDetailFixture.logs[0], message: "Newest event" }],
  }} />);
  const lines = container.querySelectorAll(".log-line");
  expect(lines).toHaveLength(3);
  expect(lines[0]).toHaveTextContent("Newest event");
  expect(lines[1]).toHaveTextContent("Second event");
  expect(lines[2]).toHaveTextContent("First event");
  expect(logs.map(log => log.message)).toEqual(["First event", "Second event"]);
});
