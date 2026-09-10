import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ThemePicker } from "./ThemePicker";
import { ThemeProvider, useTheme } from "./ThemeProvider";

class SystemAppearance extends EventTarget {
  matches = false;
  readonly media = "(prefers-color-scheme: dark)";

  change(matches: boolean) {
    this.matches = matches;
    this.dispatchEvent(new Event("change"));
  }
}

function Consumer() {
  const { preference, palette, resolvedTheme } = useTheme();
  const [count, setCount] = useState(0);

  return (
    <>
      <output aria-label="主题偏好">{preference}</output>
      <output aria-label="实际主题">{resolvedTheme}</output>
      <output aria-label="图表颜色">{palette.cpu}</output>
      <label>会话名称<input defaultValue="" /></label>
      <button onClick={() => setCount(count + 1)}>采样次数 {count}</button>
    </>
  );
}

function renderTheme() {
  return render(<ThemeProvider><ThemePicker /><Consumer /></ThemeProvider>);
}

function openPicker() {
  fireEvent.click(screen.getByText("外观"));
}

function chooseTheme(name: string) {
  fireEvent.click(screen.getByRole("radio", { name }));
}

describe("ThemeProvider and ThemePicker", () => {
  let system: SystemAppearance;

  beforeEach(() => {
    // Node's experimental Web Storage can mask jsdom's browser storage.
    const values = new Map<string, string>();
    const storage: Storage = {
      get length() { return values.size; },
      clear: () => values.clear(),
      getItem: (key) => values.get(key) ?? null,
      key: (index) => [...values.keys()][index] ?? null,
      removeItem: (key) => { values.delete(key); },
      setItem: (key, value) => { values.set(key, value); },
    };
    vi.stubGlobal("localStorage", storage);
    system = new SystemAppearance();
    vi.stubGlobal("matchMedia", () => system);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    document.documentElement.removeAttribute("style");
    document.documentElement.removeAttribute("data-theme");
  });

  it("starts in ivory even when the system prefers dark", () => {
    system.matches = true;
    renderTheme();

    expect(screen.getByLabelText("主题偏好")).toHaveTextContent("ivory");
    expect(screen.getByLabelText("实际主题")).toHaveTextContent("ivory");
    expect(document.documentElement.style.getPropertyValue("--cs-paper")).toBe("#f5f1e9");
    expect(document.documentElement.style.colorScheme).toBe("light");
  });

  it("restores a saved preference and exposes its chart palette", () => {
    window.localStorage.setItem("canary.theme", "graphite");
    renderTheme();

    expect(screen.getByLabelText("主题偏好")).toHaveTextContent("graphite");
    expect(screen.getByLabelText("图表颜色")).toHaveTextContent("#c6b6eb");
    expect(document.documentElement.style.getPropertyValue("--cs-accent-ink")).toBe("#282336");
    expect(document.documentElement.style.getPropertyValue("--cs-red-ink")).toBe("#351b20");
    expect(document.documentElement.style.colorScheme).toBe("dark");
  });

  it.each(["broken", '{"theme":"sage"}', "__proto__", "constructor", ""])(
    "falls back to ivory for invalid saved preference %j",
    (preference) => {
      window.localStorage.setItem("canary.theme", preference);
      renderTheme();
      expect(screen.getByLabelText("主题偏好")).toHaveTextContent("ivory");
      expect(document.documentElement.style.getPropertyValue("--cs-paper")).toBe("#f5f1e9");
    },
  );

  it("still switches themes when access to localStorage throws", () => {
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      get() { throw new DOMException("Storage blocked", "SecurityError"); },
    });
    renderTheme();
    expect(screen.getByLabelText("主题偏好")).toHaveTextContent("ivory");

    openPicker();
    chooseTheme("鼠尾草");

    expect(screen.getByLabelText("实际主题")).toHaveTextContent("sage");
    expect(document.documentElement.style.getPropertyValue("--cs-paper")).toBe("#eff3ed");
  });

  it("keeps a selected theme usable when storage writes fail", () => {
    vi.spyOn(window.localStorage, "setItem").mockImplementation(() => {
      throw new DOMException("Storage full", "QuotaExceededError");
    });
    renderTheme();
    openPicker();
    chooseTheme("雾蓝");

    expect(screen.getByRole("radio", { name: "雾蓝" })).toBeChecked();
    expect(screen.getByLabelText("实际主题")).toHaveTextContent("mist");
  });

  it.each([
    ["柔白", "white", "#f4f5f7", "#7861a8"],
    ["暖米", "ivory", "#f5f1e9", "#826299"],
    ["鼠尾草", "sage", "#eff3ed", "#7e66a4"],
    ["雾蓝", "mist", "#eef3f7", "#7a61a4"],
    ["石墨", "graphite", "#252830", "#c6b6eb"],
  ])("applies %s consistently to the page and chart and persists it", (label, preference, paper, cpu) => {
    window.localStorage.setItem("canary.theme", "system");
    renderTheme();
    openPicker();
    chooseTheme(label);

    expect(window.localStorage.getItem("canary.theme")).toBe(preference);
    expect(document.documentElement.style.getPropertyValue("--cs-paper")).toBe(paper);
    expect(document.documentElement.style.getPropertyValue("--cs-cpu")).toBe(cpu);
    expect(screen.getByLabelText("图表颜色")).toHaveTextContent(cpu);
  });

  it("follows system changes while preserving the saved system preference", () => {
    window.localStorage.setItem("canary.theme", "system");
    renderTheme();
    expect(screen.getByLabelText("实际主题")).toHaveTextContent("ivory");

    act(() => system.change(true));
    expect(screen.getByLabelText("实际主题")).toHaveTextContent("graphite");
    expect(document.documentElement.style.colorScheme).toBe("dark");

    act(() => system.change(false));
    expect(screen.getByLabelText("实际主题")).toHaveTextContent("ivory");
    expect(window.localStorage.getItem("canary.theme")).toBe("system");
    expect(screen.getByLabelText("主题偏好")).toHaveTextContent("system");
  });

  it("uses the latest system preference when switching from an explicit palette", () => {
    renderTheme();
    act(() => system.change(true));
    expect(screen.getByLabelText("实际主题")).toHaveTextContent("ivory");

    openPicker();
    chooseTheme("跟随系统");

    expect(screen.getByLabelText("实际主题")).toHaveTextContent("graphite");
    expect(window.localStorage.getItem("canary.theme")).toBe("system");
  });

  it("falls back to light appearance when matchMedia is unavailable", () => {
    vi.stubGlobal("matchMedia", undefined);
    window.localStorage.setItem("canary.theme", "system");
    renderTheme();

    expect(screen.getByLabelText("实际主题")).toHaveTextContent("ivory");
  });

  it("preserves input elements and child state across palette changes", () => {
    renderTheme();
    const input = screen.getByRole("textbox", { name: "会话名称" });
    fireEvent.change(input, { target: { value: "正在采集" } });
    fireEvent.click(screen.getByRole("button", { name: "采样次数 0" }));
    openPicker();
    chooseTheme("石墨");

    expect(screen.getByRole("textbox", { name: "会话名称" })).toBe(input);
    expect(input).toHaveValue("正在采集");
    expect(screen.getByRole("button", { name: "采样次数 1" })).toBeInTheDocument();
  });

  it("closes the picker with Escape and returns focus to its trigger", () => {
    renderTheme();
    openPicker();
    const option = screen.getByRole("radio", { name: "石墨" });
    option.focus();
    fireEvent.keyDown(option, { key: "Escape" });

    expect(option.closest("details")).not.toHaveAttribute("open");
    expect(screen.getByText("外观").closest("summary")).toHaveFocus();
  });

  it("closes the picker on an outside pointer press", () => {
    renderTheme();
    openPicker();
    const option = screen.getByRole("radio", { name: "石墨" });
    fireEvent.pointerDown(screen.getByRole("textbox", { name: "会话名称" }));

    expect(option.closest("details")).not.toHaveAttribute("open");
  });
});
