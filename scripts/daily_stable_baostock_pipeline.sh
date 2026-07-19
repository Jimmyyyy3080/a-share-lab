#!/usr/bin/env bash
# 稳定版每日 A 股更新流水线。
# 主数据源固定使用 baostock + rebuild_target_date_baostock.py；
# 不使用 AkShare/efinance 作为主流程，不修改 Sequoia-X，不写数据库，不做交易。

set -euo pipefail

ROOT_DIR="${A_SHARE_LAB_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
OUTPUT_DIR="${ROOT_DIR}/outputs"
LOG_DIR="${ROOT_DIR}/logs"
CONFIG_FILE="${ROOT_DIR}/config/telegram.env"
LOG_FILE="${LOG_DIR}/stable_daily_$(date +%F).log"
PROBE_JSON="${OUTPUT_DIR}/stable_baostock_latest_probe.json"
STATUS_JSON="${OUTPUT_DIR}/stable_daily_pipeline_status.json"

mkdir -p "${OUTPUT_DIR}" "${LOG_DIR}"
cd "${ROOT_DIR}"

exec > >(tee -a "${LOG_FILE}") 2>&1

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"
}

print_failure_context() {
  local status_file="$1"
  local report_file="$2"
  if [[ -f "${status_file}" ]]; then
    log "失败状态文件：${status_file}"
    "${PYTHON_BIN}" - "${status_file}" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
try:
    data = json.loads(path.read_text(encoding="utf-8"))
except Exception as exc:  # noqa: BLE001
    print(f"无法读取状态 JSON：{type(exc).__name__}: {exc}")
    raise SystemExit(0)

for key in ["status", "success", "error", "reason", "target_date", "summary"]:
    if key in data:
        print(f"- {key}: {data.get(key)}")
for key in ["validate_price_cache", "check_data_freshness"]:
    item = data.get(key)
    if isinstance(item, dict):
        print(f"- {key}.returncode: {item.get('returncode')}")
        stderr = str(item.get("stderr") or "").strip()
        if stderr:
            print(f"- {key}.stderr: {stderr[:1000]}")
PY
  fi
  if [[ -f "${report_file}" ]]; then
    log "失败报告尾部：${report_file}"
    tail -80 "${report_file}" || true
  fi
}

write_status() {
  local status="$1"
  local reason="$2"
  local target_date="${3:-}"
  local report_docx="${4:-}"
  "${PYTHON_BIN}" - "$STATUS_JSON" "$status" "$reason" "$target_date" "$report_docx" "$LOG_FILE" <<'PY'
import json
import sys
from datetime import datetime
from pathlib import Path

path = Path(sys.argv[1])
payload = {
    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "status": sys.argv[2],
    "reason": sys.argv[3],
    "target_date": sys.argv[4],
    "report_docx": sys.argv[5],
    "log_file": sys.argv[6],
    "project_boundary": {
        "modify_sequoia_core": False,
        "write_sequoia_db": False,
        "auto_trading": False,
        "live_order": False,
        "delete_full_cache": False,
        "main_data_source": "baostock",
    },
}
path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
PY
}

if [[ -f "${ROOT_DIR}/.venv/bin/activate" ]]; then
  # shellcheck source=/dev/null
  source "${ROOT_DIR}/.venv/bin/activate"
fi
PYTHON_BIN="${PYTHON_BIN:-python}"
export PYTHONUNBUFFERED=1
if [[ -f "${CONFIG_FILE}" ]]; then
  set -a
  # shellcheck source=/dev/null
  source "${CONFIG_FILE}"
  set +a
fi

log "稳定版 baostock 日常流水线启动。"
log "工作目录：${ROOT_DIR}"
log "日志文件：${LOG_FILE}"
log "Python：$(${PYTHON_BIN} --version 2>&1)"

if ! "${PYTHON_BIN}" -c 'import exchange_calendars' >/dev/null 2>&1; then
  log "运行环境缺少 exchange_calendars，无法可靠判断交易日，停止自动流水线。"
  write_status "failed" "exchange_calendars missing in pipeline interpreter" "" ""
  exit 1
fi

probe_latest_baostock_date() {
  "${PYTHON_BIN}" - "$PROBE_JSON" <<'PY'
import contextlib
import io
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

out = Path(sys.argv[1])
probe_codes = ["sh.600000", "sz.000001", "sh.000001"]
start = (date.today() - timedelta(days=14)).isoformat()
end = date.today().isoformat()
results = []
max_date = ""
error = ""

try:
    import baostock as bs

    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        login = bs.login()
    if getattr(login, "error_code", "1") != "0":
        error = f"baostock 登录失败：{getattr(login, 'error_msg', '')}"
    else:
        try:
            for code in probe_codes:
                dates = []
                try:
                    rs = bs.query_history_k_data_plus(
                        code,
                        "date,code,open,high,low,close,volume,amount",
                        start_date=start,
                        end_date=end,
                        frequency="d",
                        adjustflag="3",
                    )
                    if getattr(rs, "error_code", "1") == "0":
                        while rs.next():
                            row = dict(zip(rs.fields, rs.get_row_data()))
                            if row.get("date"):
                                dates.append(row["date"])
                    else:
                        results.append({
                            "code": code,
                            "status": "failed",
                            "latest_date": "",
                            "dates": [],
                            "error": getattr(rs, "error_msg", ""),
                        })
                        continue
                    latest = max(dates) if dates else ""
                    if latest:
                        max_date = max(max_date, latest)
                    results.append({
                        "code": code,
                        "status": "success" if dates else "empty",
                        "latest_date": latest,
                        "dates": dates,
                        "error": "",
                    })
                except Exception as exc:  # noqa: BLE001
                    results.append({"code": code, "status": "failed", "latest_date": "", "dates": [], "error": repr(exc)})
        finally:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                bs.logout()
except Exception as exc:  # noqa: BLE001
    error = f"{type(exc).__name__}: {exc}"

payload = {
    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "start_date": start,
    "end_date": end,
    "probe_codes": probe_codes,
    "latest_available_trade_date": max_date,
    "results": results,
    "error": error,
    "adjustflag": "3",
    "adjust_flag": "unadjusted",
    "project_boundary": {
        "modify_sequoia_core": False,
        "write_sequoia_db": False,
        "auto_trading": False,
        "live_order": False,
    },
}
out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
print(max_date)
PY
}

cache_latest_effective_date() {
  "${PYTHON_BIN}" - <<'PY'
import json
from pathlib import Path

path = Path("outputs/data_freshness.json")
if not path.exists():
    raise SystemExit(0)
try:
    data = json.loads(path.read_text(encoding="utf-8"))
except Exception:
    raise SystemExit(0)
cache = data.get("full_market_cache") or {}
print(cache.get("latest_trade_date") or "")
PY
}

cache_latest_effective_count() {
  "${PYTHON_BIN}" - <<'PY'
import json
from pathlib import Path

path = Path("outputs/data_freshness.json")
if not path.exists():
    raise SystemExit(0)
try:
    data = json.loads(path.read_text(encoding="utf-8"))
except Exception:
    raise SystemExit(0)
cache = data.get("full_market_cache") or {}
print(cache.get("latest_trade_date_stock_count") or 0)
PY
}

BAOSTOCK_PROBE_DATE="$(probe_latest_baostock_date)"
CACHE_LATEST_DATE="$(cache_latest_effective_date)"
CACHE_LATEST_COUNT="$(cache_latest_effective_count)"
TARGET_DATE=""
REBUILD_NEEDED=1
TARGET_SOURCE="baostock_probe"

if [[ -n "${BAOSTOCK_PROBE_DATE}" ]]; then
  TARGET_DATE="${BAOSTOCK_PROBE_DATE}"
  log "baostock 最新可用交易日：${TARGET_DATE}"
  if [[ -n "${CACHE_LATEST_DATE}" && "${BAOSTOCK_PROBE_DATE}" < "${CACHE_LATEST_DATE}" ]]; then
    TARGET_DATE="${CACHE_LATEST_DATE}"
    TARGET_SOURCE="cache_latest_effective_date"
    REBUILD_NEEDED=0
    log "baostock 探测日期 ${BAOSTOCK_PROBE_DATE} 早于缓存最新有效交易日 ${CACHE_LATEST_DATE}，使用缓存最新有效交易日生成日报。"
  fi
else
  log "baostock 盘中未返回新日线；探测文件：${PROBE_JSON}"
  if [[ -n "${CACHE_LATEST_DATE}" ]]; then
    TARGET_DATE="${CACHE_LATEST_DATE}"
    TARGET_SOURCE="cache_latest_effective_date"
    REBUILD_NEEDED=0
    log "使用缓存最新有效交易日 ${TARGET_DATE} 生成日报，覆盖股票数：${CACHE_LATEST_COUNT}"
  else
    log "baostock 探测未返回最新可用交易日，且 outputs/data_freshness.json 中没有缓存最新有效交易日，退出。"
    write_status "skipped" "baostock probe empty and cache latest effective date missing" "" ""
    exit 0
  fi
fi

if [[ -n "${CACHE_LATEST_DATE}" && "${TARGET_DATE}" == "${CACHE_LATEST_DATE}" ]]; then
  REBUILD_NEEDED=0
  if [[ "${TARGET_SOURCE}" == "baostock_probe" ]]; then
    log "目标日 ${TARGET_DATE} 已等于缓存最新有效交易日，跳过 rebuild，直接进入校验和日报生成。"
  fi
fi

if [[ "${REBUILD_NEEDED}" == "1" ]]; then
  log "开始用 rebuild_target_date_baostock.py 重建目标日：${TARGET_DATE}"
  log "执行命令：PYTHONUNBUFFERED=1 ${PYTHON_BIN} -u scripts/rebuild_target_date_baostock.py --target-date ${TARGET_DATE} --resume --sleep 0.2 --request-timeout ${BAOSTOCK_REQUEST_TIMEOUT:-45}"
  set +e
  "${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/rebuild_target_date_baostock.py" --target-date "${TARGET_DATE}" --resume --sleep 0.2 --request-timeout "${BAOSTOCK_REQUEST_TIMEOUT:-45}"
  REBUILD_RC=$?
  set -e
  if [[ "${REBUILD_RC}" -ne 0 ]]; then
    log "目标日重建脚本返回失败，退出码：${REBUILD_RC}；历史缓存不会被清空。"
    print_failure_context "${OUTPUT_DIR}/rebuild_target_date_status.json" "${OUTPUT_DIR}/rebuild_target_date_report.md"
    write_status "failed" "rebuild_target_date_baostock.py failed" "${TARGET_DATE}" ""
    exit 1
  fi
  log "目标日重建脚本成功完成：${TARGET_DATE}"
else
  log "跳过 rebuild：目标日 ${TARGET_DATE} 已由本地全市场缓存覆盖。"
fi

log "刷新证券主数据，供退市、上市与代码变更缺口分类使用。"
if ! "${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/sync_security_master.py"; then
  log "证券主数据刷新失败，不能可靠解释目标日缺失证券。"
  write_status "failed" "sync_security_master.py failed" "${TARGET_DATE}" ""
  exit 1
fi

log "扫描最近 10 个交易日的历史覆盖缺口（失败时保留原可信缓存）。"
set +e
"${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/repair_recent_daily_coverage.py" \
  --scan-recent-sessions 10 \
  --history-offset 30 \
  --batch-size 300 \
  --max-retry 6000
RECENT_REPAIR_RC=$?
set -e
if [[ "${RECENT_REPAIR_RC}" -eq 0 ]]; then
  log "最近交易日日线覆盖复核完成。"
else
  log "最近交易日日线覆盖仍有未解释缺口，退出码：${RECENT_REPAIR_RC}；正式缓存未被残缺分区覆盖。"
  write_status "failed" "repair_recent_daily_coverage.py failed" "${TARGET_DATE}" ""
  exit 1
fi

log "运行价格校验 validate_price_cache.py..."
log "执行命令：PYTHONUNBUFFERED=1 ${PYTHON_BIN} -u scripts/validate_price_cache.py"
set +e
"${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/validate_price_cache.py"
VALIDATE_RC=$?
set -e
if [[ "${VALIDATE_RC}" -ne 0 ]]; then
  log "价格校验失败，退出码：${VALIDATE_RC}，不生成日报。"
  print_failure_context "${OUTPUT_DIR}/price_cache_validation.json" "${OUTPUT_DIR}/price_cache_validation.md"
  write_status "failed" "validate_price_cache.py failed" "${TARGET_DATE}" ""
  exit 1
fi
log "价格校验通过。"

log "运行数据新鲜度检查 check_data_freshness.py..."
log "执行命令：PYTHONUNBUFFERED=1 ${PYTHON_BIN} -u scripts/check_data_freshness.py"
set +e
"${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/check_data_freshness.py"
FRESHNESS_RC=$?
set -e
if [[ "${FRESHNESS_RC}" -ne 0 ]]; then
  log "数据新鲜度检查失败，退出码：${FRESHNESS_RC}，不生成日报。"
  print_failure_context "${OUTPUT_DIR}/data_freshness.json" "${OUTPUT_DIR}/data_freshness.md"
  write_status "failed" "check_data_freshness.py failed" "${TARGET_DATE}" ""
  exit 1
fi
log "数据新鲜度检查完成。"

CHECK_RESULT="$("${PYTHON_BIN}" - "$TARGET_DATE" <<'PY'
import json
import sys
from pathlib import Path

target = sys.argv[1]
validation = json.loads(Path("outputs/price_cache_validation.json").read_text(encoding="utf-8"))
freshness = json.loads(Path("outputs/data_freshness.json").read_text(encoding="utf-8"))
cache = freshness.get("full_market_cache") or {}
ok = bool(validation.get("is_valid")) and cache.get("latest_trade_date") == target
print(json.dumps({
    "ok": ok,
    "price_valid": bool(validation.get("is_valid")),
    "latest_effective_date": cache.get("latest_trade_date") or "",
    "latest_effective_count": cache.get("latest_trade_date_stock_count") or 0,
    "coverage_threshold": cache.get("coverage_threshold") or 0,
}, ensure_ascii=False))
PY
)"
log "验收结果：${CHECK_RESULT}"

CAN_REPORT="$("${PYTHON_BIN}" - "${CHECK_RESULT}" <<'PY'
import json
import sys
print("1" if json.loads(sys.argv[1]).get("ok") else "0")
PY
)"
if [[ "${CAN_REPORT}" != "1" ]]; then
  log "价格校验未通过或最新有效日未等于目标日，不生成日报。"
  write_status "skipped" "price valid false or latest effective date != target" "${TARGET_DATE}" ""
  exit 0
fi

log "验收通过，开始生成精简 Word 日报。"
if ! SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" "${ROOT_DIR}/scripts/daily_a_share_report.sh"; then
  log "精简日报生成失败。"
  write_status "failed" "daily_a_share_report.sh failed" "${TARGET_DATE}" ""
  exit 1
fi

REPORT_DOCX="${OUTPUT_DIR}/a_share_daily_report_$(date +%F).docx"
if [[ -f "${REPORT_DOCX}" ]]; then
  log "精简 Word 日报已生成：${REPORT_DOCX}"
else
  log "日报流程返回成功，但未找到预期 Word 文件：${REPORT_DOCX}，不发送 Telegram。"
  write_status "failed" "report docx missing after daily_a_share_report.sh" "${TARGET_DATE}" "${REPORT_DOCX}"
  exit 1
fi

log "开始更新真实概念板块归属（a-stock-data / 东财 slist，失败不影响日报和 Telegram）。"
set +e
"${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/import_eastmoney_concept_boards.py" --interval 0.35 --flush-every 200
CONCEPT_RC=$?
set -e
if [[ "${CONCEPT_RC}" -eq 0 ]]; then
  log "真实概念板块归属已更新：${OUTPUT_DIR}/eastmoney_concept_membership.csv"
else
  log "真实概念板块归属更新失败，退出码：${CONCEPT_RC}；可视化将继续使用上一次成功缓存。"
fi

log "基于可信全市场日线更新 AKQuant 横截面因子。"
if ! "${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/akquant_factor_adapter.py"; then
  log "AKQuant 因子更新失败，不允许继续沿用旧因子。"
  write_status "failed" "akquant_factor_adapter.py failed" "${TARGET_DATE}" "${REPORT_DOCX}"
  exit 1
fi

log "开始构建包含当前因子的可视化工作台数据。"
if ! "${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/build_visual_dashboard_data.py"; then
  log "可视化工作台数据构建失败，不允许智能体股票池沿用旧截面。"
  write_status "failed" "build_visual_dashboard_data.py failed" "${TARGET_DATE}" "${REPORT_DOCX}"
  exit 1
fi
log "可视化工作台数据已更新：${OUTPUT_DIR}/visual_dashboard_data.json；页面：${ROOT_DIR}/web/a_share_dashboard.html"

log "基于当前可视化截面生成智能体标准股票池。"
if ! "${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/build_agent_stock_pool.py"; then
  log "智能体标准股票池生成失败，不允许 QQ 继续读取旧股票池。"
  write_status "failed" "build_agent_stock_pool.py failed" "${TARGET_DATE}" "${REPORT_DOCX}"
  exit 1
fi

if [[ "${SKIP_TELEGRAM:-0}" == "1" ]]; then
  log "SKIP_TELEGRAM=1，稳定流水线跳过 Telegram 推送。"
elif [[ -f "${REPORT_DOCX}" ]]; then
  log "开始发送 Telegram 稳定日报通知和 Word 附件..."
  set +e
  "${PYTHON_BIN}" -u "${ROOT_DIR}/scripts/send_daily_report_telegram.py" \
    --date "$(date +%F)" \
    --target-date "${TARGET_DATE}" \
    --docx "${REPORT_DOCX}" \
    --status-output "${OUTPUT_DIR}/telegram_stable_daily_status_$(date +%F).json"
  TELEGRAM_RC=$?
  set -e
  if [[ "${TELEGRAM_RC}" -eq 0 ]]; then
    log "Telegram 稳定日报推送成功。"
  else
    log "Telegram 稳定日报推送失败，退出码：${TELEGRAM_RC}；本地日报已生成，不影响本次流程成功。"
    if [[ -f "${OUTPUT_DIR}/telegram_stable_daily_status_$(date +%F).json" ]]; then
      log "Telegram 推送状态：$(cat "${OUTPUT_DIR}/telegram_stable_daily_status_$(date +%F).json")"
    fi
  fi
else
  log "未找到 Word 日报，跳过 Telegram 推送。"
fi
write_status "success" "stable baostock pipeline complete" "${TARGET_DATE}" "${REPORT_DOCX}"
log "稳定版 baostock 日常流水线完成。"
