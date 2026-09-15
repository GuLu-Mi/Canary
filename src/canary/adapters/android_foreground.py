"""Read a single focused application without mistaking window overlays for apps."""

import re

from .base import ForegroundAppError


def foreground_activity(text: str) -> tuple[str, int] | None:
    if re.search(r"\b(?:mKeyguardShowing|isKeyguardShowing|mDreamingLockscreen|mSleeping)=true\b", text):
        raise ForegroundAppError("needs_action", "device_locked", "请解锁手机并打开目标应用后重试")

    def records(field: str) -> set[tuple[str, int]]:
        return {
            (package, int(user))
            for user, package in re.findall(
                rf"^\s*(?:{field})\s*[:=]\s*ActivityRecord\{{[^\n}}]*?\bu(\d+)\s+([A-Za-z][A-Za-z0-9_.]+)/[^\s}}]+",
                text, re.M,
            )
        }

    focused = records("mFocusedApp")
    for field in ("topResumedActivity", "mResumedActivity|ResumedActivity", "mFocusedApp"):
        candidates = records(field)
        if not candidates:
            continue
        if len(candidates) > 1:
            candidates = candidates & focused if len(focused) == 1 else candidates
        if len(candidates) != 1:
            raise ForegroundAppError("ambiguous", "multiple_foreground_apps", "检测到多个前台应用，请聚焦目标应用后重试")
        return next(iter(candidates))
    return None
