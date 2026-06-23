const DATA = window.__A_SHARE_DASHBOARD_DATA__ || {};
const SCREENER = window.__A_SHARE_SCREENER_DATA__ || { items: [] };
const state = {
  code: "",
  period: "daily",
  klineCache: {},
  customWatchlist: JSON.parse(localStorage.getItem("aShareCustomWatchlist") || "[]"),
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

function fmt(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  return Number(value).toLocaleString("zh-CN", { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

function pct(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  const sign = Number(value) > 0 ? "+" : "";
  return `${sign}${fmt(value, 2)}%`;
}

function yi(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  return `${fmt(Number(value) / 1e8, 2)}亿`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function splitPipes(value) {
  return String(value || "").split("|").map((item) => item.trim()).filter(Boolean);
}

function shortConcepts(row = {}, limit = 5) {
  const tags = splitPipes(row.concept_tags || row.all_boards);
  return tags.slice(0, limit).join(" / ");
}

function cleanMetric(row, field) {
  const clean = row?.[`${field}_clean`];
  return clean !== null && clean !== undefined ? clean : row?.[field];
}

function numClass(value) {
  const n = Number(value);
  if (Number.isNaN(n) || n === 0) return "";
  return n > 0 ? "num-pos" : "num-neg";
}

function chart(id) {
  const el = document.getElementById(id);
  if (!el || !window.echarts) return null;
  return echarts.getInstanceByDom(el) || echarts.init(el);
}

function setChart(id, option) {
  const instance = chart(id);
  if (!instance) return;
  instance.resize();
  instance.setOption(option, true);
  requestAnimationFrame(() => instance.resize());
}

function baseTextColor() {
  return getComputedStyle(document.body).getPropertyValue("--text").trim();
}

function axisStyle() {
  return {
    axisLine: { lineStyle: { color: "rgba(150,160,178,.35)" } },
    axisLabel: { color: baseTextColor(), fontSize: 11 },
    splitLine: { lineStyle: { color: "rgba(130,140,160,.18)" } },
  };
}

function stockUniverse() {
  const rows = [
    ...(SCREENER.items || []),
    ...(DATA.watchlist || []),
    ...(DATA.quote?.items || []),
    ...(DATA.chanlun?.items || []),
  ];
  const map = new Map();
  rows.forEach((row) => {
    const code = String(row?.stock_code || "").padStart(6, "0");
    if (code && code !== "000000" && !map.has(code)) map.set(code, { ...row, stock_code: code });
  });
  return map;
}

function stockByCode(code) {
  return stockUniverse().get(String(code || "").padStart(6, "0")) || {};
}

function isCustomWatched(code) {
  return state.customWatchlist.some((item) => item.stock_code === String(code || "").padStart(6, "0"));
}

function toggleCustomWatch(code) {
  const clean = String(code || "").padStart(6, "0");
  if (!clean || clean === "000000") return;
  if (isCustomWatched(clean)) {
    state.customWatchlist = state.customWatchlist.filter((item) => item.stock_code !== clean);
  } else {
    const meta = stockByCode(clean);
    state.customWatchlist.unshift({
      stock_code: clean,
      stock_name: meta.stock_name || clean,
      added_at: new Date().toISOString().slice(0, 19).replace("T", " "),
    });
  }
  localStorage.setItem("aShareCustomWatchlist", JSON.stringify(state.customWatchlist));
  renderWatchButtons();
}

function getInitialCode() {
  const params = new URLSearchParams(window.location.search);
  const raw = params.get("code") || params.get("symbol") || location.hash.replace("#", "");
  const clean = String(raw || "").replace(/\D/g, "").padStart(6, "0");
  if (clean && clean !== "000000") return clean;
  const first = (DATA.watchlist || [])[0]?.stock_code || (SCREENER.items || [])[0]?.stock_code || "000001";
  return String(first).padStart(6, "0");
}

function klinePeriodLabel(period) {
  return {
    daily: "日线",
    weekly: "周线",
    "60m": "60分钟",
    "30m": "30分钟",
    "15m": "15分钟",
    "5m": "5分钟",
  }[period] || period;
}

async function loadKline(code) {
  if (!code) return null;
  if (state.klineCache[code]) return state.klineCache[code];
  if (DATA.quote?.kline?.[code]) {
    state.klineCache[code] = { meta: stockByCode(code), items: DATA.quote.kline[code] };
    return state.klineCache[code];
  }
  try {
    const response = await fetch(`./assets/kline/${code}.json`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    state.klineCache[code] = payload;
    return payload;
  } catch (error) {
    return null;
  }
}

async function loadKlinePeriod(code, period = "daily") {
  if (period === "daily") return loadKline(code);
  if (period === "weekly") {
    const key = `${code}_weekly`;
    if (state.klineCache[key]) return state.klineCache[key];
    const daily = await loadKline(code);
    const payload = {
      meta: { ...(daily?.meta || {}), period: "weekly", source: "derived_from_daily" },
      items: aggregateWeeklyKline(daily?.items || []),
    };
    state.klineCache[key] = payload;
    return payload;
  }
  const key = `${code}_${period}`;
  if (state.klineCache[key]) return state.klineCache[key];
  try {
    const response = await fetch(`./assets/kline/${code}_${period}.json`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    state.klineCache[key] = payload;
    return payload;
  } catch (error) {
    return null;
  }
}

function weekKey(dateText) {
  const date = new Date(`${String(dateText || "").slice(0, 10)}T00:00:00`);
  if (Number.isNaN(date.getTime())) return String(dateText || "").slice(0, 10);
  const day = date.getDay() || 7;
  date.setDate(date.getDate() + 4 - day);
  const yearStart = new Date(date.getFullYear(), 0, 1);
  const week = Math.ceil((((date - yearStart) / 86400000) + 1) / 7);
  return `${date.getFullYear()}-W${String(week).padStart(2, "0")}`;
}

function aggregateWeeklyKline(rows = []) {
  const groups = new Map();
  rows.forEach((row) => {
    const key = weekKey(row.date);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  });
  return [...groups.entries()].map(([key, group]) => {
    const sorted = group.slice().sort((a, b) => String(a.date).localeCompare(String(b.date)));
    const first = sorted[0] || {};
    const last = sorted.at(-1) || {};
    const highs = sorted.map((r) => Number(r.high)).filter(Number.isFinite);
    const lows = sorted.map((r) => Number(r.low)).filter(Number.isFinite);
    return {
      date: `${key} · ${String(last.date || "").slice(0, 10)}`,
      open: Number(first.open),
      close: Number(last.close),
      low: Math.min(...lows),
      high: Math.max(...highs),
      volume: sorted.reduce((sum, r) => sum + Number(r.volume || 0), 0),
      amount: sorted.reduce((sum, r) => sum + Number(r.amount || r.turnover || 0), 0),
    };
  }).filter((row) => [row.open, row.close, row.low, row.high].every(Number.isFinite));
}

function movingAvg(values, windowSize) {
  return values.map((_, index) => {
    if (index < windowSize - 1) return null;
    const slice = values.slice(index - windowSize + 1, index + 1).filter(Number.isFinite);
    return slice.length === windowSize ? Number((slice.reduce((a, b) => a + b, 0) / windowSize).toFixed(3)) : null;
  });
}

function ema(values, period) {
  const alpha = 2 / (period + 1);
  const out = [];
  values.forEach((value, index) => {
    const n = Number(value);
    out[index] = index === 0 ? n : (n * alpha + out[index - 1] * (1 - alpha));
  });
  return out;
}

function calcMacd(closes) {
  const e12 = ema(closes, 12);
  const e26 = ema(closes, 26);
  const diff = closes.map((_, i) => e12[i] - e26[i]);
  const dea = ema(diff, 9);
  const macd = diff.map((v, i) => (v - dea[i]) * 2);
  return { diff, dea, macd };
}

function calcKdj(rows) {
  const k = [];
  const d = [];
  const j = [];
  rows.forEach((row, index) => {
    const slice = rows.slice(Math.max(0, index - 8), index + 1);
    const highs = slice.map((r) => Number(r.high)).filter(Number.isFinite);
    const lows = slice.map((r) => Number(r.low)).filter(Number.isFinite);
    const high = Math.max(...highs);
    const low = Math.min(...lows);
    const rsv = high === low ? 50 : ((Number(row.close) - low) / (high - low)) * 100;
    k[index] = index === 0 ? 50 : (2 / 3) * k[index - 1] + (1 / 3) * rsv;
    d[index] = index === 0 ? 50 : (2 / 3) * d[index - 1] + (1 / 3) * k[index];
    j[index] = 3 * k[index] - 2 * d[index];
  });
  return { k, d, j };
}

function buildRiskPlan(rows, meta = {}) {
  const recent = rows.slice(-20);
  const latest = rows.at(-1) || {};
  const close = Number(latest.close ?? meta.close ?? 0);
  const lows = recent.map((r) => Number(r.low)).filter(Number.isFinite);
  const highs = recent.map((r) => Number(r.high)).filter(Number.isFinite);
  const support = lows.length ? Math.min(...lows) : close * 0.94;
  const resistance = highs.length ? Math.max(...highs) : close * 1.08;
  const volatility = Math.abs(Number(meta.volatility_20d || 0));
  const stopLossPct = Math.min(Math.max(volatility * 0.9 || 8, 5), 15);
  return {
    close,
    support,
    resistance,
    stopLoss: close * (1 - stopLossPct / 100),
    stopLossPct,
    rewardRisk: close ? (resistance - close) / Math.max(close - close * (1 - stopLossPct / 100), 0.01) : 0,
  };
}

function renderWatchButtons() {
  const watched = isCustomWatched(state.code);
  ["#stockAddWatch", "#sideWatchBtn"].forEach((selector) => {
    const btn = $(selector);
    if (!btn) return;
    btn.textContent = watched ? "已自选" : "+自选";
    btn.classList.toggle("active", watched);
  });
}

function renderHeader(meta, latest) {
  const tags = [meta.security_theme, shortConcepts(meta, 3), meta.industry].filter(Boolean);
  $("#stockTitle").textContent = `${meta.stock_name || state.code} ${state.code}`;
  document.title = `${meta.stock_name || state.code} ${state.code} - A-Share Lab`;
  $("#stockBreadcrumb").textContent = `A-Share Lab / ${meta.sector || "A股"} / ${klinePeriodLabel(state.period)}`;
  $("#stockTags").innerHTML = tags.map((tag) => `<span>${escapeHtml(tag)}</span>`).join("");
  $("#sideStockName").textContent = meta.stock_name || state.code;
  $("#sideStockCode").textContent = state.code;
  $("#sidePrice").textContent = fmt(latest.close ?? meta.close, 2);
  $("#sidePct").textContent = pct(latest.pct_1d ?? meta.pct_1d);
  $("#sidePct").className = numClass(latest.pct_1d ?? meta.pct_1d);
  renderWatchButtons();
}

function renderMainChart(rows, meta) {
  const windowSize = { daily: 220, weekly: 180, "60m": 260, "30m": 320, "15m": 420, "5m": 520 }[state.period] || 220;
  const recent = rows.slice(-windowSize);
  const closes = recent.map((r) => Number(r.close));
  const ma5Base = movingAvg(closes, 5);
  const ma20Base = movingAvg(closes, 20);
  const ma60Base = movingAvg(closes, 60);
  const ma5 = recent.map((r, i) => Number.isFinite(Number(r.ma5)) ? Number(r.ma5) : ma5Base[i]);
  const ma20 = recent.map((r, i) => Number.isFinite(Number(r.ma20)) ? Number(r.ma20) : ma20Base[i]);
  const ma60 = recent.map((r, i) => Number.isFinite(Number(r.ma60)) ? Number(r.ma60) : ma60Base[i]);
  const kdj = calcKdj(recent);
  const macd = calcMacd(closes);
  const risk = buildRiskPlan(recent, meta);
  const dates = recent.map((r) => r.date);
  const latest = recent.at(-1) || {};
  $("#stockMaLine").textContent = `MA5 ${fmt(latest.ma5 ?? ma5.at(-1), 2)}  MA20 ${fmt(latest.ma20 ?? ma20.at(-1), 2)}  MA60 ${fmt(latest.ma60 ?? ma60.at(-1), 2)}  MACD ${meta.macd_status || "--"}`;
  setChart("stockMainChart", {
    backgroundColor: "transparent",
    animation: false,
    tooltip: { trigger: "axis", axisPointer: { type: "cross" } },
    legend: { top: 4, left: 8, textStyle: { color: baseTextColor() }, itemWidth: 12 },
    dataZoom: [{ type: "inside", xAxisIndex: [0, 1, 2, 3] }, { type: "slider", xAxisIndex: [0, 1, 2, 3], height: 22, bottom: 8 }],
    grid: [
      { left: 58, right: 48, top: 34, height: "48%" },
      { left: 58, right: 48, top: "58%", height: "13%" },
      { left: 58, right: 48, top: "74%", height: "10%" },
      { left: 58, right: 48, top: "87%", height: "7%" },
    ],
    xAxis: [
      { type: "category", data: dates, boundaryGap: true, ...axisStyle() },
      { type: "category", data: dates, gridIndex: 1, boundaryGap: true, ...axisStyle() },
      { type: "category", data: dates, gridIndex: 2, boundaryGap: true, ...axisStyle() },
      { type: "category", data: dates, gridIndex: 3, boundaryGap: true, ...axisStyle() },
    ],
    yAxis: [
      { scale: true, position: "right", ...axisStyle() },
      { gridIndex: 1, position: "right", ...axisStyle() },
      { gridIndex: 2, position: "right", ...axisStyle() },
      { gridIndex: 3, position: "right", ...axisStyle() },
    ],
    series: [
      {
        name: "K线",
        type: "candlestick",
        data: recent.map((r) => [r.open, r.close, r.low, r.high]),
        itemStyle: { color: "#ff5364", color0: "#28c76f", borderColor: "#ff5364", borderColor0: "#28c76f" },
        markLine: {
          symbol: "none",
          label: { color: baseTextColor(), fontSize: 10 },
          lineStyle: { type: "dashed", opacity: 0.72 },
          data: [
            { name: `压力 ${fmt(risk.resistance, 2)}`, yAxis: risk.resistance, lineStyle: { color: "#ff5364" } },
            { name: `支撑 ${fmt(risk.support, 2)}`, yAxis: risk.support, lineStyle: { color: "#2f9cff" } },
            { name: `风控 ${fmt(risk.stopLoss, 2)}`, yAxis: risk.stopLoss, lineStyle: { color: "#f2a93b" } },
          ],
        },
      },
      { name: "MA5", type: "line", smooth: true, data: ma5, showSymbol: false, itemStyle: { color: "#f6ad55" } },
      { name: "MA20", type: "line", smooth: true, data: ma20, showSymbol: false, itemStyle: { color: "#42a5f5" } },
      { name: "MA60", type: "line", smooth: true, data: ma60, showSymbol: false, itemStyle: { color: "#d946ef" } },
      { name: "K", type: "line", xAxisIndex: 1, yAxisIndex: 1, data: kdj.k, showSymbol: false, itemStyle: { color: "#f59e0b" } },
      { name: "D", type: "line", xAxisIndex: 1, yAxisIndex: 1, data: kdj.d, showSymbol: false, itemStyle: { color: "#38bdf8" } },
      { name: "J", type: "line", xAxisIndex: 1, yAxisIndex: 1, data: kdj.j, showSymbol: false, itemStyle: { color: "#ec4899" } },
      { name: "成交量", type: "bar", xAxisIndex: 2, yAxisIndex: 2, data: recent.map((r) => r.volume), itemStyle: { color: (p) => Number(recent[p.dataIndex]?.close) >= Number(recent[p.dataIndex]?.open) ? "#ff5364" : "#28c76f" } },
      { name: "MACD", type: "bar", xAxisIndex: 3, yAxisIndex: 3, data: macd.macd, itemStyle: { color: (p) => Number(p.value) >= 0 ? "#ff5364" : "#28c76f" } },
      { name: "DIFF", type: "line", xAxisIndex: 3, yAxisIndex: 3, data: macd.diff, showSymbol: false, itemStyle: { color: "#f59e0b" } },
      { name: "DEA", type: "line", xAxisIndex: 3, yAxisIndex: 3, data: macd.dea, showSymbol: false, itemStyle: { color: "#38bdf8" } },
    ],
  });
}

function renderOrderbook(meta, latest) {
  const price = Number(latest.close ?? meta.close);
  const volume = Number(latest.volume ?? meta.volume ?? 0);
  const rows = [];
  for (let i = 5; i >= 1; i -= 1) rows.push({ side: `卖${i}`, price: price + i * 0.01, lots: Math.max(8, Math.round(volume / 10000 / (i + 2))) });
  for (let i = 1; i <= 5; i += 1) rows.push({ side: `买${i}`, price: price - i * 0.01, lots: Math.max(8, Math.round(volume / 12000 / (i + 1))) });
  $("#stockOrderbook").innerHTML = rows.map((row) => `
    <div class="${row.side.startsWith("卖") ? "ask" : "bid"}">
      <span>${row.side}</span>
      <strong>${fmt(row.price, 2)}</strong>
      <em>${fmt(row.lots, 0)}</em>
    </div>
  `).join("");
  $("#stockQuoteFacts").innerHTML = [
    ["昨收", fmt(price / (1 + Number(meta.pct_1d || 0) / 100), 2)],
    ["开盘", fmt(latest.open, 2)],
    ["最高", fmt(latest.high, 2)],
    ["最低", fmt(latest.low, 2)],
    ["成交额", yi(latest.amount ?? meta.amount)],
    ["量比20日", fmt(meta.volume_ratio_20d, 2)],
    ["市值/流通", meta.market_cap ? yi(meta.market_cap) : "--"],
    ["风险", meta.risk_flags || "无"],
  ].map(([label, value]) => `<div><span>${label}</span><strong>${escapeHtml(value)}</strong></div>`).join("");
}

function renderProfile(meta) {
  $("#stockProfileList").innerHTML = [
    ["所属主题", meta.security_theme || "--"],
    ["真实概念", shortConcepts(meta) || "--"],
    ["行业", meta.industry || "--"],
    ["板块数量", meta.board_count || "--"],
    ["交易所板块", meta.sector || "--"],
    ["数据质量", meta.repair_status || meta.data_quality_level || "clean"],
    ["来源关系", meta.source_relation || "--"],
  ].map(([label, value]) => `<div><span>${label}</span><strong>${escapeHtml(value)}</strong></div>`).join("");
}

function renderSignals(meta, rows, risk) {
  const latest = rows.at(-1) || {};
  const signals = [
    ["Professional", `${meta.professional_level || "--"} / ${fmt(meta.professional_score, 1)}`],
    ["AKQ", `${meta.akquant_factor_level || "--"} / ${fmt(meta.akquant_factor_score, 1)}`],
    ["RPS60", fmt(meta.rps60, 1)],
    ["距MA20", pct(cleanMetric(meta, "distance_ma20_pct"))],
    ["20日动量", pct(cleanMetric(meta, "momentum_20d"))],
    ["买点状态", meta.buy_point_status || "--"],
    ["均线结构", meta.ma_trend_status || "--"],
    ["止损参考", `${fmt(risk.stopLoss, 2)} (${pct(-risk.stopLossPct)})`],
    ["下一观察", meta.next_day_watch_point || "--"],
    ["最新K线", `${latest.date || "--"} 收 ${fmt(latest.close, 2)}`],
  ];
  $("#stockSignalList").innerHTML = signals.map(([label, value]) => `<div><span>${label}</span><strong>${escapeHtml(value)}</strong></div>`).join("");
}

function renderInsights(meta, rows, risk) {
  const latest = rows.at(-1) || {};
  const sector = (DATA.sector?.items || []).find((item) => item.industry === meta.security_theme)
    || (DATA.sector?.industry_items || []).find((item) => item.industry === meta.industry)
    || {};
  const values = [
    ["最新价", fmt(latest.close ?? meta.close, 2)],
    ["1日涨跌", pct(latest.pct_1d ?? meta.pct_1d)],
    ["20日涨跌", pct(cleanMetric(meta, "pct_20d"))],
    ["距MA20", pct(cleanMetric(meta, "distance_ma20_pct"))],
    ["RPS60", fmt(meta.rps60, 1)],
    ["Professional", meta.professional_level || "--"],
    ["AKQ", meta.akquant_factor_level || "--"],
    ["主题强度", `${fmt(sector.sector_strength_score, 1)} / 排名 ${sector.rank || meta.sector_rank || "--"}`],
    ["20日支撑", fmt(risk.support, 2)],
    ["20日压力", fmt(risk.resistance, 2)],
    ["风控线", fmt(risk.stopLoss, 2)],
    ["收益风险比", fmt(risk.rewardRisk, 2)],
  ];
  $("#stockInsightGrid").innerHTML = values.map(([label, value]) => `
    <div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>
  `).join("");
  $("#stockRiskLabel").textContent = `风险：${meta.risk_flags || "无"}`;
}

function evidenceForStock(code, meta = {}) {
  const watch = (DATA.watchlist || []).find((r) => r.stock_code === code);
  const pro = (DATA.factor?.professional_top || []).find((r) => r.stock_code === code);
  const akq = (DATA.factor?.akq_top || []).find((r) => r.stock_code === code);
  const chan = (DATA.chanlun?.items || []).find((r) => r.stock_code === code);
  return [
    (meta.concept_tags || meta.all_boards) && { title: "真实概念源", text: `a-stock-data / 东财 slist：核心主题 ${meta.security_theme || "--"}；概念 ${shortConcepts(meta) || "--"}；原始归属 ${meta.board_count || "--"} 个板块。` },
    watch && { title: "系统观察池", text: watch.selection_reason || `${watch.unified_watchlist_score} 分` },
    { title: "Professional", text: `${meta.professional_level || pro?.professional_level || "--"} / ${fmt(meta.professional_score ?? pro?.professional_score, 1)}，${meta.signal_types || pro?.signal_types || "暂无触发信号"}。` },
    { title: "AKQ", text: `${meta.akquant_factor_level || akq?.akquant_factor_level || "--"} / ${fmt(meta.akquant_factor_score ?? akq?.akquant_factor_score, 1)}，${meta.professional_cross_signal || akq?.professional_cross_signal || "暂无共振说明"}。` },
    { title: "交易观察", text: `成交额 ${yi(meta.amount)}，MA结构 ${meta.ma_trend_status || "--"}，买点状态 ${meta.buy_point_status || "--"}，下一观察点：${meta.next_day_watch_point || "--"}。` },
    meta.repair_status && meta.repair_status !== "clean" && { title: "数据修复", text: `${meta.repair_status}：${meta.repair_actions || "--"}。页面排序与智能体解释优先使用 clean 字段。` },
    chan && { title: "缠论", text: chan.chan_structure_summary || `分型 ${chan.fractal_count || "--"}，笔 ${chan.stroke_count || "--"}，中枢 ${chan.center_count || "--"}。` },
  ].filter(Boolean);
}

function renderEvidence(meta, rows, risk) {
  const latest = rows.at(-1) || {};
  $("#stockEvidenceDate").textContent = latest.date || DATA.market?.latest_trade_date || "--";
  $("#stockEvidence").innerHTML = evidenceForStock(state.code, meta).map((item) => `
    <div class="evidence-item"><strong>${escapeHtml(item.title)}</strong><p>${escapeHtml(item.text)}</p></div>
  `).join("");
  const market = DATA.market || {};
  const items = [
    { label: "市场闸门", date: market.latest_trade_date || latest.date, text: `${market.regime || "--"}：${market.reason || "暂无市场解释"}` },
    { label: "价格结构", date: latest.date, text: `收盘 ${fmt(latest.close, 2)}，MA20 ${fmt(latest.ma20, 2)}，距 MA20 ${pct(cleanMetric(meta, "distance_ma20_pct"))}。` },
    { label: "买点/风控", date: latest.date, text: `买点状态 ${meta.buy_point_status || "--"}，20日支撑 ${fmt(risk.support, 2)}，风控线 ${fmt(risk.stopLoss, 2)}。` },
    { label: "因子证据", date: latest.date, text: `Professional ${meta.professional_level || "--"} / ${fmt(meta.professional_score, 1)}，AKQ ${meta.akquant_factor_level || "--"} / ${fmt(meta.akquant_factor_score, 1)}。` },
    meta.repair_status && meta.repair_status !== "clean" && { label: "数据修复审计", date: latest.date, text: `${meta.repair_status}：${meta.repair_actions || "已进入复核队列"}。` },
    meta.next_day_watch_point && { label: "下一观察", date: latest.date, text: meta.next_day_watch_point },
  ].filter(Boolean);
  $("#stockTimeline").innerHTML = items.map((item) => `
    <div class="timeline-item">
      <span>${escapeHtml(item.date || "--")}</span>
      <strong>${escapeHtml(item.label)}</strong>
      <p>${escapeHtml(item.text)}</p>
    </div>
  `).join("");
}

function showEmpty(message) {
  $("#stockKlineStatus").textContent = message;
  setChart("stockMainChart", { title: { text: message, left: "center", top: "middle", textStyle: { color: baseTextColor(), fontSize: 16 } } });
}

async function renderStock() {
  const loaded = await loadKlinePeriod(state.code, state.period);
  const rows = loaded?.items || [];
  const meta = { ...stockByCode(state.code), ...(loaded?.meta || {}) };
  const latest = rows.at(-1) || meta;
  renderHeader(meta, latest);
  if (!rows.length) {
    const message = state.period === "weekly"
      ? "暂无可聚合的日线缓存"
      : `暂无${klinePeriodLabel(state.period)}缓存，分钟线后台正在分批补齐`;
    showEmpty(message);
    renderOrderbook(meta, latest);
    renderProfile(meta);
    renderSignals(meta, [], buildRiskPlan([], meta));
    renderInsights(meta, [], buildRiskPlan([], meta));
    renderEvidence(meta, [], buildRiskPlan([], meta));
    return;
  }
  $("#stockKlineStatus").textContent = `${klinePeriodLabel(state.period)} · ${rows.length} 根 · ${rows.at(-1)?.date || ""}`;
  renderMainChart(rows, meta);
  const risk = buildRiskPlan(rows, meta);
  renderOrderbook(meta, rows.at(-1) || meta);
  renderProfile(meta);
  renderSignals(meta, rows, risk);
  renderInsights(meta, rows, risk);
  renderEvidence(meta, rows, risk);
}

function switchStock(code) {
  const clean = String(code || "").replace(/\D/g, "").padStart(6, "0");
  if (!clean || clean === "000000") return;
  state.code = clean;
  history.replaceState(null, "", `./stock.html?code=${clean}`);
  renderStock();
}

function renderSearchResults(query) {
  const panel = $("#stockSearchResults");
  const needle = String(query || "").trim();
  if (!needle) {
    panel.hidden = true;
    panel.innerHTML = "";
    return;
  }
  const rows = [...stockUniverse().values()].filter((row) => [
    row.stock_code,
    row.stock_name,
    row.security_theme,
    row.concept_tags,
    row.all_boards,
    row.industry,
  ].some((value) => String(value || "").includes(needle))).slice(0, 12);
  panel.hidden = false;
  panel.innerHTML = rows.length ? rows.map((row) => `
    <button data-code="${escapeHtml(row.stock_code)}" type="button">
      <strong>${escapeHtml(row.stock_name || row.stock_code)} ${escapeHtml(row.stock_code)}</strong>
      <span>${escapeHtml(row.security_theme || shortConcepts(row, 2) || row.industry || "")}</span>
    </button>
  `).join("") : "<p>没有匹配结果</p>";
  panel.querySelectorAll("button[data-code]").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("#stockSearchInput").value = "";
      panel.hidden = true;
      switchStock(btn.dataset.code);
    });
  });
}

function bindEvents() {
  $("#stockBack").addEventListener("click", () => {
    if (history.length > 1) history.back();
    else location.href = "./a_share_dashboard.html";
  });
  $("#stockAddWatch").addEventListener("click", () => toggleCustomWatch(state.code));
  $("#sideWatchBtn").addEventListener("click", () => toggleCustomWatch(state.code));
  $("#stockThemeToggle").addEventListener("click", () => {
    document.body.classList.toggle("dark");
    setTimeout(renderStock, 50);
  });
  $("#stockPeriodbar").querySelectorAll("button[data-period]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.period = btn.dataset.period;
      $("#stockPeriodbar").querySelectorAll("button[data-period]").forEach((item) => item.classList.toggle("active", item === btn));
      renderStock();
    });
  });
  $$(".side-tab-head button").forEach((btn) => {
    btn.addEventListener("click", () => {
      $$(".side-tab-head button").forEach((item) => item.classList.toggle("active", item === btn));
      $$(".side-tab-body").forEach((body) => body.classList.remove("active"));
      $(`#sideTab${btn.dataset.sideTab[0].toUpperCase()}${btn.dataset.sideTab.slice(1)}`)?.classList.add("active");
    });
  });
  $("#stockSearchInput").addEventListener("input", (event) => renderSearchResults(event.target.value));
  $("#stockSearchInput").addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    const value = event.target.value;
    const exact = [...stockUniverse().values()].find((row) => row.stock_code === value || row.stock_name === value);
    if (exact) switchStock(exact.stock_code);
  });
  window.addEventListener("resize", () => chart("stockMainChart")?.resize());
}

function boot() {
  state.code = getInitialCode();
  bindEvents();
  renderStock();
}

boot();
