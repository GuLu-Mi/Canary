"""Interactive configuration wizard for local Canary use.

Optionally run uv run canary-init to write .env, then start with uv run --extra device canary.
"""

from __future__ import annotations

from pathlib import Path

from .settings import DEFAULT_BASE_DIR


def _ask_port() -> str:
    while True:
        value = input("  Port / 端口 [18000]: ").strip() or "18000"
        if value.isascii() and value.isdigit() and 1 <= int(value) <= 65535:
            return str(int(value))
        print("    Please enter a port from 1 to 65535 / 请输入 1–65535 的端口")


def _write_env_file(path: Path, config: dict[str, str]) -> None:
    lines = ["# Canary local configuration", ""]
    lines.extend(f"{key}={value}" for key, value in config.items())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    """Generate a local configuration, preserving an existing file unless confirmed."""
    print("\n=== Canary - Local Configuration / 本地配置 ===")
    print("    Local address / 本机地址: 127.0.0.1")
    config = {"CANARY_HOST": "127.0.0.1", "CANARY_PORT": _ask_port()}
    env_file = DEFAULT_BASE_DIR / ".env"
    if env_file.exists():
        print(f"\n  File already exists / 文件已存在: {env_file}")
        answer = input("  Overwrite? / 是否覆盖? (y/n): ").strip().lower()
        if answer not in {"y", "yes"}:
            print("  Aborted / 已取消")
            return
    _write_env_file(env_file, config)
    print(f"\n  Configuration saved to / 配置已保存至: {env_file}")
    print("  To start / 启动命令: uv run --extra device canary")
    print(f"  Open / 访问: http://127.0.0.1:{config['CANARY_PORT']}\n")


if __name__ == "__main__":
    main()
