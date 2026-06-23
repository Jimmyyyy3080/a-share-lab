#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AKQuant 环境检查脚本。

本脚本只检查 AKQuant 研究环境，不运行策略、不连接交易接口、不做实盘下单。
输出：
- outputs/akquant_env_status.json
- outputs/akquant_env_report.md
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
AKQUANT_REPO = PROJECT_ROOT / "repos" / "akquant"
STATUS_JSON = OUTPUT_DIR / "akquant_env_status.json"
REPORT_MD = OUTPUT_DIR / "akquant_env_report.md"


def now_text() -> str:
    """返回统一格式时间。"""

    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def run_import_check(python_bin: Path | str, label: str) -> dict[str, Any]:
    """用指定 Python 检查 akquant 是否可 import。"""

    cmd = [
        str(python_bin),
        "-c",
        "import json, akquant; print(json.dumps({'version': getattr(akquant, '__version__', 'unknown')}))",
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(PROJECT_ROOT),
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
        )
        version = ""
        if proc.returncode == 0 and proc.stdout.strip():
            try:
                version = json.loads(proc.stdout.strip()).get("version", "")
            except Exception:
                version = proc.stdout.strip()
        return {
            "label": label,
            "python": str(python_bin),
            "command": " ".join(cmd),
            "returncode": proc.returncode,
            "importable": proc.returncode == 0,
            "version": version,
            "stdout": proc.stdout[:2000],
            "stderr": proc.stderr[:2000],
        }
    except Exception as exc:  # noqa: BLE001 - 环境检查失败需要写入报告。
        return {
            "label": label,
            "python": str(python_bin),
            "command": " ".join(cmd),
            "returncode": None,
            "importable": False,
            "version": "",
            "stdout": "",
            "stderr": repr(exc),
        }


def build_status() -> dict[str, Any]:
    """构造 AKQuant 环境状态。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    repo_venv_python = AKQUANT_REPO / ".venv" / "bin" / "python"
    candidates: list[tuple[str, Path | str]] = [("current_python", sys.executable)]
    if repo_venv_python.exists():
        candidates.append(("repos_akquant_venv", repo_venv_python))

    import_checks = [run_import_check(path, label) for label, path in candidates]
    best = next((item for item in import_checks if item.get("importable")), None)
    return {
        "generated_at": now_text(),
        "project_root": str(PROJECT_ROOT),
        "akquant_repo_path": str(AKQUANT_REPO),
        "akquant_repo_exists": AKQUANT_REPO.exists(),
        "akquant_pyproject_exists": (AKQUANT_REPO / "pyproject.toml").exists(),
        "akquant_readme_exists": (AKQUANT_REPO / "README.md").exists(),
        "repo_venv_python": str(repo_venv_python),
        "repo_venv_python_exists": repo_venv_python.exists(),
        "import_checks": import_checks,
        "akquant_importable": bool(best),
        "akquant_version": best.get("version", "") if best else "",
        "recommended_python": best.get("python", "") if best else "",
        "project_boundary": {
            "modify_sequoia_core": False,
            "write_sequoia_db": False,
            "auto_trading": False,
            "live_order": False,
            "broker_account": False,
            "daily_report_integration": False,
        },
    }


def write_report(status: dict[str, Any]) -> None:
    """写出 AKQuant 环境检查报告。"""

    STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# AKQuant 环境检查报告",
        "",
        f"- 生成时间：{status['generated_at']}",
        f"- 项目目录：`{status['project_root']}`",
        f"- AKQuant 仓库路径：`{status['akquant_repo_path']}`",
        f"- repos/akquant 是否存在：{'是' if status['akquant_repo_exists'] else '否'}",
        f"- pyproject.toml 是否存在：{'是' if status['akquant_pyproject_exists'] else '否'}",
        f"- README.md 是否存在：{'是' if status['akquant_readme_exists'] else '否'}",
        f"- akquant 是否可 import：{'是' if status['akquant_importable'] else '否'}",
        f"- akquant 版本：{status.get('akquant_version') or '未知'}",
        f"- 推荐 Python：`{status.get('recommended_python') or '无'}`",
        "",
        "## Import 检查明细",
        "",
        "| label | python | importable | version | returncode | stderr 摘要 |",
        "|---|---|---|---|---:|---|",
    ]
    for item in status.get("import_checks", []):
        stderr = str(item.get("stderr") or "").replace("\n", " ")[:300]
        lines.append(
            f"| {item.get('label')} | `{item.get('python')}` | {item.get('importable')} | "
            f"{item.get('version') or ''} | {item.get('returncode')} | {stderr} |"
        )
    lines.extend(
        [
            "",
            "## 说明",
            "",
            "- 本脚本只做 AKQuant 研究环境检查，不运行 AKQuant 回测，不接入日报主流程。",
            "- AKQuant 与 RQAlpha / Sequoia-X 依赖可能不同，建议继续使用独立虚拟环境隔离。",
            "- 本项目当前只做研究报告、观察池和历史验证。",
            "- 不构成投资建议，不做自动交易，不做实盘下单，不调用真实账户。",
        ]
    )
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    """脚本入口。"""

    status = build_status()
    write_report(status)
    print(f"AKQuant 环境检查报告已生成：{REPORT_MD}")
    print(f"AKQuant 环境状态已生成：{STATUS_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
