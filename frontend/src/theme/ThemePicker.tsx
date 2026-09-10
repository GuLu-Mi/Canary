import { useEffect, useId, useRef } from "react";
import { palettes, themeIds, type ThemePreference } from "./palettes";
import { useTheme } from "./ThemeProvider";
import "./theme.css";

export function ThemePicker() {
  const { preference, setPreference, palette } = useTheme();
  const detailsRef = useRef<HTMLDetailsElement>(null);
  const summaryRef = useRef<HTMLElement>(null);
  const id = useId();
  const choices: ThemePreference[] = [...themeIds, "system"];

  useEffect(() => {
    function handlePointerDown(event: PointerEvent) {
      const details = detailsRef.current;
      if (details?.open && event.target instanceof Node && !details.contains(event.target)) {
        details.open = false;
      }
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && detailsRef.current?.open) {
        detailsRef.current.open = false;
        summaryRef.current?.focus();
      }
    }
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  return (
    <details className="cs-appearance" ref={detailsRef}>
      <summary ref={summaryRef}>
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M12 3a9 9 0 1 0 0 18h1.3a2.7 2.7 0 0 0 1.8-4.7 1.6 1.6 0 0 1 1.1-2.8H18A3 3 0 0 0 21 10c-.8-4-4.6-7-9-7Z" />
          <circle cx="7.5" cy="10" r=".65" /><circle cx="10.5" cy="6.8" r=".65" /><circle cx="15" cy="7.8" r=".65" /><circle cx="6.8" cy="14.5" r=".65" />
        </svg>
        <span>外观</span>
        <span className="cs-theme-current">{preference === "system" ? "跟随系统" : palette.name}</span>
      </summary>
      <div className="cs-theme-panel">
        <h2 className="cs-theme-heading" id={`${id}-heading`}>页面配色</h2>
        <fieldset className="cs-theme-options" aria-labelledby={`${id}-heading`}>
          {choices.map((choice) => {
            const name = choice === "system" ? "跟随系统" : palettes[choice].name;
            const colors = choice === "system"
              ? [palettes.ivory.rail, palettes.graphite.paper, palettes.graphite.accent]
              : [palettes[choice].rail, palettes[choice].paper, palettes[choice].accent];
            return (
              <label className={`cs-theme-choice${preference === choice ? " is-selected" : ""}`} key={choice}>
                <input type="radio" name={`${id}-palette`} value={choice} checked={preference === choice} onChange={() => setPreference(choice)} />
                <span>{name}</span>
                <span className="cs-theme-swatches" aria-hidden="true">
                  {colors.map((color, index) => <span key={index} style={{ backgroundColor: color }} />)}
                </span>
              </label>
            );
          })}
        </fieldset>
        <p className="cs-theme-note">页面、侧栏与性能图表同步切换</p>
      </div>
    </details>
  );
}
