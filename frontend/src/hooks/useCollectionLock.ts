import { useEffect } from "react";

export function useCollectionLock(locked: boolean, onBlocked: () => void) {
  useEffect(() => {
    function lockedTarget(target: EventTarget | null) {
      return target instanceof Element ? target.closest("[data-collection-locked='true']") : null;
    }

    function onPointerDown(event: PointerEvent) {
      if (!locked) return;
      const target = lockedTarget(event.target);
      if (!target) return;
      event.preventDefault();
      event.stopPropagation();
      onBlocked();
    }

    function onKeyDown(event: KeyboardEvent) {
      if (!locked || event.key === "Tab") return;
      const target = lockedTarget(event.target);
      if (!target) return;
      event.preventDefault();
      event.stopPropagation();
      onBlocked();
    }

    function onClick(event: MouseEvent) {
      if (!locked) return;
      const target = lockedTarget(event.target);
      if (!target) return;
      event.preventDefault();
      event.stopPropagation();
    }

    document.addEventListener("pointerdown", onPointerDown, true);
    document.addEventListener("click", onClick, true);
    document.addEventListener("keydown", onKeyDown, true);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown, true);
      document.removeEventListener("click", onClick, true);
      document.removeEventListener("keydown", onKeyDown, true);
    };
  }, [locked, onBlocked]);
}
