"""Interactive configuration wizard for Canary.

Usage:
    canary-init          # run the wizard
    canary --profile <name>  # start with a saved profile
"""

from __future__ import annotations

from pathlib import Path

from .settings import DEFAULT_BASE_DIR, _default_node_id


def _ask(prompt: str, default: str | None = None) -> str:
    """Prompt user for input with an optional default value."""
    if default:
        raw = input(f"  {prompt} [{default}]: ").strip()
        return raw or default
    # Required field – keep asking until we get a value
    while True:
        raw = input(f"  {prompt}: ").strip()
        if raw:
            return raw
        print("    (This field is required / 此项为必填)")


def _ask_choice(prompt: str, choices: list[tuple[str, str]]) -> str:
    """Let user pick from a numbered list. Returns the choice key."""
    print(f"  {prompt}")
    for i, (key, desc) in enumerate(choices, 1):
        print(f"    {i}) {key:<12s} - {desc}")
    while True:
        raw = input("  > ").strip()
        # Accept number or key name
        for i, (key, _) in enumerate(choices, 1):
            if raw == str(i) or raw.lower() == key:
                return key
        print(f"    (Please enter 1-{len(choices)} / 请输入 1-{len(choices)})")


# ---------------------------------------------------------------------------
# Config generation per role
# ---------------------------------------------------------------------------

def _collect_control_config() -> dict[str, str]:
    """Gather config values for the control role."""
    config: dict[str, str] = {"CANARY_ROLE": "control"}
    config["CANARY_HOST"] = _ask(
        "Host / 绑定地址", "0.0.0.0",
    )
    config["CANARY_PORT"] = _ask(
        "Port / 端口", "8000",
    )
    config["CANARY_AGENT_TOKEN"] = _ask(
        "Agent Token / 节点通信令牌 (请设置一个安全的令牌)",
    )
    return config


def _collect_collector_config() -> dict[str, str]:
    """Gather config values for the collector role."""
    node_id = _default_node_id()
    config: dict[str, str] = {"CANARY_ROLE": "collector"}
    config["CANARY_HOST"] = _ask(
        "Host / 绑定地址", "127.0.0.1",
    )
    config["CANARY_PORT"] = _ask(
        "Port / 端口", "8000",
    )
    config["CANARY_NODE_ID"] = _ask(
        "Node ID / 节点标识", node_id,
    )
    config["CANARY_NODE_NAME"] = _ask(
        "Node name / 节点名称", config["CANARY_NODE_ID"],
    )
    config["CANARY_CENTER_URL"] = _ask(
        "Center URL / 中控服务端地址 (例如：http://192.168.1.244:8000)",
    )
    config["CANARY_AGENT_TOKEN"] = _ask(
        "Agent Token / 节点通信令牌 (请设置一个安全的令牌)",
    )
    return config


def _collect_standalone_config() -> dict[str, str]:
    """Gather config values for standalone mode."""
    config: dict[str, str] = {"CANARY_ROLE": "standalone"}
    config["CANARY_HOST"] = _ask(
        "Host / 绑定地址", "127.0.0.1",
    )
    config["CANARY_PORT"] = _ask(
        "Port / 端口", "8000",
    )
    return config


# ---------------------------------------------------------------------------
# File writing
# ---------------------------------------------------------------------------

def _write_env_file(path: Path, config: dict[str, str]) -> None:
    """Write config dict to a .env file."""
    lines: list[str] = []
    lines.append("# Canary configuration")
    lines.append(f"# Profile: {config.get('CANARY_ROLE', 'unknown')}")
    lines.append("")
    for key, value in config.items():
        # Quote values that contain spaces
        if " " in value:
            lines.append(f'{key}="{value}"')
        else:
            lines.append(f"{key}={value}")
    lines.append("")  # trailing newline
    path.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def main() -> None:
    """Run the interactive configuration wizard."""
    print()
    print("=== Canary - Configuration Wizard ===")
    print("    (Press Enter to accept default values in brackets)")
    print()

    role = _ask_choice(
        "Select role / 选择角色:",
        [
            ("control", "Control server / 中控服务端"),
            ("collector", "Collector node / 采集节点"),
            ("standalone", "Standalone mode / 单机模式"),
        ],
    )
    print()

    if role == "control":
        config = _collect_control_config()
    elif role == "collector":
        config = _collect_collector_config()
    else:
        config = _collect_standalone_config()

    # Determine output file path
    base_dir = DEFAULT_BASE_DIR
    env_file = base_dir / f".env.{role}"

    # Check if file already exists
    if env_file.exists():
        print()
        print(f"  Warning: {env_file} already exists / 文件已存在")
        answer = input("  Overwrite? / 是否覆盖? (y/n): ").strip().lower()
        if answer not in {"y", "yes"}:
            print("  Aborted / 已取消")
            return

    _write_env_file(env_file, config)

    print()
    print(f"  Configuration saved to / 配置已保存至:")
    print(f"    {env_file}")
    print()
    print(f"  To start / 启动命令:")
    print(f"    canary --profile {role}")
    print()


if __name__ == "__main__":
    main()
