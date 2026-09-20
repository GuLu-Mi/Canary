import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ThemePicker } from "../theme";

export function AppShell({
  children,
  active = "capture",
  locked = false,
  connection,
  onCapture,
  onCompare,
}: {
  children: ReactNode;
  active?: "capture" | "reports" | "compare";
  locked?: boolean;
  connection?: ReactNode;
  onCapture?: () => void;
  onCompare?: () => void;
}) {
  const items = [
    {
      id: "capture",
      label: "采集",
      aria: "创建采集任务",
      href: "/",
      onClick: onCapture,
      path: "M5 12h3l2-7 4 14 2-7h3",
    },
    {
      id: "reports",
      label: "档案",
      aria: "会话档案",
      href: "/reports",
      path: "M4 7h16v13H4zM3 3h18v4H3zM9 11h6",
    },
    {
      id: "compare",
      label: "对比",
      aria: "会话对比",
      href: "/?view=compare",
      onClick: onCompare,
      path: "M5 4v16M19 4v16M9 8h6M12 5l3 3-3 3M15 16H9M12 13l-3 3 3 3",
    },
  ];
  return (
    <div className="studio-shell">
      <aside className="studio-rail">
        <span className="studio-mark" aria-hidden="true">
          c.
        </span>
        <nav aria-label="主导航">
          {items.map((item) => {
            const content = (
              <>
                <svg
                  width="21"
                  height="21"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d={item.path} />
                </svg>
                <span>{item.label}</span>
              </>
            );
            const attrs = {
              className: "studio-nav",
              "aria-label": item.aria,
              "aria-current":
                active === item.id ? ("page" as const) : undefined,
            };
            return item.onClick || locked ? (
              <button
                key={item.id}
                type="button"
                {...attrs}
                disabled={locked}
                onClick={item.onClick}
              >
                {content}
              </button>
            ) : (
              <Link key={item.id} {...attrs} to={item.href}>
                {content}
              </Link>
            );
          })}
        </nav>
        <div className="rail-foot">
          <span className="dot" />
          LOCAL
        </div>
      </aside>
      <div className="studio-main">
        <header className="studio-chrome">
          <div className="wordmark">
            Canary <span>Studio</span>
          </div>
          <div className="header-actions">
            {connection}
            <ThemePicker />
          </div>
        </header>
        {children}
      </div>
    </div>
  );
}
