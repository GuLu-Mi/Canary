export const themeIds = ["white", "ivory", "sage", "mist", "graphite"] as const;
export type ResolvedTheme = (typeof themeIds)[number];
export type ThemePreference = ResolvedTheme | "system";

export interface ThemePalette {
  readonly name: string;
  readonly scheme: "light" | "dark";
  readonly paper: string;
  readonly surface: string;
  readonly rail: string;
  readonly ink: string;
  readonly muted: string;
  readonly line: string;
  readonly tint: string;
  readonly accent: string;
  readonly accentInk: string;
  readonly canvas: string;
  readonly track: string;
  readonly grid: string;
  readonly cpu: string;
  readonly memory: string;
  readonly fps: string;
  readonly network: string;
  readonly red: string;
  readonly redInk: string;
  readonly ok: string;
}

export const palettes: Record<ResolvedTheme, ThemePalette> = {
  white: {
    name: "柔白", scheme: "light", paper: "#f4f5f7", surface: "#fbfcfd", rail: "#e8ebf0",
    ink: "#303741", muted: "#596572", line: "#d4dae2", tint: "#e0e6f1", accent: "#485d88",
    accentInk: "#ffffff", canvas: "#f9fafc", track: "#edf0f5", grid: "#d7dde7",
    cpu: "#7861a8", memory: "#287d78", fps: "#986626", network: "#426fa5",
    red: "#b4484c", redInk: "#ffffff", ok: "#356f56",
  },
  ivory: {
    name: "暖米", scheme: "light", paper: "#f5f1e9", surface: "#fcf9f3", rail: "#eae3d7",
    ink: "#36322e", muted: "#655c52", line: "#d9d1c5", tint: "#e9decb", accent: "#745635",
    accentInk: "#ffffff", canvas: "#faf7f0", track: "#f0eadf", grid: "#ded5c7",
    cpu: "#826299", memory: "#347b72", fps: "#9b6b2c", network: "#4e76a3",
    red: "#ae4944", redInk: "#ffffff", ok: "#3f7157",
  },
  sage: {
    name: "鼠尾草", scheme: "light", paper: "#eff3ed", surface: "#f8faf5", rail: "#e0e8dc",
    ink: "#303b31", muted: "#566551", line: "#cfd9ca", tint: "#dce7d6", accent: "#42643e",
    accentInk: "#ffffff", canvas: "#f5f8f1", track: "#e8eee3", grid: "#d1dbcb",
    cpu: "#7e66a4", memory: "#2e7764", fps: "#906622", network: "#456f96",
    red: "#ad4a46", redInk: "#ffffff", ok: "#426d44",
  },
  mist: {
    name: "雾蓝", scheme: "light", paper: "#eef3f7", surface: "#f7fafc", rail: "#dfe8f0",
    ink: "#2f3d49", muted: "#516271", line: "#ccd8e2", tint: "#dbe7f0", accent: "#3e617b",
    accentInk: "#ffffff", canvas: "#f4f8fb", track: "#e7eff5", grid: "#cfdae5",
    cpu: "#7a61a4", memory: "#2c7979", fps: "#95652b", network: "#3f70a2",
    red: "#b04850", redInk: "#ffffff", ok: "#3a705d",
  },
  graphite: {
    name: "石墨", scheme: "dark", paper: "#252830", surface: "#2e323c", rail: "#20232b",
    ink: "#e4e7ee", muted: "#b0b7c5", line: "#454b59", tint: "#3d4255", accent: "#beb3e5",
    accentInk: "#282336", canvas: "#292d36", track: "#313641", grid: "#464d5b",
    cpu: "#c6b6eb", memory: "#95c8bf", fps: "#d9ba8e", network: "#a8bee3",
    red: "#e39ca2", redInk: "#351b20", ok: "#a1cbb3",
  },
};

export const paletteTokenNames = {
  paper: "paper", surface: "surface", rail: "rail", ink: "ink", muted: "muted",
  line: "line", tint: "tint", accent: "accent", accentInk: "accent-ink", canvas: "canvas",
  track: "track", grid: "grid", cpu: "cpu", memory: "memory", fps: "fps", network: "network",
  red: "red", redInk: "red-ink", ok: "ok",
} as const satisfies Record<Exclude<keyof ThemePalette, "name" | "scheme">, string>;

export function isThemePreference(value: unknown): value is ThemePreference {
  return typeof value === "string" && (value === "system" || themeIds.some((id) => id === value));
}
