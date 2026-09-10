import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useState, type ReactNode } from "react";
import { isThemePreference, palettes, paletteTokenNames, type ResolvedTheme, type ThemePalette, type ThemePreference } from "./palettes";

export interface ThemeContextValue {
  preference: ThemePreference;
  setPreference: (preference: ThemePreference) => void;
  palette: ThemePalette;
  resolvedTheme: ResolvedTheme;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);
const storageKey = "canary.theme";

function readPreference(): ThemePreference {
  try {
    const saved = window.localStorage.getItem(storageKey);
    return isThemePreference(saved) ? saved : "ivory";
  } catch {
    return "ivory";
  }
}

function readSystemAppearance(): MediaQueryList | null {
  try {
    return window.matchMedia("(prefers-color-scheme: dark)");
  } catch {
    return null;
  }
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, updatePreference] = useState<ThemePreference>(readPreference);
  const [systemAppearance] = useState(readSystemAppearance);
  const [systemIsDark, setSystemIsDark] = useState(() => systemAppearance?.matches ?? false);

  useEffect(() => {
    if (!systemAppearance) return;
    const handleChange = () => setSystemIsDark(systemAppearance.matches);
    handleChange();
    if (typeof systemAppearance.addEventListener === "function") {
      systemAppearance.addEventListener("change", handleChange);
      return () => systemAppearance.removeEventListener("change", handleChange);
    }
    systemAppearance.addListener(handleChange);
    return () => systemAppearance.removeListener(handleChange);
  }, [systemAppearance]);

  const setPreference = useCallback((next: ThemePreference) => {
    if (!isThemePreference(next)) return;
    updatePreference(next);
    try {
      window.localStorage.setItem(storageKey, next);
    } catch {
      // Theme changes remain available when browser storage is blocked or full.
    }
  }, []);

  const resolvedTheme: ResolvedTheme = preference === "system" ? (systemIsDark ? "graphite" : "ivory") : preference;
  const palette = palettes[resolvedTheme];

  useLayoutEffect(() => {
    const root = document.documentElement;
    for (const key of Object.keys(paletteTokenNames) as Array<keyof typeof paletteTokenNames>) {
      root.style.setProperty(`--cs-${paletteTokenNames[key]}`, palette[key]);
    }
    root.style.colorScheme = palette.scheme;
    root.dataset.theme = resolvedTheme;
  }, [palette, resolvedTheme]);

  const value = useMemo(
    () => ({ preference, setPreference, palette, resolvedTheme }),
    [preference, setPreference, palette, resolvedTheme],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const context = useContext(ThemeContext);
  if (!context) throw new Error("useTheme must be used within ThemeProvider");
  return context;
}
