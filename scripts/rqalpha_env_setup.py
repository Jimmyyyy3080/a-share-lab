#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RQAlpha 环境检测与 bundle 更新尝试脚本。

本脚本只检查本地回测环境并尝试更新 RQAlpha bundle。
不修改 Sequoia-X 核心代码，不写入 Sequoia-X 数据库，不接入自动交易，
不做实盘下单，不调用真实账户，也不发送 Telegram。
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import socket
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
STATUS_PATH = OUTPUT_DIR / "rqalpha_env_setup_status.json"
REPORT_PATH = OUTPUT_DIR / "rqalpha_env_setup_report.md"
FULL_MARKET_CACHE = OUTPUT_DIR / "full_market_recent_price_cache.csv"
DEFAULT_BUNDLE_PATH = Path.home() / ".rqalpha" / "bundle"
EXPLICIT_USER_BUNDLE_PATH = Path("/Users/chenliangyuan/.rqalpha/bundle")
PROJECT_BUNDLE_PATH = PROJECT_ROOT / "data" / "rqalpha_bundle"
DEFAULT_TIMEOUT_SECONDS = int(os.environ.get("RQALPHA_UPDATE_BUNDLE_TIMEOUT", "90"))


@dataclass
class CommandResult:
    """保存命令执行结果，避免失败时只剩 traceback。"""

    name: str
    command: list[str]
    returncode: int | None
    stdout: str
    stderr: str
    error: str
    timeout_seconds: int
    proxy: str
    failure_category: str
    stdout_first_1000: str
    stderr_first_1000: str


def ensure_output_dir() -> None:
    """确保 outputs 目录存在。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def compact_text(text: str, limit: int = 6000) -> str:
    """限制命令输出长度，避免状态文件过大；保留前部便于诊断命令版本错误。"""

    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    text = text or ""
    if len(text) <= limit:
        return text
    return text[:limit]


def first_text(text: str, limit: int = 1000) -> str:
    """保存 stdout/stderr 前 1000 字，满足诊断报告要求。"""

    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    return (text or "")[:limit]


def classify_failure(result: "CommandResult") -> str:
    """根据命令输出粗略分类 bundle 获取失败原因。"""

    text = " ".join([result.error or "", result.stdout or "", result.stderr or ""]).lower()
    if "no such command" in text or "invalid choice" in text or "usage:" in text and "error" in text:
        return "RQAlpha 版本不支持该命令"
    if "no module named rqalpha" in text or "command not found" in text or "no such file or directory" in text:
        return "命令不存在"
    if "permission denied" in text or "operation not permitted" in text:
        return "权限不足"
    if "rqdatac is required" in text or "rqdatac" in text and ("required" in text or "init failed" in text):
        return "数据源不可访问"
    if "timed out" in text or "timeoutexpired" in text or "connection" in text or "network" in text:
        return "网络失败"
    if "proxy" in text or "ssl" in text or "temporary failure" in text or "name or service not known" in text:
        return "网络失败"
    if result.returncode == 0:
        # help/import 等检测命令正常返回时不应被误写成未知错误。
        return "命令可用"
    if result.returncode not in (0, None):
        return "未知错误"
    if text.strip():
        return "未知错误"
    return "未发现错误输出"


def run_command(
    name: str,
    command: list[str],
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    env_overrides: dict[str, str] | None = None,
    proxy: str = "",
) -> CommandResult:
    """执行外部命令并捕捉所有异常，确保报告可读。"""

    env = os.environ.copy()
    if env_overrides:
        env.update(env_overrides)
    try:
        proc = subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            env=env,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        return CommandResult(
            name=name,
            command=command,
            returncode=proc.returncode,
            stdout=compact_text(proc.stdout),
            stderr=compact_text(proc.stderr),
            error="",
            timeout_seconds=timeout,
            proxy=proxy,
            failure_category="",
            stdout_first_1000=first_text(proc.stdout),
            stderr_first_1000=first_text(proc.stderr),
        )
    except subprocess.TimeoutExpired as exc:
        return CommandResult(
            name=name,
            command=command,
            returncode=None,
            stdout=compact_text(exc.stdout or ""),
            stderr=compact_text(exc.stderr or ""),
            error=f"TimeoutExpired: 命令超过 {timeout} 秒仍未结束，已中止。",
            timeout_seconds=timeout,
            proxy=proxy,
            failure_category="网络失败",
            stdout_first_1000=first_text(exc.stdout or ""),
            stderr_first_1000=first_text(exc.stderr or ""),
        )
    except Exception as exc:  # noqa: BLE001 - 环境异常必须写入报告。
        return CommandResult(
            name=name,
            command=command,
            returncode=None,
            stdout="",
            stderr="",
            error=f"{type(exc).__name__}: {exc}",
            timeout_seconds=timeout,
            proxy=proxy,
            failure_category="未知错误",
            stdout_first_1000="",
            stderr_first_1000="",
        )


def command_to_dict(result: CommandResult) -> dict[str, Any]:
    """把命令结果转成 dict，并补充失败分类。"""

    if not result.failure_category:
        result.failure_category = classify_failure(result)
    return asdict(result)


def unique_existing_paths(paths: list[Path]) -> list[Path]:
    """去重并返回存在的路径。"""

    result: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        text = str(path)
        if text in seen or not path.exists():
            continue
        seen.add(text)
        result.append(path)
    return result


def current_python_info() -> dict[str, Any]:
    """记录当前脚本运行所在 Python 环境。"""

    return {
        "executable": sys.executable,
        "version": sys.version.replace("\n", " "),
        "version_info": list(sys.version_info[:3]),
        "prefix": sys.prefix,
        "base_prefix": getattr(sys, "base_prefix", ""),
        "platform": platform.platform(),
        "cwd": str(PROJECT_ROOT),
        "path_head": os.environ.get("PATH", "").split(os.pathsep)[:8],
    }


def python_candidates() -> list[Path]:
    """按优先级收集可能可用的 RQAlpha Python。"""

    candidates: list[Path] = []
    if os.environ.get("RQALPHA_PYTHON"):
        candidates.append(Path(os.environ["RQALPHA_PYTHON"]).expanduser())
    candidates.extend(
        [
            PROJECT_ROOT / "repos" / "rqalpha" / ".venv" / "bin" / "python",
            PROJECT_ROOT / "rqalpha" / ".venv" / "bin" / "python",
            Path(sys.executable),
        ]
    )
    system_python = shutil.which("python")
    if system_python:
        candidates.append(Path(system_python))
    return unique_existing_paths(candidates)


def rqalpha_bin_candidates() -> list[Path]:
    """按优先级收集 rqalpha 命令入口。"""

    candidates: list[Path] = []
    if os.environ.get("RQALPHA_BIN"):
        candidates.append(Path(os.environ["RQALPHA_BIN"]).expanduser())
    candidates.extend(
        [
            PROJECT_ROOT / "repos" / "rqalpha" / ".venv" / "bin" / "rqalpha",
            PROJECT_ROOT / "rqalpha" / ".venv" / "bin" / "rqalpha",
        ]
    )
    system_bin = shutil.which("rqalpha")
    if system_bin:
        candidates.append(Path(system_bin))
    return unique_existing_paths(candidates)


def detect_rqalpha_import() -> dict[str, Any]:
    """检查 rqalpha 是否可 import，并返回可用 Python。"""

    checks: list[dict[str, Any]] = []
    selected_python = ""
    version = ""
    for python_path in python_candidates():
        command = [
            str(python_path),
            "-c",
            "import rqalpha; print(getattr(rqalpha, '__version__', 'unknown'))",
        ]
        result = run_command("import rqalpha", command, timeout=30)
        checks.append(command_to_dict(result))
        if result.returncode == 0:
            selected_python = str(python_path)
            version = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else "unknown"
            break
    return {
        "importable": bool(selected_python),
        "selected_python": selected_python,
        "version": version,
        "checks": checks,
    }


def check_python_module_help(selected_python: str) -> dict[str, Any]:
    """检查 python -m rqalpha --help 是否可运行。"""

    if not selected_python:
        result = CommandResult(
            name="python -m rqalpha --help",
            command=[],
            returncode=None,
            stdout="",
            stderr="",
            error="未找到可 import rqalpha 的 Python。",
            timeout_seconds=30,
            proxy="",
            failure_category="命令不存在",
            stdout_first_1000="",
            stderr_first_1000="",
        )
    else:
        result = run_command(
            "python -m rqalpha --help",
            [selected_python, "-m", "rqalpha", "--help"],
            timeout=30,
        )
    return {"available": result.returncode == 0, "result": command_to_dict(result)}


def check_rqalpha_command() -> dict[str, Any]:
    """检查独立 rqalpha 命令是否可运行。"""

    checks: list[dict[str, Any]] = []
    selected_command: list[str] = []
    for bin_path in rqalpha_bin_candidates():
        result = run_command("rqalpha --help", [str(bin_path), "--help"], timeout=30)
        checks.append(command_to_dict(result))
        if result.returncode == 0:
            selected_command = [str(bin_path)]
            break
    return {
        "available": bool(selected_command),
        "selected_command": selected_command,
        "checks": checks,
    }


def detect_bundle() -> dict[str, Any]:
    """检查环境变量、用户目录和项目内 bundle 路径。"""

    env_bundle = os.environ.get("RQALPHA_BUNDLE_PATH", "")
    paths: list[Path] = []
    if env_bundle:
        paths.append(Path(env_bundle).expanduser())
    paths.extend(
        [
            Path("~/.rqalpha/bundle").expanduser(),
            EXPLICIT_USER_BUNDLE_PATH,
            PROJECT_BUNDLE_PATH,
        ]
    )
    # 去重但保留检查顺序。
    unique_paths: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        resolved = str(path)
        if resolved not in seen:
            seen.add(resolved)
            unique_paths.append(path)

    required_files = ["instruments.pk", "stocks.h5"]
    checked: list[dict[str, Any]] = []
    for path in unique_paths:
        exists = path.exists()
        files = sorted(p.name for p in path.iterdir())[:30] if exists and path.is_dir() else []
        missing = [name for name in required_files if not (path / name).exists()]
        checked.append(
            {
                "path": str(path),
                "exists": exists,
                "is_dir": path.is_dir() if exists else False,
                "missing_required_files": missing,
                "sample_files": files,
                "usable": exists and path.is_dir() and not missing,
            }
        )
    usable = next((item for item in checked if item["usable"]), None)
    return {
        "env_RQALPHA_BUNDLE_PATH": env_bundle,
        "default_bundle_path": str(DEFAULT_BUNDLE_PATH),
        "explicit_user_bundle_path": str(EXPLICIT_USER_BUNDLE_PATH),
        "project_bundle_path": str(PROJECT_BUNDLE_PATH),
        "exists": bool(usable),
        "usable": bool(usable),
        "selected_path": usable["path"] if usable else str(DEFAULT_BUNDLE_PATH),
        "checked": checked,
    }


def check_project_data() -> dict[str, Any]:
    """检查项目内是否已有全市场行情缓存。"""

    if not FULL_MARKET_CACHE.exists():
        return {
            "exists": False,
            "path": str(FULL_MARKET_CACHE),
            "message": "未找到 outputs/full_market_recent_price_cache.csv。",
        }
    try:
        df = pd.read_csv(FULL_MARKET_CACHE, usecols=["stock_code", "date"], dtype={"stock_code": str})
        latest_date = str(df["date"].max())
        return {
            "exists": True,
            "path": str(FULL_MARKET_CACHE),
            "rows": int(len(df)),
            "stock_count": int(df["stock_code"].nunique()),
            "min_date": str(df["date"].min()),
            "max_date": latest_date,
            "latest_date_stock_count": int(df.loc[df["date"] == latest_date, "stock_code"].nunique()),
        }
    except Exception as exc:  # noqa: BLE001 - 数据文件损坏也要写入报告。
        return {
            "exists": True,
            "path": str(FULL_MARKET_CACHE),
            "message": f"读取全市场缓存失败：{type(exc).__name__}: {exc}",
        }


def try_update_bundle(selected_python: str) -> list[dict[str, Any]]:
    """按无代理、7897、7890 的顺序尝试 update-bundle。"""

    if not selected_python:
        result = CommandResult(
            name="python -m rqalpha update-bundle",
            command=[],
            returncode=None,
            stdout="",
            stderr="",
            error="未找到可 import rqalpha 的 Python，跳过 update-bundle。",
            timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
            proxy="",
            failure_category="命令不存在",
            stdout_first_1000="",
            stderr_first_1000="",
        )
        return [command_to_dict(result)]

    attempts: list[tuple[str, dict[str, str]]] = [
        ("无代理", {}),
        (
            "http://127.0.0.1:7897",
            {
                "HTTP_PROXY": "http://127.0.0.1:7897",
                "HTTPS_PROXY": "http://127.0.0.1:7897",
                "ALL_PROXY": "http://127.0.0.1:7897",
            },
        ),
        (
            "http://127.0.0.1:7890",
            {
                "HTTP_PROXY": "http://127.0.0.1:7890",
                "HTTPS_PROXY": "http://127.0.0.1:7890",
                "ALL_PROXY": "http://127.0.0.1:7890",
            },
        ),
    ]

    results: list[dict[str, Any]] = []
    for proxy_name, env_overrides in attempts:
        result = run_command(
            "python -m rqalpha update-bundle",
            [selected_python, "-m", "rqalpha", "update-bundle"],
            timeout=DEFAULT_TIMEOUT_SECONDS,
            env_overrides=env_overrides,
            proxy=proxy_name,
        )
        results.append(command_to_dict(result))
        # RQAlpha 某些失败路径也可能返回 0，因此必须以 bundle 是否真的可用作为停止条件。
        if result.returncode == 0 and detect_bundle().get("usable"):
            break
    return results


def check_proxy_port(port: int, timeout: float = 1.5) -> dict[str, Any]:
    """检查本机代理端口是否可连接。"""

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return {"host": "127.0.0.1", "port": port, "connectable": True, "error": ""}
    except Exception as exc:  # noqa: BLE001 - 连接失败是诊断信息。
        return {"host": "127.0.0.1", "port": port, "connectable": False, "error": f"{type(exc).__name__}: {exc}"}


def build_bundle_commands(selected_python: str, rqalpha_command: dict[str, Any]) -> list[tuple[str, list[str]]]:
    """生成手动和自动诊断需要覆盖的 bundle 获取命令。"""

    commands: list[tuple[str, list[str]]] = []
    if selected_python:
        commands.extend(
            [
                ("python -m rqalpha update-bundle", [selected_python, "-m", "rqalpha", "update-bundle"]),
                ("python -m rqalpha download-bundle", [selected_python, "-m", "rqalpha", "download-bundle"]),
            ]
        )
    selected_cli = rqalpha_command.get("selected_command") or []
    if selected_cli:
        commands.extend(
            [
                ("rqalpha update-bundle", list(selected_cli) + ["update-bundle"]),
                ("rqalpha download-bundle", list(selected_cli) + ["download-bundle"]),
            ]
        )
    return commands


def try_bundle_acquisition(selected_python: str, rqalpha_command: dict[str, Any]) -> list[dict[str, Any]]:
    """尝试 update/download 命令，并对 update-bundle 增加代理尝试。"""

    commands = build_bundle_commands(selected_python, rqalpha_command)
    if not commands:
        result = CommandResult(
            name="bundle acquisition",
            command=[],
            returncode=None,
            stdout="",
            stderr="",
            error="没有可用的 RQAlpha Python 或 rqalpha 命令。",
            timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
            proxy="",
            failure_category="命令不存在",
            stdout_first_1000="",
            stderr_first_1000="",
        )
        return [command_to_dict(result)]

    attempts: list[dict[str, Any]] = []
    proxy_envs: list[tuple[str, dict[str, str]]] = [
        ("无代理", {}),
        (
            "http://127.0.0.1:7897",
            {
                "HTTP_PROXY": "http://127.0.0.1:7897",
                "HTTPS_PROXY": "http://127.0.0.1:7897",
                "ALL_PROXY": "http://127.0.0.1:7897",
            },
        ),
        (
            "http://127.0.0.1:7890",
            {
                "HTTP_PROXY": "http://127.0.0.1:7890",
                "HTTPS_PROXY": "http://127.0.0.1:7890",
                "ALL_PROXY": "http://127.0.0.1:7890",
            },
        ),
    ]

    for name, command in commands:
        if "update-bundle" in name:
            run_plan = proxy_envs
        else:
            run_plan = [("无代理", {})]
        for proxy_name, env_overrides in run_plan:
            result = run_command(
                name,
                command,
                timeout=DEFAULT_TIMEOUT_SECONDS,
                env_overrides=env_overrides,
                proxy=proxy_name,
            )
            attempts.append(command_to_dict(result))
            if detect_bundle().get("usable"):
                return attempts
    return attempts


def command_brief(result: dict[str, Any]) -> str:
    """从命令结果中提取最有用的失败信息。"""

    if result.get("error"):
        return str(result["error"])
    if result.get("stderr"):
        return str(result["stderr"]).strip().splitlines()[-1]
    if result.get("stdout"):
        return str(result["stdout"]).strip().splitlines()[-1]
    return "无输出"


def write_status(payload: dict[str, Any]) -> None:
    """写出机器可读状态。"""

    STATUS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_report(payload: dict[str, Any]) -> None:
    """写出中文 Markdown 报告。"""

    rqalpha = payload["rqalpha"]
    bundle = payload["bundle_after_update"]
    attempts = payload["update_bundle_attempts"]
    project_data = payload["project_data"]
    proxy_checks = payload.get("proxy_checks", [])
    manual_commands = payload.get("manual_commands", [])

    command_returned_zero = any(item.get("returncode") == 0 for item in attempts)
    update_success = bool(bundle.get("usable"))

    lines: list[str] = []
    lines.append("# RQAlpha 环境检测与 Bundle 更新报告")
    lines.append("")
    lines.append(f"生成时间：{payload['generated_at']}")
    lines.append("")

    lines.append("## 一、环境状态")
    lines.append("")
    lines.append(f"- 当前 Python：`{payload['current_python']['executable']}`")
    lines.append(f"- 当前 Python 版本：{payload['current_python']['version_info']}")
    lines.append(f"- rqalpha 是否可 import：{'是' if rqalpha['importable'] else '否'}")
    lines.append(f"- rqalpha 版本：{rqalpha.get('version') or '未检测到'}")
    lines.append(f"- 选用的 RQAlpha Python：`{rqalpha.get('selected_python') or '无'}`")
    lines.append(f"- `python -m rqalpha --help` 是否可运行：{'是' if payload['python_module_help']['available'] else '否'}")
    lines.append(f"- `rqalpha --help` 命令是否可运行：{'是' if payload['rqalpha_command']['available'] else '否'}")
    lines.append("")

    lines.append("## 二、Bundle 状态")
    lines.append("")
    lines.append(f"- 默认 bundle 路径：`{payload['bundle_before_update']['default_bundle_path']}`")
    lines.append(f"- 显式用户 bundle 路径：`{payload['bundle_before_update']['explicit_user_bundle_path']}`")
    lines.append(f"- 项目内 bundle 路径：`{payload['bundle_before_update']['project_bundle_path']}`")
    lines.append(f"- 环境变量 RQALPHA_BUNDLE_PATH：`{payload['bundle_before_update']['env_RQALPHA_BUNDLE_PATH'] or '未设置'}`")
    lines.append(f"- 更新前 bundle 是否可用：{'是' if payload['bundle_before_update']['usable'] else '否'}")
    lines.append(f"- 更新后 bundle 是否可用：{'是' if bundle['usable'] else '否'}")
    lines.append("")
    lines.append("已检查路径：")
    for item in payload["bundle_after_update"].get("checked", []):
        lines.append(
            f"- `{item['path']}`：exists={item['exists']}，is_dir={item['is_dir']}，usable={item['usable']}，缺失={item['missing_required_files']}"
        )
    lines.append("")

    lines.append("## 三、项目内行情缓存")
    lines.append("")
    if project_data.get("exists"):
        lines.append(f"- 已存在：`{project_data['path']}`")
        if "rows" in project_data:
            lines.append(f"- 行数：{project_data['rows']}")
            lines.append(f"- 股票数：{project_data['stock_count']}")
            lines.append(f"- 日期范围：{project_data['min_date']} ~ {project_data['max_date']}")
            lines.append(f"- 最新日覆盖股票数：{project_data['latest_date_stock_count']}")
        elif project_data.get("message"):
            lines.append(f"- 读取说明：{project_data['message']}")
    else:
        lines.append(f"- 未找到：`{project_data['path']}`")
    lines.append("")

    lines.append("## 四、代理检测")
    lines.append("")
    for item in proxy_checks:
        status = "可连接" if item.get("connectable") else "不可连接"
        lines.append(f"- {item.get('host')}:{item.get('port')}：{status}；{item.get('error') or '无错误'}")
    lines.append("")

    lines.append("## 五、手动命令建议")
    lines.append("")
    for item in manual_commands:
        lines.append(f"- `{item}`")
    lines.append("")

    lines.append("## 六、bundle 获取尝试")
    lines.append("")
    lines.append(f"- bundle 获取是否真正成功：{'是' if update_success else '否'}")
    lines.append(f"- 是否出现过 returncode=0：{'是' if command_returned_zero else '否'}")
    lines.append(f"- 尝试后 bundle 是否可用：{'是' if update_success else '否'}")
    if command_returned_zero and not update_success:
        lines.append("- 说明：本机 RQAlpha 在缺少 rqdatac 时会输出失败提示但返回 0；本报告以 bundle 是否可用作为最终成功标准。")
    lines.append("")
    for idx, item in enumerate(attempts, start=1):
        cmd = " ".join(item.get("command") or [])
        lines.append(f"### 尝试 {idx}：{item.get('proxy') or '无代理'}")
        lines.append("")
        lines.append(f"- 命令：`{cmd or '未执行'}`")
        lines.append(f"- timeout：{item.get('timeout_seconds')} 秒")
        lines.append(f"- 代理：{item.get('proxy') or '无'}")
        lines.append(f"- returncode：{item.get('returncode')}")
        lines.append(f"- 失败分类：{item.get('failure_category') or '未分类'}")
        lines.append(f"- 输出摘要：{command_brief(item)}")
        if item.get("stdout_first_1000"):
            lines.append("")
            lines.append("stdout 前 1000 字：")
            lines.append("")
            lines.append("```text")
            lines.append(str(item["stdout_first_1000"]).strip())
            lines.append("```")
        if item.get("stderr_first_1000"):
            lines.append("")
            lines.append("stderr 前 1000 字：")
            lines.append("")
            lines.append("```text")
            lines.append(str(item["stderr_first_1000"]).strip())
            lines.append("```")
        lines.append("")

    lines.append("## 七、失败原因分类")
    lines.append("")
    categories: dict[str, int] = {}
    for item in attempts:
        cat = item.get("failure_category") or "未分类"
        categories[cat] = categories.get(cat, 0) + 1
    for cat, count in sorted(categories.items()):
        lines.append(f"- {cat}：{count} 次")
    lines.append("")

    lines.append("## 八、结论与下一步")
    lines.append("")
    if update_success:
        lines.append("- RQAlpha bundle 当前可用，后续可以尝试运行 `scripts/rqalpha_signal_backtest_adapter.py` 做真实 RQAlpha 回测。")
    else:
        lines.append("- RQAlpha 已检测，但当前 bundle 仍不可用，不能伪造回测结果。")
        lines.append("- 如果失败信息提示缺少 rqdatac，需要先合法安装并配置 RQData/rqdatac，再运行 `python -m rqalpha update-bundle`。")
        lines.append("- 如果只是缺少本地 bundle，也可以尝试 RQAlpha 官方月度包命令：`repos/rqalpha/.venv/bin/python -m rqalpha download-bundle`。")
        lines.append("- 若官方 bundle 长期不可用，可参考 `docs/RQALPHA_LOCAL_BUNDLE_PLAN.md` 设计本地 bundle 转换方案；第一版不能把普通 CSV 直接伪装成完整 bundle。")
    lines.append("")
    lines.append("## 九、边界声明")
    lines.append("")
    lines.append("- 本脚本只做本地 RQAlpha 回测环境检测和 bundle 更新尝试。")
    lines.append("- 不修改 Sequoia-X 核心代码。")
    lines.append("- 不写入 Sequoia-X SQLite 数据库。")
    lines.append("- 不接入自动交易，不做实盘下单，不调用真实账户。")
    lines.append("- 不接 Telegram，不发送任何交易指令。")
    lines.append("")

    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    """主入口：检测环境、尝试 update-bundle，并始终生成报告。"""

    ensure_output_dir()
    try:
        rqalpha = detect_rqalpha_import()
        help_check = check_python_module_help(rqalpha.get("selected_python", ""))
        rqalpha_command = check_rqalpha_command()
        bundle_before = detect_bundle()
        project_data = check_project_data()
        proxy_checks = [check_proxy_port(7897), check_proxy_port(7890)]
        manual_commands = [
            "python -m rqalpha update-bundle",
            "rqalpha update-bundle",
            "python -m rqalpha download-bundle",
            "rqalpha download-bundle",
        ]
        update_attempts = try_bundle_acquisition(rqalpha.get("selected_python", ""), rqalpha_command)
        bundle_after = detect_bundle()

        payload = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
                "telegram": False,
            },
            "current_python": current_python_info(),
            "rqalpha": rqalpha,
            "python_module_help": help_check,
            "rqalpha_command": rqalpha_command,
            "bundle_before_update": bundle_before,
            "project_data": project_data,
            "proxy_checks": proxy_checks,
            "manual_commands": manual_commands,
            "update_bundle_attempts": update_attempts,
            "bundle_after_update": bundle_after,
            "outputs": {
                "status": str(STATUS_PATH),
                "report": str(REPORT_PATH),
            },
        }
        write_status(payload)
        write_report(payload)
        print(f"RQAlpha 环境检测报告已生成：{REPORT_PATH}")
        print(f"RQAlpha 环境检测状态已生成：{STATUS_PATH}")
        if not bundle_after.get("usable"):
            print("RQAlpha bundle 当前不可用，已在报告中写明原因和下一步建议。")
        return 0
    except Exception as exc:  # noqa: BLE001 - 顶层兜底，保证用户看到报告而不是 traceback。
        payload = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
                "telegram": False,
            },
            "current_python": current_python_info(),
            "rqalpha": {"importable": False, "selected_python": "", "version": "", "checks": []},
            "python_module_help": {"available": False, "result": {}},
            "rqalpha_command": {"available": False, "selected_command": [], "checks": []},
            "bundle_before_update": detect_bundle(),
            "project_data": check_project_data(),
            "proxy_checks": [check_proxy_port(7897), check_proxy_port(7890)],
            "manual_commands": [
                "python -m rqalpha update-bundle",
                "rqalpha update-bundle",
                "python -m rqalpha download-bundle",
                "rqalpha download-bundle",
            ],
            "update_bundle_attempts": [],
            "bundle_after_update": detect_bundle(),
            "fatal_error": f"{type(exc).__name__}: {exc}",
            "outputs": {
                "status": str(STATUS_PATH),
                "report": str(REPORT_PATH),
            },
        }
        write_status(payload)
        write_report(payload)
        print(f"RQAlpha 环境检测失败：{payload['fatal_error']}", file=sys.stderr)
        print(f"失败报告已生成：{REPORT_PATH}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
