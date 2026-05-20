import { useEffect, useRef } from "react";
import type { SessionSummary } from "../api/types";

export function DeleteReportDialog({
  session,
  busy,
  onClose,
  onConfirm,
}: {
  session: SessionSummary | null;
  busy: boolean;
  onClose: () => void;
  onConfirm: () => void;
}) {
  const confirmRef = useRef<HTMLButtonElement>(null);
  const lastFocusedRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!session) return undefined;
    lastFocusedRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    window.setTimeout(() => confirmRef.current?.focus(), 0);
    return undefined;
  }, [session]);

  useEffect(() => {
    if (!session) return undefined;
    const close = () => onClose();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key === "Enter" || event.key === "NumpadEnter") {
        event.preventDefault();
        if (!busy) onConfirm();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    window.addEventListener("pageshow", close);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("pageshow", close);
    };
  }, [busy, onClose, onConfirm, session]);

  useEffect(() => {
    if (session) return;
    const lastFocused = lastFocusedRef.current;
    if (lastFocused && document.contains(lastFocused)) {
      lastFocused.focus();
    }
    lastFocusedRef.current = null;
  }, [session]);

  if (!session) return null;

  return (
    <div
      id="delete-modal"
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="modal-card" role="dialog" aria-modal="true" aria-labelledby="delete-modal-title">
        <h3 id="delete-modal-title">确认删除报告？</h3>
        <p id="delete-modal-text" className="modal-text">
          确定删除“{session.session_name}”吗？删除后该条记录将不再展示。
        </p>
        <div className="modal-actions">
          <button id="delete-cancel-btn" type="button" className="secondary-btn" disabled={busy} onClick={onClose}>
            取消
          </button>
          <button id="delete-confirm-btn" ref={confirmRef} type="button" className="danger-btn" disabled={busy} onClick={onConfirm}>
            确定
          </button>
        </div>
      </div>
    </div>
  );
}
