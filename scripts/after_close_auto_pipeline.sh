#!/usr/bin/env bash
# 收盘后自动尝试流水线。
# 本脚本只做行情缓存补缺、研究报告生成和本地回测验证；不接入自动交易，不做实盘下单，不调用真实账户。

set -euo pipefail

ROOT_DIR="/Users/chenliangyuan/Desktop/ai-butler/a-share-lab"
OUTPUT_DIR="${ROOT_DIR}/outputs"
LOG_DIR="${ROOT_DIR}/logs"
STATUS_JSON="${OUTPUT_DIR}/after_close_auto_status.json"
PROBE_JSON="${OUTPUT_DIR}/after_close_baostock_probe.json"
COVERAGE_JSON="${OUTPUT_DIR}/after_close_coverage_status.json"
CONFIG_FILE="${ROOT_DIR}/config/telegram.env"
TARGET_DATE=""
FORCE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target-date)
      TARGET_DATE="${2:-}"
      shift 2
      ;;
    --force)
      FORCE=1
      shift
      ;;
    *)
      echo "未知参数：$1"
      exit 2
      ;;
  esac
done

mkdir -p "${OUTPUT_DIR}" "${LOG_DIR}"
cd "${ROOT_DIR}"

LOG_FILE="${LOG_DIR}/after_close_auto_$(date +%F_%H%M).log"
exec > >(tee -a "${LOG_FILE}") 2>&1

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"
}

if [[ -f "${ROOT_DIR}/.venv/bin/activate" ]]; then
  # shellcheck source=/dev/null
  source "${ROOT_DIR}/.venv/bin/activate"
fi

PYTHON_BIN="${PYTHON_BIN:-python}"
TODAY="$(date +%F)"

write_status() {
  local status="$1"
  local reason="$2"
  local report_docx="${3:-}"
  "${PYTHON_BIN}" - "$STATUS_JSON" "$status" "$reason" "$TARGET_DATE" "$report_docx" "$LOG_FILE" <<'PY'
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
        "broker_account": False,
    },
}
path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
PY
}

probe_target_date() {
  REQUESTED_TARGET_DATE="${TARGET_DATE}" "${PYTHON_BIN}" - "$PROBE_JSON" <<'PY'
import json
import os
import sys
import contextlib
import io
from datetime import date, datetime, timedelta
from pathlib import Path

probe_path = Path(sys.argv[1])
requested = os.environ.get("REQUESTED_TARGET_DATE", "").strip()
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
                        error_text = getattr(rs, "error_msg", "")
                        results.append({"code": code, "status": "failed", "dates": [], "latest_date": "", "error": error_text})
                        continue
                    latest = max(dates) if dates else ""
                    if latest:
                        max_date = max(max_date, latest)
                    results.append({"code": code, "status": "success" if dates else "empty", "dates": dates, "latest_date": latest, "error": ""})
                except Exception as exc:  # noqa: BLE001
                    results.append({"code": code, "status": "failed", "dates": [], "latest_date": "", "error": repr(exc)})
        finally:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                bs.logout()
except Exception as exc:  # noqa: BLE001
    error = f"{type(exc).__name__}: {exc}"

def previous_weekday(value: date) -> str:
    current = value
    while current.weekday() >= 5:
        current -= timedelta(days=1)
    if current == value and datetime.now().time() < datetime.strptime("15:30", "%H:%M").time():
        current -= timedelta(days=1)
        while current.weekday() >= 5:
            current -= timedelta(days=1)
    return current.isoformat()

target = requested or previous_weekday(date.today())
target_available = any(target in item.get("dates", []) for item in results)
payload = {
    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "requested_target_date": requested,
    "target_date": target,
    "start_date": start,
    "end_date": end,
    "probe_codes": probe_codes,
    "baostock_max_date": max_date,
    "target_available": target_available,
    "results": results,
    "error": error,
    "adjustflag": "3",
    "adjust_flag": "unadjusted",
    "project_boundary": {
        "modify_sequoia_core": False,
        "write_sequoia_db": False,
        "auto_trading": False,
        "live_order": False,
        "broker_account": False,
    },
}
probe_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
print(target)
PY
}

read_probe_field() {
  local field="$1"
  "${PYTHON_BIN}" - "$PROBE_JSON" "$field" <<'PY'
import json
import sys
from pathlib import Path
d = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
value = d.get(sys.argv[2])
if isinstance(value, bool):
    print("1" if value else "0")
else:
    print(value or "")
PY
}

status_already_success() {
  [[ -f "${STATUS_JSON}" ]] || return 1
  "${PYTHON_BIN}" - "$STATUS_JSON" "$TARGET_DATE" <<'PY'
import json
import sys
from pathlib import Path
path = Path(sys.argv[1])
target = sys.argv[2]
try:
    data = json.loads(path.read_text(encoding="utf-8"))
except Exception:
    raise SystemExit(1)
if data.get("target_date") == target and data.get("status") == "success" and data.get("report_docx"):
    raise SystemExit(0)
raise SystemExit(1)
PY
}

coverage_ok_for_target() {
  "${PYTHON_BIN}" - "$ROOT_DIR/outputs/data_freshness.json" "$TARGET_DATE" "$COVERAGE_JSON" <<'PY'
import json
import sys
from pathlib import Path
path = Path(sys.argv[1])
target = sys.argv[2]
out_path = Path(sys.argv[3])
data = json.loads(path.read_text(encoding="utf-8"))
cache = data.get("full_market_cache") or {}
threshold = int(cache.get("coverage_threshold") or 4500)
coverage = 0
for item in cache.get("recent_10_date_coverage") or []:
    if item.get("date") == target:
        coverage = int(item.get("stock_count") or 0)
        break
ok = coverage >= threshold
payload = {
    "ok": ok,
    "target_date": target,
    "target_coverage": coverage,
    "threshold": threshold,
    "latest_effective_date": cache.get("latest_trade_date") or "",
    "latest_effective_coverage": cache.get("latest_trade_date_stock_count") or 0,
    "stock_count": cache.get("stock_count") or 0,
}
out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(payload, ensure_ascii=False))
raise SystemExit(0 if ok else 1)
PY
}

send_telegram_notification() {
  local report_docx="$1"
  [[ -f "${CONFIG_FILE}" ]] || { log "Telegram 配置不存在，跳过完成通知。"; return 0; }

  # shellcheck disable=SC1090
  set -a
  source "${CONFIG_FILE}"
  set +a

  if [[ -z "${TELEGRAM_BOT_TOKEN:-}" || -z "${TELEGRAM_CHAT_ID:-}" ]]; then
    log "Telegram token/chat_id 未配置，跳过完成通知。"
    return 0
  fi

  local message_file="${OUTPUT_DIR}/after_close_auto_telegram_message.txt"
  "${PYTHON_BIN}" - "$message_file" "$TARGET_DATE" "$report_docx" "$LOG_FILE" <<'PY'
import json
import sys
from pathlib import Path

message_path = Path(sys.argv[1])
target_date = sys.argv[2]
report_docx = sys.argv[3]
log_file = sys.argv[4]
root = Path("/Users/chenliangyuan/Desktop/ai-butler/a-share-lab")

coverage = 0
try:
    freshness = json.loads((root / "outputs/data_freshness.json").read_text(encoding="utf-8"))
    cache = freshness.get("full_market_cache") or {}
    for item in cache.get("recent_10_date_coverage") or []:
        if item.get("date") == target_date:
            coverage = int(item.get("stock_count") or 0)
            break
except Exception:
    pass

a_count = 0
try:
    import pandas as pd
    signals = pd.read_csv(root / "outputs/professional_signals.csv")
    a_count = int((signals.get("professional_level") == "A 级重点观察").sum())
except Exception:
    pass

cum_return = "未知"
max_drawdown = "未知"
try:
    local_bt = json.loads((root / "outputs/local_signal_portfolio_backtest_status.json").read_text(encoding="utf-8"))
    metrics = local_bt.get("metrics") or {}
    if metrics.get("cumulative_return") is not None:
        cum_return = f"{metrics['cumulative_return']:.2%}"
    if metrics.get("max_drawdown") is not None:
        max_drawdown = f"{metrics['max_drawdown']:.2%}"
except Exception:
    pass

message = "\n".join([
    "A 股观察池/研究报告已生成",
    f"数据截止日：{target_date}",
    f"缓存覆盖股票数量：{coverage}",
    f"A 级重点观察数量：{a_count}",
    f"本地组合回测累计收益：{cum_return}",
    f"本地组合回测最大回撤：{max_drawdown}",
    f"Word 报告路径：{report_docx}",
    f"日志路径：{log_file}",
    "",
    "说明：本通知仅表示研究报告和观察池已生成，不构成投资建议，不做自动交易，不做实盘下单。",
])
message_path.write_text(message, encoding="utf-8")
PY

  local curl_proxy_args=()
  if [[ -n "${HTTPS_PROXY:-}" ]]; then
    curl_proxy_args=(--proxy "${HTTPS_PROXY}")
  elif [[ -n "${HTTP_PROXY:-}" ]]; then
    curl_proxy_args=(--proxy "${HTTP_PROXY}")
  fi

  if curl --silent --show-error --fail \
    "${curl_proxy_args[@]}" \
    -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
    -F "chat_id=${TELEGRAM_CHAT_ID}" \
    -F "text=<${message_file}" \
    -o "${OUTPUT_DIR}/after_close_auto_telegram_response_${TODAY}.json"; then
    log "Telegram 完成通知已发送。"
  else
    log "Telegram 完成通知发送失败；主流程结果已保留。"
  fi
}

log "开始收盘后自动尝试流水线。"
log "项目目录：${ROOT_DIR}"
log "日志文件：${LOG_FILE}"
log "Python：$(${PYTHON_BIN} --version 2>&1)"
log "force：${FORCE}"

TARGET_DATE="$(probe_target_date)"
TARGET_AVAILABLE="$(read_probe_field target_available)"
BAOSTOCK_MAX_DATE="$(read_probe_field baostock_max_date)"
log "目标交易日：${TARGET_DATE}"
log "baostock 探测最大日期：${BAOSTOCK_MAX_DATE:-未知}"
log "目标日期是否已可返回：$([[ "${TARGET_AVAILABLE}" == "1" ]] && echo "是" || echo "否")"

if [[ "${FORCE}" != "1" ]] && status_already_success; then
  log "目标日期 ${TARGET_DATE} 已成功生成过报告，本次自动触发直接退出。使用 --force 可强制重跑。"
  exit 0
fi

if [[ "${TARGET_AVAILABLE}" != "1" ]]; then
  REASON="baostock 单股探测尚未返回目标日期 ${TARGET_DATE} 数据，本次不运行全市场更新。"
  log "${REASON}"
  write_status "probe_not_ready" "${REASON}" ""
  exit 0
fi

log "开始用 baostock 只补目标日期缺失股票。"
UPDATE_ARGS=(--source baostock --target-date "${TARGET_DATE}" --days 3 --resume --only-missing-target-date)
if [[ -n "${AFTER_CLOSE_UPDATE_LIMIT:-}" ]]; then
  UPDATE_ARGS+=(--limit "${AFTER_CLOSE_UPDATE_LIMIT}")
  log "检测到 AFTER_CLOSE_UPDATE_LIMIT=${AFTER_CLOSE_UPDATE_LIMIT}，本次仅用于限制测试规模。"
fi
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/update_market_daily_fast.py" "${UPDATE_ARGS[@]}"

log "开始检查数据新鲜度。"
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/check_data_freshness.py"

COVERAGE_INFO="$(coverage_ok_for_target || true)"
if [[ -f "${COVERAGE_JSON}" ]]; then
  COVERAGE_INFO="$(cat "${COVERAGE_JSON}")"
fi
log "目标日覆盖判断：$(echo "${COVERAGE_INFO}" | tr '\n' ' ')"
COVERAGE_OK="$("${PYTHON_BIN}" - "$COVERAGE_JSON" <<'PY'
import json
import sys
from pathlib import Path
path = Path(sys.argv[1])
info = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
print("1" if info.get("ok") else "0")
PY
)"
if [[ "${COVERAGE_OK}" != "1" ]]; then
  REASON="目标日期 ${TARGET_DATE} 覆盖股票数尚未达到全市场有效阈值，暂不生成日报。"
  log "${REASON}"
  write_status "coverage_incomplete" "${REASON}" ""
  exit 0
fi

log "目标日期覆盖已达标，开始生成完整日报（跳过 Telegram，Sequoia-X 离线安全模式）。"
if SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" "${ROOT_DIR}/scripts/daily_a_share_report.sh"; then
  log "日报生成完成。"
else
  REASON="日报生成失败，请查看日志。"
  log "${REASON}"
  write_status "report_failed" "${REASON}" ""
  exit 0
fi

REPORT_DOCX="${ROOT_DIR}/outputs/a_share_daily_report_${TODAY}.docx"
if [[ ! -f "${REPORT_DOCX}" ]]; then
  REPORT_DOCX="$(ls -t "${ROOT_DIR}"/outputs/a_share_daily_report_*.docx 2>/dev/null | head -1 || true)"
fi

log "开始运行 RQAlpha / 本地组合回测 pipeline（失败不影响主流程）。"
if NO_OPEN=1 RQALPHA_UPDATE_BUNDLE_TIMEOUT="${RQALPHA_UPDATE_BUNDLE_TIMEOUT:-30}" "${ROOT_DIR}/scripts/run_rqalpha_backtest_pipeline.sh"; then
  log "RQAlpha / 本地组合回测 pipeline 已完成。"
else
  log "RQAlpha / 本地组合回测 pipeline 失败；日报结果已保留。"
fi

write_status "success" "目标日期数据覆盖达标，日报和回测流水线已执行。" "${REPORT_DOCX}"
send_telegram_notification "${REPORT_DOCX}"

log "收盘后自动流水线完成。"
log "输出路径："
log "- Word 日报：${REPORT_DOCX}"
log "- 数据新鲜度报告：${ROOT_DIR}/outputs/data_freshness.md"
log "- 极速更新报告：${ROOT_DIR}/outputs/daily_fast_update_report.md"
log "- 本地组合回测报告：${ROOT_DIR}/outputs/local_signal_portfolio_backtest.md"
log "- 状态文件：${STATUS_JSON}"
log "- 日志文件：${LOG_FILE}"
log "边界声明：不构成投资建议，不做自动交易，不做实盘下单，不调用真实账户。"
