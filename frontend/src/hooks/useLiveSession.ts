import { useCallback, useEffect, useRef, useState } from "react";
import { apiClient, assertOk, wsUrl } from "../api/client";
import type { SessionDetail } from "../api/types";
import { applySessionEvent, type SessionSocketEvent } from "../lib/session-detail";

export type SocketState = "idle" | "connecting" | "open" | "closed" | "error";

export interface UseLiveSessionOptions {
  frozen?: boolean;
  onEvent?: (event: SessionSocketEvent, detail: SessionDetail | null) => void;
  onTerminal?: (sessionId: string, detail: SessionDetail) => void;
  onError?: (error: unknown) => void;
}

export function useLiveSession(sessionId: string | null, options: UseLiveSessionOptions = {}) {
  const [detail, setDetail] = useState<SessionDetail | null>(null);
  const [socketState, setSocketState] = useState<SocketState>("idle");
  const socketRef = useRef<WebSocket | null>(null);
  const frozenRef = useRef(options.frozen ?? false);
  const optionsRef = useRef(options);

  useEffect(() => {
    frozenRef.current = options.frozen ?? false;
    optionsRef.current = options;
  }, [options]);

  const closeSocket = useCallback(() => {
    if (socketRef.current) {
      socketRef.current.close();
      socketRef.current = null;
    }
    setSocketState("closed");
  }, []);

  useEffect(() => {
    if (!sessionId) {
      closeSocket();
      setDetail(null);
      setSocketState("idle");
      return undefined;
    }

    let active = true;
    let socket: WebSocket | null = null;
    closeSocket();
    setSocketState("connecting");

    const connect = async () => {
      try {
        const nextDetail = (await assertOk(
          await apiClient.GET("/api/sessions/{session_id}", {
            params: { path: { session_id: sessionId } },
          }),
        )) as unknown as SessionDetail;
        if (!active) return;
        setDetail(nextDetail);
      } catch (error) {
        if (active) {
          setSocketState("error");
          optionsRef.current.onError?.(error);
        }
        return;
      }

      if (!active) return;

      socket = new WebSocket(wsUrl(`/ws/sessions/${sessionId}`));
      socketRef.current = socket;
      socket.onopen = () => {
        if (active) setSocketState("open");
      };
      socket.onclose = () => {
        if (active) setSocketState("closed");
      };
      socket.onerror = (error) => {
        if (active) {
          setSocketState("error");
          optionsRef.current.onError?.(error);
        }
      };
      socket.onmessage = (message) => {
        let event: SessionSocketEvent;
        try {
          event = JSON.parse(message.data) as SessionSocketEvent;
        } catch (error) {
          optionsRef.current.onError?.(error);
          return;
        }

        if (event.type === "snapshot") {
          if (!frozenRef.current) setDetail(event.detail);
          optionsRef.current.onEvent?.(event, event.detail);
          return;
        }

        setDetail((current) => {
          if (!current || current.session.id !== sessionId) return current;
          if (event.type !== "session.event" && frozenRef.current) return current;
          const next = applySessionEvent(current, event);
          optionsRef.current.onEvent?.(event, next);
          if (event.type === "session.event" && ["finished", "error"].includes(event.status)) {
            socket?.close();
            socketRef.current = null;
            setSocketState("closed");
            optionsRef.current.onTerminal?.(sessionId, next);
          }
          return next;
        });
      };
    };

    void connect();

    return () => {
      active = false;
      socket?.close();
      if (socketRef.current === socket) {
        socketRef.current = null;
      }
    };
  }, [closeSocket, sessionId]);

  return { detail, setDetail, socketState, closeSocket };
}
