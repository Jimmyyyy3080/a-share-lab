#!/usr/bin/env bash
# A股每日复盘与量化选股报告主流程。
# 当前版本只做研究报告生成和 Telegram 文件推送，不做自动交易，不做实盘下单。

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG_FILE="${ROOT_DIR}/config/telegram.env"
HERMES_CONFIG_FILE="${ROOT_DIR}/config/hermes.env"
OUTPUT_DIR="${ROOT_DIR}/outputs"
TODAY="$(date +%F)"
PYTHON_BIN="${PYTHON_BIN:-${ROOT_DIR}/.venv/bin/python}"
FULL_REPORT=0

for arg in "$@"; do
  case "${arg}" in
    --full-report)
      FULL_REPORT=1
      ;;
    -h|--help)
      cat <<'EOF'
用法：scripts/daily_a_share_report.sh [--full-report]

默认生成 5-8 页目标的精简 Word 日报：
  outputs/a_share_daily_report_日期.docx

可选参数：
  --full-report    生成完整版 Word：
                   outputs/a_share_daily_report_full_日期.docx
EOF
      exit 0
      ;;
    *)
      printf '错误：未知参数：%s\n' "${arg}" >&2
      exit 1
      ;;
  esac
done

SEQUOIA_MD="${OUTPUT_DIR}/sequoia_result.md"
SEQUOIA_CSV="${OUTPUT_DIR}/sequoia_result.csv"
SEQUOIA_ENRICHED_MD="${OUTPUT_DIR}/sequoia_result_enriched.md"
SEQUOIA_ENRICHED_CSV="${OUTPUT_DIR}/sequoia_result_enriched.csv"
TECHNICAL_FACTORS_MD="${OUTPUT_DIR}/technical_factor_scores.md"
TECHNICAL_FACTORS_CSV="${OUTPUT_DIR}/technical_factor_scores.csv"
CHAN_STRUCTURE_MD="${OUTPUT_DIR}/chan_structure_scores.md"
CHAN_STRUCTURE_CSV="${OUTPUT_DIR}/chan_structure_scores.csv"
CACHE_CANDIDATES_MD="${OUTPUT_DIR}/cache_based_candidates.md"
CACHE_CANDIDATES_CSV="${OUTPUT_DIR}/cache_based_candidates.csv"
FINAL_WATCHLIST_MD="${OUTPUT_DIR}/final_watchlist.md"
FINAL_WATCHLIST_CSV="${OUTPUT_DIR}/final_watchlist.csv"
PROFESSIONAL_SIGNALS_MD="${OUTPUT_DIR}/professional_signals.md"
PROFESSIONAL_SIGNALS_CSV="${OUTPUT_DIR}/professional_signals.csv"
SIGNAL_FORWARD_MD="${OUTPUT_DIR}/signal_forward_return_analysis.md"
SIGNAL_FORWARD_CSV="${OUTPUT_DIR}/signal_forward_return_analysis.csv"
RQALPHA_BACKTEST_REPORT="${OUTPUT_DIR}/rqalpha_backtest_report.md"
RQALPHA_BACKTEST_STATUS="${OUTPUT_DIR}/rqalpha_backtest_status.json"
LOCAL_SIGNAL_BACKTEST_MD="${OUTPUT_DIR}/local_signal_portfolio_backtest.md"
LOCAL_SIGNAL_BACKTEST_STATUS="${OUTPUT_DIR}/local_signal_portfolio_backtest_status.json"
DAILY_STRATEGY_OBSERVATION_MD="${OUTPUT_DIR}/daily_strategy_observation.md"
DAILY_STRATEGY_OBSERVATION_JSON="${OUTPUT_DIR}/daily_strategy_observation.json"
PAPER_TRADING_REPORT_MD="${OUTPUT_DIR}/paper_trading_report.md"
PAPER_TRADING_SIGNALS_CSV="${OUTPUT_DIR}/paper_trading_signals.csv"
PRICE_VALIDATION_MD="${OUTPUT_DIR}/price_cache_validation.md"
PRICE_VALIDATION_CSV="${OUTPUT_DIR}/price_cache_validation.csv"
PRICE_VALIDATION_JSON="${OUTPUT_DIR}/price_cache_validation.json"
DATABASE_INSPECTION_MD="${OUTPUT_DIR}/database_inspection.md"
DATA_FRESHNESS_MD="${OUTPUT_DIR}/data_freshness.md"
DATA_FRESHNESS_JSON="${OUTPUT_DIR}/data_freshness.json"
UPDATE_MARKET_DATA_LOG="${OUTPUT_DIR}/update_market_data_log.md"
FULL_MARKET_UPDATE_LOG="${OUTPUT_DIR}/full_market_update_log.md"
MARKET_NEWS_MD="${OUTPUT_DIR}/market_news_${TODAY}.md"
REPORT_MD="${OUTPUT_DIR}/a_share_daily_report_${TODAY}.md"
REPORT_DOCX="${OUTPUT_DIR}/a_share_daily_report_${TODAY}.docx"
if [[ "${FULL_REPORT}" == "1" ]]; then
  REPORT_MD="${OUTPUT_DIR}/a_share_daily_report_full_${TODAY}.md"
  REPORT_DOCX="${OUTPUT_DIR}/a_share_daily_report_full_${TODAY}.docx"
fi
HERMES_UNAVAILABLE=0
HERMES_UNAVAILABLE_REASON=""
HERMES_PROMPT_FILE="${OUTPUT_DIR}/hermes_prompt_${TODAY}.txt"
HERMES_ERROR_FILE="${OUTPUT_DIR}/hermes_error_${TODAY}.log"
HERMES_ERROR_LATEST="${OUTPUT_DIR}/hermes_error.log"
HERMES_RAW_FILE="${OUTPUT_DIR}/hermes_raw_${TODAY}.md"
TELEGRAM_RESPONSE_FILE="${OUTPUT_DIR}/telegram_response_${TODAY}.json"

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"
}

fail() {
  log "错误：$*"
  exit 1
}

cd "${ROOT_DIR}"
mkdir -p "${OUTPUT_DIR}"

if [[ ! -f "${CONFIG_FILE}" ]]; then
  fail "缺少配置文件：${CONFIG_FILE}，请从 config/telegram.env.example 复制并填写。"
fi

ENV_HERMES_BIN="${HERMES_BIN:-}"
ENV_HERMES_SKILL="${HERMES_SKILL:-}"

# 加载 Telegram token、chat id 和代理设置。文件中不要写 shell 命令。
set -a
# shellcheck source=/dev/null
source "${CONFIG_FILE}"
set +a

if [[ -f "${HERMES_CONFIG_FILE}" ]]; then
  # 加载 Hermes 可执行文件路径和可选 skill 名称，不写死到脚本里。
  set -a
  # shellcheck source=/dev/null
  source "${HERMES_CONFIG_FILE}"
  set +a
fi

if [[ -n "${ENV_HERMES_BIN}" ]]; then
  HERMES_BIN="${ENV_HERMES_BIN}"
fi
if [[ -n "${ENV_HERMES_SKILL}" ]]; then
  HERMES_SKILL="${ENV_HERMES_SKILL}"
fi

if [[ ! -x "${PYTHON_BIN}" ]]; then
  PYTHON_BIN="python3.11"
fi

if [[ -n "${HERMES_BIN:-}" ]]; then
  if [[ ! -x "${HERMES_BIN}" ]]; then
    HERMES_UNAVAILABLE=1
    HERMES_UNAVAILABLE_REASON="config/hermes.env 中的 HERMES_BIN 不可执行：${HERMES_BIN}"
  fi
else
  HERMES_BIN="$(command -v hermes || true)"
fi

if [[ -z "${HERMES_BIN:-}" ]]; then
  HERMES_UNAVAILABLE=1
  HERMES_UNAVAILABLE_REASON="找不到 hermes 命令。请在 config/hermes.env 设置 HERMES_BIN=/path/to/hermes。"
fi

log "使用 Python：$(${PYTHON_BIN} --version 2>&1)"
if [[ "${HERMES_UNAVAILABLE}" == "1" ]]; then
  log "Hermes 未可用，本次日报将使用本地规则模板降级生成：${HERMES_UNAVAILABLE_REASON}"
else
  log "使用 Hermes：${HERMES_BIN}"
fi
log "开始运行 Sequoia-X 安全选股..."
# 可通过 SEQUOIA_SAFE_ARGS="--offline" 做本地最小测试，默认不加参数，会尝试同步快照。
# shellcheck disable=SC2206
if [[ -n "${SEQUOIA_SAFE_ARGS:-}" ]]; then
  # shellcheck disable=SC2206
  SEQUOIA_SAFE_ARGS_ARRAY=(${SEQUOIA_SAFE_ARGS})
  "${PYTHON_BIN}" "${ROOT_DIR}/scripts/run_sequoia_safe.py" "${SEQUOIA_SAFE_ARGS_ARRAY[@]}"
else
  "${PYTHON_BIN}" "${ROOT_DIR}/scripts/run_sequoia_safe.py"
fi
[[ -f "${SEQUOIA_MD}" ]] || fail "未生成 ${SEQUOIA_MD}"
[[ -f "${SEQUOIA_CSV}" ]] || fail "未生成 ${SEQUOIA_CSV}"
[[ -f "${SEQUOIA_ENRICHED_MD}" ]] || fail "未生成 ${SEQUOIA_ENRICHED_MD}"
[[ -f "${SEQUOIA_ENRICHED_CSV}" ]] || fail "未生成 ${SEQUOIA_ENRICHED_CSV}"

log "开始检查数据新鲜度..."
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/check_data_freshness.py"
[[ -f "${DATA_FRESHNESS_MD}" ]] || fail "未生成 ${DATA_FRESHNESS_MD}"
[[ -f "${DATA_FRESHNESS_JSON}" ]] || fail "未生成 ${DATA_FRESHNESS_JSON}"
[[ -f "${DATABASE_INSPECTION_MD}" ]] || fail "未生成 ${DATABASE_INSPECTION_MD}"

DATA_IS_FRESH="$("${PYTHON_BIN}" -c 'import json,sys; d=json.load(open(sys.argv[1], encoding="utf-8")); print("1" if d.get("is_fresh") else "0")' "${DATA_FRESHNESS_JSON}")"
DATA_LATEST_TRADE_DATE="$("${PYTHON_BIN}" -c 'import json,sys; d=json.load(open(sys.argv[1], encoding="utf-8")); print(d.get("latest_trade_date") or "未知")' "${DATA_FRESHNESS_JSON}")"
DATA_STALE_DAYS="$("${PYTHON_BIN}" -c 'import json,sys; d=json.load(open(sys.argv[1], encoding="utf-8")); v=d.get("stale_days"); print(v if v is not None else "未知")' "${DATA_FRESHNESS_JSON}")"
DATA_WARNING_MESSAGE="$("${PYTHON_BIN}" -c 'import json,sys; d=json.load(open(sys.argv[1], encoding="utf-8")); print(d.get("warning_message") or "")' "${DATA_FRESHNESS_JSON}")"
DATA_PRICE_MODE="$("${PYTHON_BIN}" -c 'import json,sys; d=json.load(open(sys.argv[1], encoding="utf-8")); print(d.get("price_data_mode") or "stale")' "${DATA_FRESHNESS_JSON}")"
DATA_RECOMMENDED_SOURCE="$("${PYTHON_BIN}" -c 'import json,sys; d=json.load(open(sys.argv[1], encoding="utf-8")); print(d.get("recommended_price_source") or "未知")' "${DATA_FRESHNESS_JSON}")"
DATA_CACHE_LATEST_DATE="$("${PYTHON_BIN}" -c 'import json,sys; d=json.load(open(sys.argv[1], encoding="utf-8")); c=d.get("full_market_cache") or {}; print(c.get("latest_trade_date") or "未知")' "${DATA_FRESHNESS_JSON}")"
DATA_CACHE_STOCK_COUNT="$("${PYTHON_BIN}" -c 'import json,sys; d=json.load(open(sys.argv[1], encoding="utf-8")); c=d.get("full_market_cache") or {}; print(c.get("latest_trade_date_stock_count") or 0)' "${DATA_FRESHNESS_JSON}")"
if [[ "${DATA_PRICE_MODE}" == "stale" ]]; then
  log "数据过期或不完整：${DATA_WARNING_MESSAGE}"
elif [[ "${DATA_PRICE_MODE}" == "cache_full_market_fresh" ]]; then
  log "数据库未完整更新，但全市场缓存可用：${DATA_CACHE_LATEST_DATE}，覆盖 ${DATA_CACHE_STOCK_COUNT} 只股票。"
else
  log "数据库全市场数据可用：${DATA_LATEST_TRADE_DATE}。"
fi

log "开始校验全市场行情缓存价格口径..."
if ! "${PYTHON_BIN}" "${ROOT_DIR}/scripts/validate_price_cache.py"; then
  log "行情缓存价格校验失败，生成不可用于复盘的错误报告。"
  {
    echo "# 行情缓存价格校验失败：本报告不可用于复盘。"
    echo
    echo "- 当前日期：${TODAY}"
    echo "- 校验文件：${PRICE_VALIDATION_MD}"
    echo "- 错误说明：行情缓存价格校验失败，请先修复价格口径。"
    echo "- 处理原则：本次不生成看起来正常的量化报告，不调用 Hermes，不发送 Telegram。"
    echo "- 修复命令："
    echo
    echo '```bash'
    echo "cd ${ROOT_DIR}"
    echo "source .venv/bin/activate"
    echo ".venv/bin/python scripts/update_full_market_baostock.py --resume --refresh-cache"
    echo ".venv/bin/python scripts/validate_price_cache.py"
    echo '```'
    echo
    if [[ -f "${PRICE_VALIDATION_MD}" ]]; then
      cat "${PRICE_VALIDATION_MD}"
    else
      echo "未找到价格校验报告，请单独运行 scripts/validate_price_cache.py。"
    fi
    echo
    echo "## 边界声明"
    echo
    echo "- 当前版本只做研究报告和观察池。"
    echo "- 不涉及自动交易，不做实盘下单。"
  } > "${REPORT_MD}"
  "${PYTHON_BIN}" "${ROOT_DIR}/scripts/md_to_docx.py" "${REPORT_MD}" "${REPORT_DOCX}"
  log "价格校验失败报告已生成：${REPORT_MD}"
  log "价格校验失败 Word 已生成：${REPORT_DOCX}"
  log "按安全规则跳过 Telegram 发送。"
  exit 1
fi
[[ -f "${PRICE_VALIDATION_MD}" ]] || fail "未生成 ${PRICE_VALIDATION_MD}"
[[ -f "${PRICE_VALIDATION_CSV}" ]] || fail "未生成 ${PRICE_VALIDATION_CSV}"
[[ -f "${PRICE_VALIDATION_JSON}" ]] || fail "未生成 ${PRICE_VALIDATION_JSON}"

log "开始计算增强技术因子..."
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/enhanced_technical_factors.py" --input "${SEQUOIA_ENRICHED_CSV}"
[[ -f "${TECHNICAL_FACTORS_MD}" ]] || fail "未生成 ${TECHNICAL_FACTORS_MD}"
[[ -f "${TECHNICAL_FACTORS_CSV}" ]] || fail "未生成 ${TECHNICAL_FACTORS_CSV}"

log "开始计算缠论近似结构..."
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/chan_structure_analyzer.py" --input "${SEQUOIA_ENRICHED_CSV}" --technical "${TECHNICAL_FACTORS_CSV}"
[[ -f "${CHAN_STRUCTURE_MD}" ]] || fail "未生成 ${CHAN_STRUCTURE_MD}"
[[ -f "${CHAN_STRUCTURE_CSV}" ]] || fail "未生成 ${CHAN_STRUCTURE_CSV}"

log "开始扫描缓存行情补充观察池..."
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/cache_based_candidate_scanner.py"
[[ -f "${CACHE_CANDIDATES_MD}" ]] || fail "未生成 ${CACHE_CANDIDATES_MD}"
[[ -f "${CACHE_CANDIDATES_CSV}" ]] || fail "未生成 ${CACHE_CANDIDATES_CSV}"
[[ -f "${FINAL_WATCHLIST_MD}" ]] || fail "未生成 ${FINAL_WATCHLIST_MD}"
[[ -f "${FINAL_WATCHLIST_CSV}" ]] || fail "未生成 ${FINAL_WATCHLIST_CSV}"

log "开始计算专业量化触发信号..."
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/professional_signal_engine.py"
[[ -f "${PROFESSIONAL_SIGNALS_MD}" ]] || fail "未生成 ${PROFESSIONAL_SIGNALS_MD}"
[[ -f "${PROFESSIONAL_SIGNALS_CSV}" ]] || fail "未生成 ${PROFESSIONAL_SIGNALS_CSV}"

log "开始生成市场择时 + AKQ/professional 共振策略观察与模拟跟踪..."
if "${PYTHON_BIN}" "${ROOT_DIR}/scripts/daily_strategy_observation.py"; then
  log "策略观察与模拟跟踪已完成。"
else
  log "策略观察与模拟跟踪运行失败，继续生成日报；详情见 ${DAILY_STRATEGY_OBSERVATION_MD}。"
fi
[[ -f "${DAILY_STRATEGY_OBSERVATION_MD}" ]] || fail "未生成 ${DAILY_STRATEGY_OBSERVATION_MD}"

log "开始运行专业信号未来收益验证（pandas forward return，不等同于 RQAlpha 回测）..."
if "${PYTHON_BIN}" "${ROOT_DIR}/scripts/backtest_professional_signals.py"; then
  log "专业信号未来收益验证已完成。"
else
  log "专业信号未来收益验证失败，继续生成日报。"
fi

log "开始尝试生成 RQAlpha 信号组合回测状态..."
if "${PYTHON_BIN}" "${ROOT_DIR}/scripts/rqalpha_signal_backtest_adapter.py"; then
  log "RQAlpha 适配层已完成。"
else
  log "RQAlpha 适配层运行失败，继续生成日报；详情见 ${RQALPHA_BACKTEST_REPORT}。"
fi

RQALPHA_ACTUAL_RUN="$("${PYTHON_BIN}" - <<'PY'
import json
from pathlib import Path
p = Path("outputs/rqalpha_backtest_status.json")
if not p.exists():
    print("0")
else:
    d = json.loads(p.read_text(encoding="utf-8"))
    run = d.get("run") or {}
    print("1" if run.get("attempted") and run.get("success") else "0")
PY
)"
if [[ "${RQALPHA_ACTUAL_RUN}" != "1" ]]; then
  log "RQAlpha 未实际运行，生成本地信号组合简化回测作为替代验证..."
  if "${PYTHON_BIN}" "${ROOT_DIR}/scripts/local_signal_portfolio_backtest.py"; then
    log "本地信号组合简化回测已完成。"
  else
    log "本地信号组合简化回测失败，继续生成日报。"
  fi
fi

log "开始加载每日重大消息..."
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/load_market_news.py" --date "${TODAY}" --output "${MARKET_NEWS_MD}"
[[ -f "${MARKET_NEWS_MD}" ]] || fail "未生成 ${MARKET_NEWS_MD}"

if [[ "${FULL_REPORT}" != "1" ]]; then
  log "开始生成精简版日报 Markdown..."
  "${PYTHON_BIN}" "${ROOT_DIR}/scripts/generate_compact_daily_report.py" --date "${TODAY}" --output "${REPORT_MD}"
  [[ -f "${REPORT_MD}" ]] || fail "未生成精简版 Markdown：${REPORT_MD}"

  log "开始转换精简版 Word 文件..."
  "${PYTHON_BIN}" "${ROOT_DIR}/scripts/md_to_docx.py" "${REPORT_MD}" "${REPORT_DOCX}"
  [[ -f "${REPORT_DOCX}" ]] || fail "未生成 Word 文件：${REPORT_DOCX}"

  log "精简版 Word 已生成：${REPORT_DOCX}"
  log "完整列表不写入 Word，请查看：${FINAL_WATCHLIST_CSV}、${PROFESSIONAL_SIGNALS_CSV}、${CACHE_CANDIDATES_CSV}、${PAPER_TRADING_SIGNALS_CSV}"

  if [[ "${SKIP_TELEGRAM:-0}" == "1" ]]; then
    log "SKIP_TELEGRAM=1，跳过 Telegram 发送。"
    exit 0
  fi

  if [[ -z "${TELEGRAM_BOT_TOKEN:-}" || -z "${TELEGRAM_CHAT_ID:-}" ]]; then
    fail "Telegram 未配置：请在 config/telegram.env 填写 TELEGRAM_BOT_TOKEN 和 TELEGRAM_CHAT_ID。"
  fi

  log "开始通过 Telegram Bot API 发送精简版 Word 文件..."
  CURL_PROXY_ARGS=()
  if [[ -n "${HTTPS_PROXY:-}" ]]; then
    CURL_PROXY_ARGS=(--proxy "${HTTPS_PROXY}")
  elif [[ -n "${HTTP_PROXY:-}" ]]; then
    CURL_PROXY_ARGS=(--proxy "${HTTP_PROXY}")
  fi

  TELEGRAM_API_URL="https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendDocument"
  TELEGRAM_CAPTION="A股精简日报 ${TODAY}"
  if [[ "${DATA_PRICE_MODE}" == "stale" ]]; then
    TELEGRAM_CAPTION="⚠️ 数据过期：A股精简日报 ${TODAY}"
  elif [[ "${DATA_PRICE_MODE}" == "cache_full_market_fresh" ]]; then
    TELEGRAM_CAPTION="缓存行情增强精简日报 ${TODAY}"
  fi
  if curl --silent --show-error --fail \
    "${CURL_PROXY_ARGS[@]}" \
    -X POST "${TELEGRAM_API_URL}" \
    -F "chat_id=${TELEGRAM_CHAT_ID}" \
    -F "caption=${TELEGRAM_CAPTION}" \
    -F "document=@${REPORT_DOCX}" \
    -o "${TELEGRAM_RESPONSE_FILE}"; then
    log "Telegram 发送成功，响应保存：${TELEGRAM_RESPONSE_FILE}"
  else
    log "Telegram 发送失败。可能原因：token/chat_id 错误、代理不可用、Telegram API 无法连接。"
    if [[ -s "${TELEGRAM_RESPONSE_FILE}" ]]; then
      log "Telegram 响应：$(cat "${TELEGRAM_RESPONSE_FILE}")"
    fi
    exit 1
  fi

  log "A股精简日报工作流完成。"
  exit 0
fi

log "开始构造 Hermes 提示词..."
cat > "${HERMES_PROMPT_FILE}" <<EOF
请基于 Sequoia-X 的选股结果，生成 A股每日复盘与量化选股报告。

写作要求：
1. 使用中文；
2. 这是研究报告，不是交易指令；
3. 明确说明当前版本不做自动交易、不做实盘下单；
4. 不要虚构没有提供的数据；
5. 输出 Markdown；
6. 报告必须使用并保留以下 Markdown 二级标题，不要改名、不要合并：
   - 今日市场核心事件
   - 今日A股重大消息
   - 消息对应题材
   - 消息与选股结果的关系
   - 需要继续跟踪的催化
   - Sequoia-X 策略解释
   - 策略命中股票明细
   - 股票名称、代码、行业、板块、概念
   - 每只股票为什么被选中
   - 该策略信号说明什么
   - 技术因子评分
   - 缠论结构观察
   - 缓存行情补充观察池
   - 综合观察池
   - 专业量化触发信号
   - 技术风险提示
   - 风险点
   - 明日观察清单
   - 不构成投资建议
7. 每只重点股票必须展示：
   - 股票名称
   - 股票代码
   - 行业
   - 所属策略
   - Sequoia-X 原始信号
   - 技术指标评分
   - 均线结构
   - MACD / RSI / KDJ 状态
   - RPS 强度
   - 缠论近似结构
   - 风险点
   - 是否进入重点观察池 / 普通观察池 / 剔除池
8. 综合评分请使用以下框架解释：
   - Sequoia-X 策略信号：25分
   - 技术指标结构：25分
   - 相对强度 RPS：15分
   - 缠论结构：20分
   - 风险扣分：15分
9. 缠论部分必须明确写“近似结构，需要人工复核”。
10. 不要输出直接买入建议，不要输出实盘下单建议。
11. 必须读取并尊重“数据新鲜度检查”部分，并区分三种情况：
    - 如果数据来源模式为 cache_full_market_fresh，报告标题使用“缓存行情增强报告：基于独立全市场缓存计算”，说明“Sequoia-X 数据库未完整更新，但独立全市场缓存已更新，可用于技术指标、RPS 和缠论近似结构计算。”，不要写“不能作为今日复盘”。
    - 如果数据来源模式为 stale，报告开头必须醒目提示“数据过期警告：本报告基于旧行情数据，不适合用于今日复盘。”
    - 如果数据库全市场最新，按正式全市场报告撰写。
12. 报告必须显示当前日期、可用行情最新交易日、可用行情滞后天数、是否为最新数据、行情来源是数据库还是 full_market_recent_price_cache.csv。
13. 如果数据来源模式为 cache_full_market_fresh，必须明确说明：数据库未完整更新，但报告技术分析优先使用 outputs/full_market_recent_price_cache.csv，不要伪装成数据库完整更新；同时必须保留“本报告不代表 Sequoia-X 数据库已完整更新。”和“本报告不构成投资建议。”。
14. “缓存行情补充观察池”必须明确区分：
   - Sequoia-X 原始策略命中；
   - full_market_recent_price_cache.csv 补充扫描命中；
   - 两者重合的股票；
   - 只由缓存扫描选出的股票。
15. 必须写明：缓存扫描不属于 Sequoia-X 原生策略输出。
16. “综合观察池”章节必须使用 outputs/final_watchlist.md 的二次筛选结果，并按以下结构展示：
   - 重点观察池：最多 10 只；
   - 普通观察池：最多 20 只；
   - 备选观察池：最多 20 只；
   - 剔除池：只展示 10 个典型风险案例；
   - 完整列表见 outputs/final_watchlist.csv。
17. 必须明确：Sequoia-X 原生策略命中是原始量化信号；缓存扫描补充观察池是基于 full_market_recent_price_cache.csv 的二次扫描；final_watchlist 是综合筛选后的观察池。
18. 路径说明必须准确：完整缓存扫描候选列表见 outputs/cache_based_candidates.csv；综合筛选后的最终观察池见 outputs/final_watchlist.csv；不要把 outputs/full_market_recent_price_cache.csv 写成候选股票列表。
19. “专业量化触发信号”章节必须使用 outputs/professional_signals.md，展示：
   - 市场环境判断；
   - 当前缓存交易日中位数；
   - 是否启用完整评分；
   - 是否启用 degraded_window 降级评分；
   - A 级重点观察股，最多 10 只；
   - B 级普通观察股，最多 20 只；
   - C 级备选观察股，最多 20 只；
   - 触发条件解释；
   - 风险过滤说明；
   - 如果全部剔除，必须解释主要原因，不能只输出空结果；
   - 明确说明这些是研究观察信号，不是买入建议，不构成投资建议，不做自动交易，不做实盘下单。
20. “策略观察与模拟跟踪”章节必须使用 outputs/daily_strategy_observation.md，展示：
   - market timing 的 risk_on / risk_off 判断；
   - AKQ-A 且 professional A/B 的 Top10 观察池；
   - 买点观察规则、卖出与降级规则、仓位管理；
   - paper trading 模拟跟踪说明；
   - 不得写“推荐买入”，只能写“模型观察/模拟跟踪/不构成投资建议”。

以下是数据新鲜度检查结果：

$(cat "${DATA_FRESHNESS_MD}")

以下是数据库结构检查结果：

$(cat "${DATABASE_INSPECTION_MD}")

以下是最近一次安全行情更新日志；如果文件不存在，说明尚未运行 scripts/update_market_data_safe.py：

$(if [[ -f "${UPDATE_MARKET_DATA_LOG}" ]]; then cat "${UPDATE_MARKET_DATA_LOG}"; else echo "尚未运行安全行情更新脚本。"; fi)

以下是最近一次全市场分批 baostock 更新日志；如果文件不存在，说明尚未运行 scripts/update_full_market_baostock.py：

$(if [[ -f "${FULL_MARKET_UPDATE_LOG}" ]]; then cat "${FULL_MARKET_UPDATE_LOG}"; else echo "尚未运行全市场分批 baostock 更新脚本。"; fi)

以下是今日重大消息：

$(cat "${MARKET_NEWS_MD}")

以下是 Sequoia-X 策略解释配置：

$(cat "${ROOT_DIR}/config/strategy_explanations.yml")

以下是 Sequoia-X 增强 CSV 结果，已包含股票名称、行业、板块、概念、策略解释字段：

$(cat "${SEQUOIA_ENRICHED_CSV}")

以下是增强技术因子评分 CSV：

$(cat "${TECHNICAL_FACTORS_CSV}")

以下是缠论近似结构与综合观察池 CSV：

$(cat "${CHAN_STRUCTURE_CSV}")

以下是基于全市场行情缓存的补充观察池 Markdown：

$(cat "${CACHE_CANDIDATES_MD}")

以下是综合筛选后的最终观察池 Markdown，请用于“综合观察池”章节：

$(cat "${FINAL_WATCHLIST_MD}")

以下是专业量化触发信号 Markdown，请用于“专业量化触发信号”章节：

$(cat "${PROFESSIONAL_SIGNALS_MD}")

以下是策略观察与 paper trading 模拟跟踪 Markdown，请用于“策略观察与模拟跟踪”章节：

$(cat "${DAILY_STRATEGY_OBSERVATION_MD}")

请直接输出最终报告，不要回显本提示词，不要输出 Query。
EOF

if [[ "${HERMES_UNAVAILABLE}" == "1" ]]; then
  log "Hermes 未可用，写入本地规则模板降级报告：${REPORT_MD}"
  {
    echo "# A股每日复盘与量化选股报告"
    echo
    echo "Hermes 未可用，本报告使用本地规则模板生成。"
    echo
    echo "原因：${HERMES_UNAVAILABLE_REASON}"
    echo
    cat "${DATA_FRESHNESS_MD}"
    echo
    if [[ -f "${UPDATE_MARKET_DATA_LOG}" ]]; then
      cat "${UPDATE_MARKET_DATA_LOG}"
      echo
    fi
    if [[ -f "${FULL_MARKET_UPDATE_LOG}" ]]; then
      cat "${FULL_MARKET_UPDATE_LOG}"
      echo
    fi
    cat "${MARKET_NEWS_MD}"
    echo
    cat "${SEQUOIA_ENRICHED_MD}"
    echo
    cat "${TECHNICAL_FACTORS_MD}"
    echo
    cat "${CHAN_STRUCTURE_MD}"
    echo
    cat "${CACHE_CANDIDATES_MD}"
    echo
    cat "${FINAL_WATCHLIST_MD}"
    echo
    cat "${PROFESSIONAL_SIGNALS_MD}"
  } > "${REPORT_MD}"
else
  log "开始调用 Hermes 生成日报..."
  rm -f "${HERMES_ERROR_FILE}" "${HERMES_ERROR_LATEST}" "${HERMES_RAW_FILE}"
  HERMES_SKILL="${HERMES_SKILL:-a-share-quant-butler}"
  HERMES_ARGS=(chat -Q -q "$(cat "${HERMES_PROMPT_FILE}")")

  if [[ -n "${HERMES_SKILL}" ]]; then
    if "${HERMES_BIN}" skills list 2>/dev/null | grep -q "${HERMES_SKILL}"; then
      HERMES_ARGS=(chat -Q -s "${HERMES_SKILL}" -q "$(cat "${HERMES_PROMPT_FILE}")")
      log "Hermes skill 已启用：${HERMES_SKILL}"
    else
      {
        echo "Hermes skill 未安装或未启用：${HERMES_SKILL}"
        echo "已降级为不带 -s 的 hermes chat 调用。"
      } | tee "${HERMES_ERROR_FILE}" > "${HERMES_ERROR_LATEST}"
      log "Hermes skill 未找到：${HERMES_SKILL}，将不带 skill 调用。"
    fi
  fi

  if "${HERMES_BIN}" "${HERMES_ARGS[@]}" > "${HERMES_RAW_FILE}" 2>> "${HERMES_ERROR_FILE}" && [[ -s "${HERMES_RAW_FILE}" ]]; then
    if grep -q '^# ' "${HERMES_RAW_FILE}"; then
      # 删除 Hermes 可能输出的寒暄或 Query 前缀，只保留第一个 Markdown 一级标题之后的正文。
      awk 'found || /^# / { found=1; print }' "${HERMES_RAW_FILE}" > "${REPORT_MD}"
    else
      cp "${HERMES_RAW_FILE}" "${REPORT_MD}"
    fi
    log "Hermes 日报已生成：${REPORT_MD}"
  else
    log "Hermes 调用失败，写入降级报告：${REPORT_MD}"
    cat "${HERMES_ERROR_FILE}" > "${HERMES_ERROR_LATEST}" 2>/dev/null || true
    HERMES_FAILURE_REASON="Hermes 调用失败或返回空报告。"
    if [[ -s "${HERMES_ERROR_FILE}" ]]; then
      HERMES_FAILURE_REASON="$(cat "${HERMES_ERROR_FILE}")"
      log "Hermes 错误日志：${HERMES_FAILURE_REASON}"
    fi
    if [[ -s "${HERMES_RAW_FILE}" ]]; then
      HERMES_FAILURE_REASON="${HERMES_FAILURE_REASON}
Hermes 标准输出：
$(cat "${HERMES_RAW_FILE}")"
      log "Hermes 标准输出：$(cat "${HERMES_RAW_FILE}")"
    fi
    {
      echo "# A股每日复盘与量化选股报告"
      echo
      echo "Hermes 调用失败。本文件为降级报告。"
      echo
      echo "失败原因："
      echo
      echo "${HERMES_FAILURE_REASON}"
      echo
      cat "${DATA_FRESHNESS_MD}"
      echo
      if [[ -f "${UPDATE_MARKET_DATA_LOG}" ]]; then
        cat "${UPDATE_MARKET_DATA_LOG}"
        echo
      fi
      if [[ -f "${FULL_MARKET_UPDATE_LOG}" ]]; then
        cat "${FULL_MARKET_UPDATE_LOG}"
        echo
      fi
      cat "${MARKET_NEWS_MD}"
      echo
      cat "${SEQUOIA_ENRICHED_MD}"
      echo
      cat "${TECHNICAL_FACTORS_MD}"
      echo
      cat "${CHAN_STRUCTURE_MD}"
      echo
      cat "${CACHE_CANDIDATES_MD}"
      echo
      cat "${FINAL_WATCHLIST_MD}"
      echo
      cat "${PROFESSIONAL_SIGNALS_MD}"
    } > "${REPORT_MD}"
  fi
fi

if [[ "${DATA_PRICE_MODE}" == "cache_full_market_fresh" ]]; then
  log "清理缓存模式下可能出现的旧数据过期段落..."
  CLEAN_REPORT="${OUTPUT_DIR}/.report_cache_clean_${TODAY}.md"
  # Hermes 可能沿用旧模板生成“数据新鲜度警告”。缓存全市场已新鲜时，删除该旧段落，避免报告自相矛盾。
  awk '
    /^#+ 数据新鲜度警告/ { skip=1; next }
    skip && /^---[[:space:]]*$/ { skip=0; next }
    skip && /^# [^#]/ { skip=0; print; next }
    skip { next }
    { print }
  ' "${REPORT_MD}" > "${CLEAN_REPORT}"
  mv "${CLEAN_REPORT}" "${REPORT_MD}"
fi

log "检查并补齐增强分析章节..."
FINAL_SECTION="${OUTPUT_DIR}/.final_watchlist_section_${TODAY}.md"
{
  echo "## 综合观察池"
  echo
  awk '
    NR==1 && /^# 最终综合观察池$/ { next }
    /^### / { sub(/^### /, "#### "); print; next }
    /^## / { sub(/^## /, "### "); print; next }
    { print }
  ' "${FINAL_WATCHLIST_MD}"
} > "${FINAL_SECTION}"

# 综合观察池必须使用二次筛选后的 final_watchlist，避免几百只缓存候选直接进入主报告。
REPLACED_REPORT="${OUTPUT_DIR}/.report_with_final_watchlist_${TODAY}.md"
awk -v section_file="${FINAL_SECTION}" '
  function print_section() {
    while ((getline line < section_file) > 0) print line
    close(section_file)
  }
  /^## 综合观察池[[:space:]]*$/ {
    print_section()
    skipping=1
    inserted=1
    next
  }
  skipping && /^## / {
    skipping=0
    print
    next
  }
  skipping { next }
  { print }
  END {
    if (!inserted) {
      print ""
      print_section()
    }
  }
' "${REPORT_MD}" > "${REPLACED_REPORT}"
mv "${REPLACED_REPORT}" "${REPORT_MD}"

PROFESSIONAL_SECTION="${OUTPUT_DIR}/.professional_signals_section_${TODAY}.md"
{
  echo "## 专业量化触发信号"
  echo
  awk '
    NR==1 && /^# 专业量化触发信号$/ { next }
    /^### / { sub(/^### /, "#### "); print; next }
    /^## / { sub(/^## /, "### "); print; next }
    { print }
  ' "${PROFESSIONAL_SIGNALS_MD}"
} > "${PROFESSIONAL_SECTION}"

# 专业信号章节必须以 professional_signal_engine.py 的确定性输出为准，避免 Hermes 改写后遗漏过滤说明。
PROFESSIONAL_REPORT="${OUTPUT_DIR}/.report_with_professional_signals_${TODAY}.md"
awk -v section_file="${PROFESSIONAL_SECTION}" '
  function print_section() {
    while ((getline line < section_file) > 0) print line
    close(section_file)
  }
  /^## 专业量化触发信号[[:space:]]*$/ {
    print_section()
    skipping=1
    inserted=1
    next
  }
  skipping && /^## / {
    skipping=0
    print
    next
  }
  skipping { next }
  { print }
  END {
    if (!inserted) {
      print ""
      print_section()
    }
  }
' "${REPORT_MD}" > "${PROFESSIONAL_REPORT}"
mv "${PROFESSIONAL_REPORT}" "${REPORT_MD}"

DAILY_STRATEGY_SECTION="${OUTPUT_DIR}/.daily_strategy_observation_section_${TODAY}.md"
{
  echo "## 策略观察与模拟跟踪"
  echo
  awk '
    NR==1 && /^# 每日策略观察与模拟跟踪$/ { next }
    /^### / { sub(/^### /, "#### "); print; next }
    /^## / { sub(/^## /, "### "); print; next }
    { print }
  ' "${DAILY_STRATEGY_OBSERVATION_MD}"
  if [[ -f "${PAPER_TRADING_REPORT_MD}" ]]; then
    echo
    echo "### Paper Trading 跟踪摘要"
    echo
    awk '
      NR==1 && /^# Paper Trading 模拟跟踪报告$/ { next }
      /^### / { sub(/^### /, "#### "); print; next }
      /^## / { sub(/^## /, "### "); print; next }
      { print }
    ' "${PAPER_TRADING_REPORT_MD}"
  fi
} > "${DAILY_STRATEGY_SECTION}"

DAILY_STRATEGY_REPORT="${OUTPUT_DIR}/.report_with_daily_strategy_observation_${TODAY}.md"
awk -v section_file="${DAILY_STRATEGY_SECTION}" '
  function print_section() {
    while ((getline line < section_file) > 0) print line
    close(section_file)
  }
  /^## 策略观察与模拟跟踪[[:space:]]*$/ {
    print_section()
    skipping=1
    inserted=1
    next
  }
  skipping && /^## / {
    skipping=0
    print
    next
  }
  skipping { next }
  { print }
  END {
    if (!inserted) {
      print ""
      print_section()
    }
  }
' "${REPORT_MD}" > "${DAILY_STRATEGY_REPORT}"
mv "${DAILY_STRATEGY_REPORT}" "${REPORT_MD}"

RQALPHA_SECTION="${OUTPUT_DIR}/.rqalpha_backtest_section_${TODAY}.md"
{
  echo "## RQAlpha 信号组合回测"
  echo
  if [[ -f "${RQALPHA_BACKTEST_REPORT}" ]]; then
    awk '
      NR==1 && /^# RQAlpha 信号组合回测适配报告$/ { next }
      /^### / { sub(/^### /, "#### "); print; next }
      /^## / { sub(/^## /, "### "); print; next }
      { print }
    ' "${RQALPHA_BACKTEST_REPORT}"
  else
    echo "- RQAlpha 适配层本次未生成报告，不影响完整日报生成。"
    echo "- 当前版本不做自动交易，不做实盘下单，不调用真实账户。"
  fi
} > "${RQALPHA_SECTION}"

# RQAlpha 回测是弱依赖章节：失败时只展示状态说明，不中断日报和 Word 生成。
RQALPHA_REPORT_WITH_SECTION="${OUTPUT_DIR}/.report_with_rqalpha_${TODAY}.md"
awk -v section_file="${RQALPHA_SECTION}" '
  function print_section() {
    while ((getline line < section_file) > 0) print line
    close(section_file)
  }
  /^## RQAlpha 信号组合回测[[:space:]]*$/ {
    print_section()
    skipping=1
    inserted=1
    next
  }
  skipping && /^## / {
    skipping=0
    print
    next
  }
  skipping { next }
  { print }
  END {
    if (!inserted) {
      print ""
      print_section()
    }
  }
' "${REPORT_MD}" > "${RQALPHA_REPORT_WITH_SECTION}"
mv "${RQALPHA_REPORT_WITH_SECTION}" "${REPORT_MD}"

if [[ -f "${LOCAL_SIGNAL_BACKTEST_MD}" ]]; then
  LOCAL_SIGNAL_SECTION="${OUTPUT_DIR}/.local_signal_backtest_section_${TODAY}.md"
  {
    echo "## 本地信号组合简化回测"
    echo
    echo "> 说明：本章节是本地 CSV 简化组合回测，不是 RQAlpha 回测，不构成投资建议，不做自动交易。"
    echo
    awk '
      NR==1 && /^# 本地信号组合简化回测$/ { next }
      /^### / { sub(/^### /, "#### "); print; next }
      /^## / { sub(/^## /, "### "); print; next }
      { print }
    ' "${LOCAL_SIGNAL_BACKTEST_MD}"
  } > "${LOCAL_SIGNAL_SECTION}"

  LOCAL_SIGNAL_REPORT="${OUTPUT_DIR}/.report_with_local_signal_backtest_${TODAY}.md"
  awk -v section_file="${LOCAL_SIGNAL_SECTION}" '
    function print_section() {
      while ((getline line < section_file) > 0) print line
      close(section_file)
    }
    /^## 本地信号组合简化回测[[:space:]]*$/ {
      print_section()
      skipping=1
      inserted=1
      next
    }
    skipping && /^## / {
      skipping=0
      print
      next
    }
    skipping { next }
    { print }
    END {
      if (!inserted) {
        print ""
        print_section()
      }
    }
  ' "${REPORT_MD}" > "${LOCAL_SIGNAL_REPORT}"
  mv "${LOCAL_SIGNAL_REPORT}" "${REPORT_MD}"
fi

{
  # Hermes 可能会改写标题层级，这里做固定章节兜底，保证 Word 报告包含增强模块。
  if ! grep -q '^## 技术因子评分' "${REPORT_MD}"; then
    echo
    echo "## 技术因子评分"
    echo
    awk 'NR==1 && /^# 技术因子评分$/ { next } { print }' "${TECHNICAL_FACTORS_MD}"
  fi
  if ! grep -q '^## 缠论结构观察' "${REPORT_MD}"; then
    echo
    echo "## 缠论结构观察"
    echo
    awk 'NR==1 && /^# 缠论结构观察$/ { next } { print }' "${CHAN_STRUCTURE_MD}"
  fi
  if ! grep -q '^## 缓存行情补充观察池' "${REPORT_MD}"; then
    echo
    echo "## 缓存行情补充观察池"
    echo
    awk 'NR==1 && /^# 缓存行情补充观察池$/ { next } { print }' "${CACHE_CANDIDATES_MD}"
  fi
  if ! grep -q '^## 专业量化触发信号' "${REPORT_MD}"; then
    echo
    echo "## 专业量化触发信号"
    echo
    awk 'NR==1 && /^# 专业量化触发信号$/ { next } { print }' "${PROFESSIONAL_SIGNALS_MD}"
  fi
  if ! grep -q '^## 技术风险提示' "${REPORT_MD}"; then
    echo
    echo "## 技术风险提示"
    echo
    echo "- 本报告只做研究复盘和观察池，不做自动交易，不做实盘下单。"
    echo "- 缠论部分为近似结构，需要人工复核。"
    echo "- 重点核实高位放量、RSI/KDJ 过热、MACD 死叉、ATR 波动放大、近20日高位缩量和量价背离风险。"
    echo "- 个股概念字段仍有待人工补充时，不应仅凭策略信号判断题材强度。"
  fi
} >> "${REPORT_MD}"

if [[ "${DATA_PRICE_MODE}" == "stale" ]]; then
  log "在报告开头加入数据过期警告..."
  WARNING_REPORT="${OUTPUT_DIR}/.report_with_data_warning_${TODAY}.md"
  {
    echo "# 数据过期警告：本报告基于旧行情数据，不适合用于今日复盘"
    echo
    echo "- 当前日期：${TODAY}"
    echo "- 数据最新交易日：${DATA_LATEST_TRADE_DATE}"
    echo "- 数据滞后天数：${DATA_STALE_DAYS}"
    echo "- 是否为最新数据：否"
    echo "- 数据为何可能滞后：Sequoia-X 本地数据库最新日期覆盖股票过少，候选股技术指标可能仍停留在旧的完整覆盖日期。"
    echo "- 如何尝试更新数据：运行 \`.venv/bin/python scripts/update_full_market_baostock.py --resume\`，随后运行 \`.venv/bin/python scripts/check_data_freshness.py\` 复查。"
    if [[ -n "${DATA_WARNING_MESSAGE}" ]]; then
      echo "- 检查脚本提示：${DATA_WARNING_MESSAGE}"
    fi
    echo
    cat "${DATA_FRESHNESS_MD}"
    echo
    echo
    cat "${REPORT_MD}"
  } > "${WARNING_REPORT}"
  mv "${WARNING_REPORT}" "${REPORT_MD}"
elif [[ "${DATA_PRICE_MODE}" == "cache_full_market_fresh" ]]; then
  log "在报告开头加入缓存行情增强说明..."
  WARNING_REPORT="${OUTPUT_DIR}/.report_with_cache_notice_${TODAY}.md"
  {
    echo "# 缓存行情增强报告：基于独立全市场缓存计算"
    echo
    echo "- 当前日期：${TODAY}"
    echo "- 数据库最新有效交易日：${DATA_LATEST_TRADE_DATE}"
    echo "- 全市场缓存最新有效交易日：${DATA_CACHE_LATEST_DATE}"
    echo "- 全市场缓存覆盖股票数量：${DATA_CACHE_STOCK_COUNT}"
    echo "- 推荐行情来源：${DATA_RECOMMENDED_SOURCE}"
    echo "- 说明：Sequoia-X 数据库未完整更新，但独立全市场缓存已更新，可用于技术指标、RPS 和缠论近似结构计算。"
    echo "- 本报告不代表 Sequoia-X 数据库已完整更新。"
    echo "- 本报告不构成投资建议。"
    if [[ -n "${DATA_WARNING_MESSAGE}" ]]; then
      echo "- 检查脚本提示：${DATA_WARNING_MESSAGE}"
    fi
    echo
    cat "${DATA_FRESHNESS_MD}"
    echo
    echo
    cat "${REPORT_MD}"
  } > "${WARNING_REPORT}"
  mv "${WARNING_REPORT}" "${REPORT_MD}"
else
  log "在报告开头加入数据库全市场行情说明..."
  WARNING_REPORT="${OUTPUT_DIR}/.report_with_db_notice_${TODAY}.md"
  {
    echo "# 全市场数据库行情报告"
    echo
    echo "- 当前日期：${TODAY}"
    echo "- 数据库最新有效交易日：${DATA_LATEST_TRADE_DATE}"
    echo "- 推荐行情来源：${DATA_RECOMMENDED_SOURCE}"
    echo "- 说明：Sequoia-X SQLite 全市场行情覆盖满足新鲜度要求。"
    echo
    cat "${REPORT_MD}"
  } > "${WARNING_REPORT}"
  mv "${WARNING_REPORT}" "${REPORT_MD}"
fi

log "开始转换 Word 文件..."
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/md_to_docx.py" "${REPORT_MD}" "${REPORT_DOCX}"
[[ -f "${REPORT_DOCX}" ]] || fail "未生成 Word 文件：${REPORT_DOCX}"

if [[ "${SKIP_TELEGRAM:-0}" == "1" ]]; then
  log "SKIP_TELEGRAM=1，跳过 Telegram 发送。"
  exit 0
fi

if [[ -z "${TELEGRAM_BOT_TOKEN:-}" || -z "${TELEGRAM_CHAT_ID:-}" ]]; then
  fail "Telegram 未配置：请在 config/telegram.env 填写 TELEGRAM_BOT_TOKEN 和 TELEGRAM_CHAT_ID。"
fi

log "开始通过 Telegram Bot API 发送 Word 文件..."
CURL_PROXY_ARGS=()
if [[ -n "${HTTPS_PROXY:-}" ]]; then
  CURL_PROXY_ARGS=(--proxy "${HTTPS_PROXY}")
elif [[ -n "${HTTP_PROXY:-}" ]]; then
  CURL_PROXY_ARGS=(--proxy "${HTTP_PROXY}")
fi

TELEGRAM_API_URL="https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendDocument"
TELEGRAM_CAPTION="A股每日复盘与量化选股报告 ${TODAY}"
if [[ "${DATA_PRICE_MODE}" == "stale" ]]; then
  TELEGRAM_CAPTION="⚠️ 数据过期：本报告基于旧行情数据 ${TODAY}"
elif [[ "${DATA_PRICE_MODE}" == "cache_full_market_fresh" ]]; then
  TELEGRAM_CAPTION="缓存行情增强报告：使用独立全市场缓存 ${TODAY}"
fi
if curl --silent --show-error --fail \
  "${CURL_PROXY_ARGS[@]}" \
  -X POST "${TELEGRAM_API_URL}" \
  -F "chat_id=${TELEGRAM_CHAT_ID}" \
  -F "caption=${TELEGRAM_CAPTION}" \
  -F "document=@${REPORT_DOCX}" \
  -o "${TELEGRAM_RESPONSE_FILE}"; then
  log "Telegram 发送成功，响应保存：${TELEGRAM_RESPONSE_FILE}"
else
  log "Telegram 发送失败。可能原因：token/chat_id 错误、代理不可用、Telegram API 无法连接。"
  if [[ -s "${TELEGRAM_RESPONSE_FILE}" ]]; then
    log "Telegram 响应：$(cat "${TELEGRAM_RESPONSE_FILE}")"
  fi
  exit 1
fi

log "A股日报工作流完成。"
