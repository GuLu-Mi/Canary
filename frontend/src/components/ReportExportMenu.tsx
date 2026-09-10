import { useEffect, useRef } from "react";
import { reportUrl } from "../lib/report-url";

export function ReportExportMenu({ sessionId }: { sessionId: string }) {
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const closeOutside = (event: PointerEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node))
        ref.current.open = false;
    };
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, []);
  return (
    <details
      className="export-menu"
      ref={ref}
      onKeyDown={(event) => {
        if (event.key === "Escape" && ref.current) {
          ref.current.open = false;
          ref.current.querySelector("summary")?.focus();
        }
      }}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node))
          event.currentTarget.open = false;
      }}
    >
      <summary className="secondary-btn">
        导出 <span aria-hidden="true">⌄</span>
      </summary>
      <div className="export-options">
        <a href={reportUrl(sessionId, "download")} download>
          下载 HTML<span>离线查看完整报告</span>
        </a>
        <a
          href={reportUrl(sessionId, "print")}
          target="_blank"
          rel="noreferrer"
        >
          打印 / 保存 PDF<span>适合归档与分享</span>
        </a>
      </div>
    </details>
  );
}
