const DATA = window.__A_SHARE_DASHBOARD_DATA__ || {};
const SCREENER = window.__A_SHARE_SCREENER_DATA__ || { items: [] };
const state = {
  view: "overview",
  theme: localStorage.getItem("aShareTheme") || "light",
  conditions: [],
  conditionMode: localStorage.getItem("aShareConditionMode") || "all",
  screenerRows: [],
  screenerAllRows: [],
  screenerPage: 1,
  screenerPageSize: 100,
  visibleScreenerColumns: [],
  quoteRows: [],
  quotePage: 1,
  quotePageSize: 100,
  selectedSector: "",
  selectedStock: "",
  llmTab: "themes",
  klineCache: {},
  customWatchlist: JSON.parse(localStorage.getItem("aShareCustomWatchlist") || "[]"),
  modalStock: "",
  modalPeriod: "daily",
  agentLastPayload: null,
  chanRows: [],
  selectedChanCode: "",
};

const NAV = [
  ["overview", "总览", "⌂", "市场状态、观察池、行业和消息"],
  ["market", "大盘情绪", "◇", "情绪温度、宽度和成交额"],
  ["sector", "行业", "▧", "行业热力、资金和强势股"],
  ["screener", "量化因子选股", "⌕", "条件筛选和策略保存"],
  ["quote", "行情", "▤", "全市场行情表和 K 线"],
  ["watchlist", "自选", "☆", "观察池和 paper trading"],
  ["backtest", "回测", "↗", "资金曲线和回撤"],
  ["llm", "LLM分析", "☷", "主题、新闻和研报解释"],
  ["chanlun", "缠论", "∿", "分型、笔、中枢、买点候选"],
  ["quality", "数据质量", "!", "行情异常、缺失字段和每日构建检查"],
  ["agent", "AI智能体", "◉", "对话问答和证据矩阵"],
  ["robot", "机器人与数据", "⚙", "机器人状态、数据覆盖、同步结果"],
  ["index", "大盘走势", "⬆", "大盘指数 K 线和走势"],
  ["strategies", "策略合辑", "≡", "策略解释合集"],
  ["alerts", "预警时间线", "⚠", "预警、异常和修复记录"],
  ["audit", "数据审计", "⟁", "失败任务、审计摘要和复核"],
];

const SCREENER_COLUMNS = [
  ["code", "代码", (r) => stockLink(r)],
  ["name", "名称", (r) => r.stock_name],
  ["theme", "主题", (r) => r.security_theme || r.industry],
  ["concepts", "真实概念", (r) => shortConcepts(r)],
  ["industry", "行业", (r) => r.industry],
  ["close", "收盘", (r) => fmt(r.close, 2)],
  ["pct1", "1日", (r) => colorPct(r.pct_1d)],
  ["rps60", "RPS60", (r) => fmt(r.rps60, 1)],
  ["momentum20", "20日涨", (r) => colorPct(cleanMetric(r, "momentum_20d"))],
  ["distanceMa20", "距MA20", (r) => colorPct(cleanMetric(r, "distance_ma20_pct"))],
  ["akq", "AKQ", (r) => `${r.akquant_factor_level} / ${fmt(r.akquant_factor_score, 1)}`],
  ["pro", "Pro", (r) => `${r.professional_level || "--"} / ${fmt(r.professional_score, 1)}`],
  ["watchlist", "观察池", (r) => r.is_watchlist ? `#${r.position_rank}` : "--"],
  ["cross", "共振", (r) => r.professional_cross_signal],
  ["buyPoint", "买点", (r) => r.buy_point_status || "--"],
  ["nextWatch", "观察点", (r) => r.next_day_watch_point || "--"],
  ["risk", "风险", (r) => riskBadge(r)],
];

const DEFAULT_SCREENER_COLUMNS = ["code", "name", "theme", "close", "pct1", "rps60", "momentum20", "distanceMa20", "akq", "pro", "watchlist", "cross", "risk"];
const AGENT_API_BASE = "http://127.0.0.1:8766";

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

function splitPipes(value) {
  return String(value || "")
    .split("|")
    .map((item) => item.trim())
    .filter(Boolean);
}

function shortConcepts(row = {}, limit = 4) {
  const tags = splitPipes(row.concept_tags || row.all_boards);
  return tags.slice(0, limit).join(" / ");
}

function matchesStockQuery(row = {}, query = "") {
  const needle = String(query || "").trim();
  if (!needle) return true;
  return [
    row.stock_code,
    row.stock_name,
    row.security_theme,
    row.concept_tags,
    row.all_boards,
    row.industry_boards,
    row.region_boards,
    row.industry,
    row.sector,
    row.concept,
  ].some((value) => String(value || "").includes(needle));
}

function yi(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  return `${fmt(Number(value) / 1e8, 2)}亿`;
}

function amountYi(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  return `${fmt(value, 1)}亿`;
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

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function chart(id) {
  const el = document.getElementById(id);
  if (!el || !window.echarts) return null;
  const old = echarts.getInstanceByDom(el);
  return old || echarts.init(el);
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
    axisLine: { lineStyle: { color: "#c7ccd6" } },
    axisLabel: { color: baseTextColor() },
    splitLine: { lineStyle: { color: "rgba(130,140,160,.25)" } },
  };
}

function initNav() {
  $("#nav").innerHTML = NAV.map(([id, label, icon]) => `
    <button type="button" data-view="${id}" class="${id === state.view ? "active" : ""}">
      <span class="nav-icon">${icon}</span><span>${label}</span>
    </button>
  `).join("");
  $$("#nav button").forEach((btn) => btn.addEventListener("click", () => navigate(btn.dataset.view)));
  $$("[data-nav-target]").forEach((btn) => btn.addEventListener("click", () => navigate(btn.dataset.navTarget)));
}

function navigate(view) {
  state.view = view;
  window.scrollTo({ top: 0, left: 0, behavior: "auto" });
  $$(".view").forEach((el) => el.classList.toggle("active", el.id === `view-${view}`));
  $$("#nav button").forEach((el) => el.classList.toggle("active", el.dataset.view === view));
  const item = NAV.find(([id]) => id === view);
  if (item) {
    $("#pageTitle").textContent = item[1];
    $("#pageSubtitle").textContent = item[3];
  }
  requestAnimationFrame(renderCharts);
}

function initShell() {
  document.body.classList.toggle("dark", state.theme === "dark");
  $("#sidebarToggle").addEventListener("click", () => $("#sidebar").classList.toggle("collapsed"));
  $("#themeToggle").addEventListener("click", () => {
    state.theme = state.theme === "dark" ? "light" : "dark";
    localStorage.setItem("aShareTheme", state.theme);
    document.body.classList.toggle("dark", state.theme === "dark");
    setTimeout(renderCharts, 80);
  });
  $("#refreshData").addEventListener("click", () => window.location.reload());
}

function renderStatus() {
  const m = DATA.market || {};
  $("#latestDate").textContent = m.latest_trade_date || "--";
  $("#sideDate").textContent = m.latest_trade_date || "--";
  $("#marketRegime").textContent = m.regime || "--";
  $("#stockCount").textContent = m.stock_count ? `${m.stock_count} 只` : "--";
  $("#generatedAt").textContent = DATA.meta?.generated_at || "--";
}

function renderOverview() {
  const m = DATA.market || {};
  $("#overviewRegime").textContent = (m.regime || "--").toUpperCase();
  $("#overviewReason").textContent = m.reason || "--";
  $("#overviewAdvance").textContent = `上涨 ${m.up_count || 0} / 下跌 ${m.down_count || 0}`;
  $("#overviewMa20").textContent = `MA20 上方 ${fmt(m.above_ma20_ratio)}%`;
  $("#overviewAmount").textContent = `成交额 ${amountYi(m.total_amount_yi)}`;
  $("#temperature").textContent = `${fmt(m.temperature, 0)}%`;
  $("#watchlistCount").textContent = `${(DATA.watchlist || []).length}`;
  $("#newsCount").textContent = `${DATA.news?.items?.length || 0}`;

  table("#overviewWatchlistTable", DATA.watchlist || [], [
    ["排名", (r) => r.position_rank],
    ["代码", (r) => stockLink(r)],
    ["名称", (r) => r.stock_name],
    ["统一分", (r) => fmt(r.unified_watchlist_score, 2)],
    ["Pro", (r) => `${r.professional_level || "--"} / ${fmt(r.professional_score, 1)}`],
    ["AKQ", (r) => `${r.akquant_factor_level || "--"} / ${fmt(r.akquant_factor_score, 1)}`],
    ["状态", (r) => r.paper_status || "--"],
  ]);

  const news = DATA.news?.items || [];
  $("#overviewNews").innerHTML = news.slice(0, 5).map((item) => `
    <article class="news-item">
      <strong>${escapeHtml(item.title)}</strong>
      <p>${escapeHtml(item.category || "")} · ${escapeHtml(item.impact || "")} · ${escapeHtml(item.theme || "")}</p>
      <p>${escapeHtml(item.summary || item.reason || "")}</p>
    </article>
  `).join("") || "<p>暂无新闻数据。</p>";
  renderOverviewSearch();
}

function renderOverviewSearch() {
  const input = $("#overviewSearch");
  const tableEl = $("#overviewSearchTable");
  const countEl = $("#overviewSearchCount");
  if (!input || !tableEl || !countEl) return;
  const query = input.value.trim();
  if (!query) {
    countEl.textContent = "输入代码、名称、概念或行业";
    tableEl.innerHTML = `
      <tbody>
        <tr><td>可搜索全市场股票、真实概念标签、证监会行业和本地策略字段。</td></tr>
      </tbody>
    `;
    return;
  }
  const exact = (row) => row.stock_code === query || String(row.stock_name || "").includes(query);
  const rows = Array.from(stockUniverse().values())
    .filter((row) => matchesStockQuery(row, query))
    .sort((a, b) => Number(exact(b)) - Number(exact(a)) || Number(cleanMetric(b, "visual_screener_score") || b.amount || 0) - Number(cleanMetric(a, "visual_screener_score") || a.amount || 0));
  countEl.textContent = `命中 ${rows.length} 只`;
  table("#overviewSearchTable", rows.slice(0, 30), [
    ["代码", (r) => stockLink(r)],
    ["名称", (r) => r.stock_name],
    ["主题", (r) => r.security_theme || r.industry],
    ["真实概念", (r) => shortConcepts(r)],
    ["最新价", (r) => fmt(r.close, 2)],
    ["20日", (r) => colorPct(cleanMetric(r, "pct_20d") ?? cleanMetric(r, "momentum_20d"))],
    ["Pro", (r) => r.professional_level || "--"],
    ["AKQ", (r) => r.akquant_factor_level || "--"],
  ]);
}

function stockLink(row) {
  const code = escapeHtml(row.stock_code || "");
  const watched = isCustomWatched(row.stock_code);
  return `
    <div class="stock-actions">
      <button class="ghost-btn stock-page-open" data-code="${code}" type="button">${code}</button>
      <button class="ghost-btn stock-open" data-code="${code}" type="button">K线</button>
      <button class="watch-add ${watched ? "active" : ""}" data-code="${code}" type="button">${watched ? "已自选" : "+自选"}</button>
    </div>
  `;
}

function table(selector, rows, columns) {
  const el = $(selector);
  if (!el) return;
  el.innerHTML = `
    <thead><tr>${columns.map(([label]) => `<th>${label}</th>`).join("")}</tr></thead>
    <tbody>
      ${rows.map((row) => `
        <tr>${columns.map(([, render]) => `<td>${renderCell(render(row), row)}</td>`).join("")}</tr>
      `).join("")}
    </tbody>
  `;
  el.querySelectorAll(".stock-page-open").forEach((btn) => btn.addEventListener("click", () => openStockPage(btn.dataset.code)));
  el.querySelectorAll(".stock-open").forEach((btn) => btn.addEventListener("click", () => openStock(btn.dataset.code)));
  el.querySelectorAll(".watch-add").forEach((btn) => btn.addEventListener("click", (event) => {
    event.stopPropagation();
    toggleCustomWatch(btn.dataset.code);
  }));
}

function renderCell(value) {
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : fmt(value);
  return value ?? "--";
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
    if (row?.stock_code && !map.has(row.stock_code)) map.set(row.stock_code, row);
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
  const exists = isCustomWatched(clean);
  if (exists) {
    state.customWatchlist = state.customWatchlist.filter((item) => item.stock_code !== clean);
  } else {
    const source = stockByCode(clean);
    state.customWatchlist.unshift({
      stock_code: clean,
      stock_name: source.stock_name || clean,
      industry: source.industry || "",
      security_theme: source.security_theme || "",
      close: source.close,
      added_at: new Date().toLocaleString("zh-CN", { hour12: false }),
    });
  }
  localStorage.setItem("aShareCustomWatchlist", JSON.stringify(state.customWatchlist));
  refreshWatchButtons();
  if (state.modalStock === clean) {
    $("#modalAddWatch").textContent = isCustomWatched(clean) ? "已自选" : "+自选";
    $("#modalAddWatch").classList.toggle("active", isCustomWatched(clean));
  }
  renderWatchlist();
  renderStockActions(stockByCode(clean), clean);
}

function refreshWatchButtons() {
  $$(".watch-add").forEach((btn) => {
    const watched = isCustomWatched(btn.dataset.code);
    btn.classList.toggle("active", watched);
    btn.textContent = watched ? "已自选" : "+自选";
  });
}

function renderCharts() {
  renderOverviewCharts();
  if (state.view === "market") renderMarket();
  if (state.view === "sector") renderSector();
  if (state.view === "quote") renderQuoteChart();
  if (state.view === "backtest") renderBacktest();
  if (state.view === "chanlun") {
    const row = (state.chanRows || DATA.chanlun?.items || []).find((item) => item.stock_code === state.selectedChanCode)
      || (state.chanRows || DATA.chanlun?.items || [])[0];
    renderChanlunDetail(row);
  }
  if (state.view === "robot") renderRobot();
  if (state.view === "index") renderIndex();
  if (state.view === "strategies") renderStrategies();
  if (state.view === "alerts") renderAlerts();
  if (state.view === "audit") renderAudit();
}

function renderOverviewCharts() {
  const m = DATA.market || {};
  setChart("chartGauge", {
    series: [{
      type: "gauge",
      min: 0,
      max: 100,
      radius: "92%",
      progress: { show: true, width: 10, itemStyle: { color: "#1688e8" } },
      axisLine: { lineStyle: { width: 10, color: [[0.35, "#28c76f"], [0.7, "#f2a93b"], [1, "#ef476f"]] } },
      pointer: { width: 4 },
      detail: { show: false },
      axisLabel: { show: false },
      axisTick: { show: false },
      splitLine: { show: false },
      data: [{ value: m.temperature || 0 }],
    }],
  });

  const sectors = (DATA.sector?.items || []).slice(0, 12).reverse();
  setChart("chartSectorTop", {
    grid: { left: 110, right: 20, top: 20, bottom: 20 },
    xAxis: { type: "value", ...axisStyle() },
    yAxis: { type: "category", data: sectors.map((s) => s.industry), ...axisStyle() },
    series: [{
      type: "bar",
      data: sectors.map((s) => s.sector_strength_score),
      itemStyle: { color: "#1688e8", borderRadius: [0, 4, 4, 0] },
    }],
  });

  const dist = DATA.market?.distribution || [];
  setChart("chartDistribution", {
    grid: { left: 50, right: 20, top: 30, bottom: 42 },
    xAxis: { type: "category", data: dist.map((d) => d.bucket), ...axisStyle() },
    yAxis: { type: "value", ...axisStyle() },
    series: [{
      type: "bar",
      data: dist.map((d) => d.count),
      itemStyle: { color: (p) => (p.dataIndex < 4 ? "#28c76f" : "#ef476f") },
    }],
  });
}

function renderMarket() {
  const m = DATA.market || {};
  $("#mTemp").textContent = `${fmt(m.temperature, 0)}%`;
  $("#mAmount").textContent = amountYi(m.total_amount_yi);
  $("#mUpDown").textContent = `${m.up_count || 0}/${m.down_count || 0}`;
  $("#mMa20").textContent = `${fmt(m.above_ma20_ratio)}%`;

  const windowSize = Number($("#marketWindow").value || 60);
  const series = (m.series || []).slice(-windowSize);
  const dates = series.map((d) => d.date);
  setChart("chartMarketAmount", {
    tooltip: { trigger: "axis" },
    grid: { left: 60, right: 24, top: 34, bottom: 42 },
    xAxis: { type: "category", data: dates, ...axisStyle() },
    yAxis: { type: "value", name: "亿", ...axisStyle() },
    series: [
      { name: "成交额", type: "bar", data: series.map((d) => d.amount_yi), itemStyle: { color: "#2f6dcc" } },
      { name: "趋势", type: "line", smooth: true, data: movingAvg(series.map((d) => d.amount_yi), 5), itemStyle: { color: "#f2c94c" } },
    ],
  });
  setChart("chartMarketBreadth", {
    tooltip: { trigger: "axis" },
    grid: { left: 52, right: 24, top: 34, bottom: 42 },
    legend: { top: 0, textStyle: { color: baseTextColor() } },
    xAxis: { type: "category", data: dates, ...axisStyle() },
    yAxis: { type: "value", name: "%", ...axisStyle() },
    series: [
      { name: "MA20 上方", type: "line", smooth: true, data: series.map((d) => d.above_ma20_ratio), itemStyle: { color: "#28c76f" } },
      { name: "中位收益", type: "line", smooth: true, data: series.map((d) => d.median_return), itemStyle: { color: "#ef476f" } },
    ],
  });
  setChart("chartUpDown", {
    tooltip: { trigger: "axis" },
    grid: { left: 52, right: 24, top: 34, bottom: 42 },
    xAxis: { type: "category", data: dates, ...axisStyle() },
    yAxis: { type: "value", ...axisStyle() },
    series: [
      { name: "上涨", type: "bar", data: series.map((d) => d.up_count), itemStyle: { color: "#ef476f" } },
      { name: "下跌", type: "bar", data: series.map((d) => -Math.abs(d.down_count || 0)), itemStyle: { color: "#28c76f" } },
    ],
  });
  setChart("chartMarketIndex", {
    tooltip: { trigger: "axis" },
    grid: { left: 52, right: 24, top: 34, bottom: 42 },
    xAxis: { type: "category", data: dates, ...axisStyle() },
    yAxis: { type: "value", scale: true, ...axisStyle() },
    series: [
      { name: "等权指数", type: "line", smooth: true, data: series.map((d) => d.market_index), itemStyle: { color: "#1688e8" } },
      { name: "MA20", type: "line", smooth: true, data: series.map((d) => d.market_ma20), itemStyle: { color: "#f2a93b" } },
    ],
  });
}

function movingAvg(values, n) {
  return values.map((_, i) => {
    const part = values.slice(Math.max(0, i - n + 1), i + 1).filter((v) => v !== null && v !== undefined);
    return part.length ? part.reduce((a, b) => a + Number(b || 0), 0) / part.length : null;
  });
}

function renderSector() {
  const mode = $("#sectorMode")?.value || "theme";
  const sort = $("#sectorSort").value;
  const query = $("#sectorSearch").value.trim();
  let rows = [...(mode === "industry" ? DATA.sector?.industry_items || [] : DATA.sector?.items || [])];
  if (query) rows = rows.filter((r) => String(r.industry).includes(query));
  rows.sort((a, b) => Number(cleanMetric(b, sort) || 0) - Number(cleanMetric(a, sort) || 0));
  $("#sectorRankTitle").textContent = mode === "industry" ? "证监会行业热力排行" : "真实概念热力排行";
  $("#sectorStockTitle").textContent = mode === "industry" ? "行业内强势股" : "概念内强势股";
  $("#sectorTableTitle").textContent = mode === "industry" ? "行业明细" : "概念明细";
  const top = rows.slice(0, 18).reverse();
  setChart("chartSectorRank", {
    tooltip: { trigger: "axis" },
    grid: { left: 140, right: 24, top: 24, bottom: 24 },
    xAxis: { type: "value", ...axisStyle() },
    yAxis: { type: "category", data: top.map((s) => s.industry), ...axisStyle() },
    series: [{
      type: "bar",
      data: top.map((s) => s[sort]),
      itemStyle: { color: (p) => (top[p.dataIndex].avg_pct_1d >= 0 ? "#ef476f" : "#28c76f"), borderRadius: [0, 4, 4, 0] },
    }],
  });
  table("#sectorTable", rows.slice(0, 80), [
    [mode === "industry" ? "行业" : "主题", (r) => `<button class="ghost-btn sector-open" data-sector="${escapeHtml(r.industry)}" type="button">${escapeHtml(r.industry)}</button>`],
    ["股票数", (r) => r.stock_count],
    ["1日均涨", (r) => colorPct(r.avg_pct_1d)],
    ["20日均涨", (r) => colorPct(r.avg_pct_20d)],
    ["成交额", (r) => amountYi(r.amount_yi)],
    ["上涨占比", (r) => `${fmt(r.up_ratio)}%`],
    ["Pro A", (r) => r.professional_a_count],
    ["AKQ-A", (r) => r.akq_a_count],
    ["观察池", (r) => r.watchlist_count],
    ["强度", (r) => fmt(r.sector_strength_score, 1)],
  ]);
  $("#sectorTable").querySelectorAll(".sector-open").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedSector = btn.dataset.sector;
      renderSectorStocks(state.selectedSector, mode);
    });
  });
  if (!rows.some((row) => row.industry === state.selectedSector)) state.selectedSector = rows[0]?.industry || "";
  renderSectorStocks(state.selectedSector, mode);
}

function renderSectorStocks(sector, mode = $("#sectorMode")?.value || "theme") {
  const stocks = (mode === "industry" ? DATA.sector?.industry_stocks?.[sector] : DATA.sector?.sector_stocks?.[sector]) || [];
  $("#sectorStockList").innerHTML = `
    <div class="stock-pill"><strong>${escapeHtml(sector || "暂无主题")}</strong><p>${mode === "industry" ? "行业" : "主题"}内强势股票 Top ${stocks.length}</p></div>
    ${stocks.map((s) => `
      <div class="stock-pill stock-row-pill">
        <button class="stock-open" data-code="${escapeHtml(s.stock_code)}" type="button">
          <strong>${escapeHtml(s.stock_name)} ${escapeHtml(s.stock_code)}</strong>
          <p>${escapeHtml(shortConcepts(s) || s.security_theme || s.industry || "")} · ${pct(s.pct_20d)} · 成交额 ${yi(s.amount)}</p>
        </button>
        <button class="watch-add ${isCustomWatched(s.stock_code) ? "active" : ""}" data-code="${escapeHtml(s.stock_code)}" type="button">${isCustomWatched(s.stock_code) ? "已自选" : "+自选"}</button>
      </div>
    `).join("")}
  `;
  $("#sectorStockList").querySelectorAll(".stock-open").forEach((btn) => btn.addEventListener("click", () => openStock(btn.dataset.code)));
  $("#sectorStockList").querySelectorAll(".watch-add").forEach((btn) => btn.addEventListener("click", () => toggleCustomWatch(btn.dataset.code)));
}

function colorPct(value) {
  return `<span class="${numClass(value)}">${pct(value)}</span>`;
}

function initScreener() {
  state.visibleScreenerColumns = readVisibleScreenerColumns();
  $("#conditionMode").value = state.conditionMode;
  renderScreenerColumnOptions();
  $$(".condition-column button[data-condition]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const condition = btn.dataset.condition;
      if (state.conditions.includes(condition)) {
        state.conditions = state.conditions.filter((c) => c !== condition);
        btn.classList.remove("active");
      } else {
        state.conditions.push(condition);
        btn.classList.add("active");
      }
      renderConditions();
    });
  });
  $("#addCustomCondition").addEventListener("click", () => {
    const c = `${$("#customField").value}:${$("#customOperator").value}:${$("#customValue").value || 0}`;
    if (!state.conditions.includes(c)) state.conditions.push(c);
    renderConditions();
  });
  $("#conditionMode").addEventListener("change", () => {
    state.conditionMode = $("#conditionMode").value || "all";
    localStorage.setItem("aShareConditionMode", state.conditionMode);
    renderScreener({ resetPage: true });
  });
  $("#toggleScreenerColumns").addEventListener("click", () => {
    $("#screenerColumnDrawer").hidden = !$("#screenerColumnDrawer").hidden;
  });
  $("#resetScreenerColumns").addEventListener("click", () => {
    state.visibleScreenerColumns = [...DEFAULT_SCREENER_COLUMNS];
    localStorage.setItem("aShareScreenerColumns", JSON.stringify(state.visibleScreenerColumns));
    renderScreenerColumnOptions();
    renderScreenerPage();
  });
  $("#applyScreener").addEventListener("click", () => renderScreener({ resetPage: true }));
  $("#saveStrategy").addEventListener("click", saveStrategy);
  $("#loadStrategies").addEventListener("click", renderStrategyDrawer);
  $("#closeStrategies").addEventListener("click", () => $("#strategyDrawer").hidden = true);
  $("#screenerSearch").addEventListener("input", () => renderScreener({ resetPage: true }));
  $("#screenerSort").addEventListener("change", () => renderScreener({ resetPage: true }));
  $("#hideAbnormalScreener").addEventListener("change", () => renderScreener({ resetPage: true }));
  $("#screenerPageSize").addEventListener("change", () => {
    state.screenerPageSize = Number($("#screenerPageSize").value || 100);
    renderScreener({ resetPage: true });
  });
  $("#prevScreenerPage").addEventListener("click", () => {
    state.screenerPage = Math.max(1, state.screenerPage - 1);
    renderScreenerPage();
  });
  $("#nextScreenerPage").addEventListener("click", () => {
    state.screenerPage += 1;
    renderScreenerPage();
  });
}

function readVisibleScreenerColumns() {
  try {
    const saved = JSON.parse(localStorage.getItem("aShareScreenerColumns") || "[]");
    const valid = saved.filter((key) => SCREENER_COLUMNS.some(([id]) => id === key));
    return valid.length ? valid : [...DEFAULT_SCREENER_COLUMNS];
  } catch {
    return [...DEFAULT_SCREENER_COLUMNS];
  }
}

function renderScreenerColumnOptions() {
  $("#screenerColumnOptions").innerHTML = SCREENER_COLUMNS.map(([id, label]) => `
    <label class="inline-toggle">
      <input class="screener-column-toggle" type="checkbox" value="${escapeHtml(id)}" ${state.visibleScreenerColumns.includes(id) ? "checked" : ""} />
      ${escapeHtml(label)}
    </label>
  `).join("");
  $$(".screener-column-toggle").forEach((input) => input.addEventListener("change", () => {
    const selected = $$(".screener-column-toggle").filter((el) => el.checked).map((el) => el.value);
    state.visibleScreenerColumns = selected.length ? selected : [...DEFAULT_SCREENER_COLUMNS];
    localStorage.setItem("aShareScreenerColumns", JSON.stringify(state.visibleScreenerColumns));
    renderScreenerPage();
  }));
}

function renderConditions() {
  $("#selectedConditions").innerHTML = state.conditions.map((c) => `
    <button class="chip remove-condition" data-condition="${escapeHtml(c)}" type="button">${escapeHtml(c)} ×</button>
  `).join("");
  $$(".remove-condition").forEach((btn) => btn.addEventListener("click", () => {
    state.conditions = state.conditions.filter((c) => c !== btn.dataset.condition);
    $$(".condition-column button").forEach((b) => b.classList.toggle("active", state.conditions.includes(b.dataset.condition)));
    renderConditions();
  }));
}

function renderScreener(options = {}) {
  const source = SCREENER.items?.length ? SCREENER.items : DATA.factor?.akq_top || [];
  let rows = [...source];
  const query = $("#screenerSearch").value.trim();
  if (query) {
    rows = rows.filter((r) => matchesStockQuery(r, query));
  }
  if ($("#hideAbnormalScreener").checked) {
    rows = rows.filter((r) => r.repair_status !== "unrepaired");
  }
  if (state.conditions.length) {
    rows = rows.filter((r) => {
      const results = state.conditions.map((c) => matchCondition(r, c));
      return state.conditionMode === "any" ? results.some(Boolean) : results.every(Boolean);
    });
  }
  const sort = $("#screenerSort").value || "visual_screener_score";
  rows.sort((a, b) => Number(cleanMetric(b, sort) || 0) - Number(cleanMetric(a, sort) || 0));
  state.screenerAllRows = rows;
  if (options.resetPage) state.screenerPage = 1;
  $("#screenerCount").textContent = `共 ${rows.length} 条`;
  renderScreenerSummary(rows);
  renderScreenerPage();
}

function renderScreenerSummary(rows) {
  const total = rows.length || 0;
  const watch = rows.filter((r) => r.is_watchlist).length;
  const cross = rows.filter((r) => r.is_cross_signal || String(r.professional_cross_signal || "").includes("共振")).length;
  const riskClean = rows.filter((r) => r.is_risk_clean || !r.risk_flags || r.risk_flags === "无").length;
  const abnormal = rows.filter((r) => r.abnormal_data_flag).length;
  const repaired = rows.filter((r) => r.repair_status === "repaired").length;
  const blocked = rows.filter((r) => r.repair_status === "unrepaired").length;
  $("#screenerSummary").innerHTML = [
    ["命中股票", total ? `${total} 只` : "--"],
    ["观察池命中", `${watch} 只`],
    ["因子共振", `${cross} 只`],
    ["风险干净", total ? `${fmt((riskClean / total) * 100, 1)}%` : "--"],
    ["修复/阻断", `${repaired}/${blocked} 只`],
  ].map(([label, value]) => `<div><span>${label}</span><strong>${value}</strong></div>`).join("");
}

function renderFactorGuide() {
  const guides = [
    ["Professional A", "综合筛选：先找值得重点观察的票", "它把趋势、成交额、板块强度、风险项、触发信号放在一起打分。通俗说：不是只看涨得猛，而是看“趋势像不像、钱够不够、板块强不强、风险有没有硬伤”。A 级适合进入重点观察，不等于立刻买。"],
    ["AKQ-A", "量化筛选：从全市场排序找强势票", "它更像机器打分，会看 RPS、20/60日涨幅、均线、回撤、波动、流动性。AKQ-A 代表近期量化形态靠前，适合做候选池排序，但要再看买点和市场环境。"],
    ["RPS60", "相对强度：这只股票是不是比大多数股票强", "RPS60 看近 60 个交易日相对全市场的排名。80 以上表示强于大部分股票。它适合找“已经被资金选出来”的票，但太高时也可能已经涨多了。"],
    ["20日涨幅 / Momentum 20D", "短期动量：最近一个月有没有明显走强", "它看近 20 个交易日涨跌幅。正数越高，说明短期资金越活跃；但如果涨幅过大又远离均线，可能不是机会，而是追高风险。"],
    ["距 MA20", "位置判断：现在是在趋势线上方还是偏离太远", "MA20 可以理解为短中期成本线。站上 MA20 说明趋势有修复；离 MA20 太远说明可能过热；跌破 MA20 则需要等重新站回或回踩确认。"],
    ["MA结构", "趋势骨架：均线是不是顺着涨", "多头排列通常代表中短期趋势比较顺；非完整多头说明趋势还没完全理顺。选股时它用来过滤很多“只反弹一天”的弱票。"],
    ["成交额 / 量比", "资金确认：有没有足够的钱在参与", "同样的涨幅，成交额大的更可信。量比高说明今天比过去更活跃，但异常放量也可能是短线兑现，所以要和位置、板块一起看。"],
    ["MACD / RSI", "动能与过热：上涨还有没有力，是否太拥挤", "MACD 偏趋势动能，RSI 偏超买超卖。MACD 转强更利于趋势延续；RSI 太高可能短线拥挤。它们只是辅助，不单独决定买卖。"],
    ["Professional Cross", "双模型共振：人工逻辑和量化逻辑是否一致", "当 Professional 和 AKQ 同时偏强，说明“规则筛选”和“量化排序”方向一致，可信度更高；如果一边强一边弱，就要看是刚启动还是已经走弱。"],
    ["Buy Point Quality", "买点质量：不是好股票就一定有好位置", "它判断是突破、回踩、修复、还是高位加速。真正实用的是：强票回踩不破、放量突破、趋势修复，比盲目追高更稳。"],
    ["Risk Flags", "风险闸门：先排除不能碰或要复核的情况", "包含 ST、数据异常、回撤过大、波动过高、流动性不足、风险扣分等。出现硬风险时，系统只允许观察或复核，不把它当作正常候选。"],
    ["市场状态 risk_on / risk_off", "仓位环境：大盘不好时好信号也要降级", "risk_on 时强势信号更容易延续；risk_off 时个股信号容易失效。系统会在市场差时自动降低追涨信号的优先级。"],
  ];
  $("#factorGuide").innerHTML = guides.map(([title, subtitle, text]) => `
    <article>
      <strong>${escapeHtml(title)}</strong>
      <span>${escapeHtml(subtitle)}</span>
      <p>${escapeHtml(text)}</p>
    </article>
  `).join("");
}

function renderScreenerPage() {
  const rows = state.screenerAllRows || [];
  const pageSize = state.screenerPageSize || 100;
  const pages = Math.max(1, Math.ceil(rows.length / pageSize));
  state.screenerPage = Math.min(Math.max(1, state.screenerPage), pages);
  const start = (state.screenerPage - 1) * pageSize;
  state.screenerRows = rows.slice(start, start + pageSize);
  $("#screenerPageInfo").textContent = `${state.screenerPage} / ${pages}`;
  $("#prevScreenerPage").disabled = state.screenerPage <= 1;
  $("#nextScreenerPage").disabled = state.screenerPage >= pages;
  const columns = SCREENER_COLUMNS
    .filter(([id]) => state.visibleScreenerColumns.includes(id))
    .map(([, label, render]) => [label, render]);
  table("#screenerTable", state.screenerRows, columns);
}

function riskBadge(row) {
  const text = row.risk_flags || "无";
  const status = row.repair_status || (row.abnormal_data_flag ? "unrepaired" : "clean");
  const cls = status === "unrepaired" ? "risk-bad" : (status === "repaired" ? "risk-warn" : (text === "无" ? "risk-ok" : "risk-warn"));
  const suffix = status === "repaired" ? " · 已修复" : (status === "unrepaired" ? " · 阻断" : "");
  return `<span class="${cls}">${escapeHtml(text + suffix)}</span>`;
}

function matchCondition(row, c) {
  if (c === "professional:A") return String(row.professional_level || "").includes("A");
  if (c === "akq:AKQ-A") return row.akquant_factor_level === "AKQ-A";
  if (c === "amount:high") return Number(row.amount || 0) >= 1e9;
  if (c === "rps60:80") return Number(row.rps60 || 0) >= 80;
  if (c === "ma:bull") return String(row.ma_trend_status || "").includes("多头") || Boolean(row.above_ma20);
  if (c === "risk:none") return row.is_risk_clean || !row.risk_flags || row.risk_flags === "无";
  if (c === "momentum:20") return Number(cleanMetric(row, "momentum_20d") ?? cleanMetric(row, "pct_20d") ?? 0) >= 20;
  if (c === "pullback") return String(row.signal_types || row.buy_point_status || "").includes("Pullback") || String(row.buy_point_status || "").includes("回踩");
  if (c === "trend") return String(row.signal_types || "").includes("Trend");
  if (c === "cross") return row.is_cross_signal || String(row.professional_cross_signal || "").includes("共振");
  if (c === "watchlist") return row.is_watchlist || String(row.watchlist_level || "").includes("watchlist");
  if (c === "sequoia") return Boolean(row.sequoia_hit);
  const [field, op, raw] = c.split(":");
  const left = Number(cleanMetric(row, field) || 0);
  const right = Number(raw || 0);
  return op === ">=" ? left >= right : left <= right;
}

function saveStrategy() {
  const name = $("#strategyName").value.trim() || `策略 ${new Date().toLocaleTimeString("zh-CN")}`;
  const strategies = JSON.parse(localStorage.getItem("aShareStrategies") || "[]");
  const previousVersions = strategies.filter((item) => item.name === name).length;
  strategies.unshift({
    name,
    version: previousVersions + 1,
    conditions: [...state.conditions],
    condition_mode: state.conditionMode,
    hide_abnormal: $("#hideAbnormalScreener").checked,
    sort: $("#screenerSort").value,
    visible_columns: [...state.visibleScreenerColumns],
    result_count: state.screenerAllRows.length,
    created_at: new Date().toISOString(),
  });
  localStorage.setItem("aShareStrategies", JSON.stringify(strategies.slice(0, 30)));
  renderStrategyDrawer();
}

function renderStrategyDrawer() {
  const drawer = $("#strategyDrawer");
  const strategies = JSON.parse(localStorage.getItem("aShareStrategies") || "[]");
  drawer.hidden = false;
  $("#strategyList").innerHTML = strategies.length ? strategies.map((item, index) => `
    <article class="strategy-item">
      <div>
        <strong>${escapeHtml(item.name)}</strong>
        <p>v${item.version || 1} · ${item.condition_mode === "any" ? "任一满足" : "全部满足"} · ${item.result_count ?? "--"} 只 · ${new Date(item.created_at).toLocaleString("zh-CN")}</p>
        <p>${escapeHtml((item.conditions || []).join(" / ")) || "无条件"}</p>
      </div>
      <button class="primary-btn apply-strategy" data-index="${index}" type="button">应用</button>
      <button class="ghost-btn delete-strategy" data-index="${index}" type="button">删除</button>
    </article>
  `).join("") : "<p>还没有保存策略。</p>";
  $$(".apply-strategy").forEach((btn) => btn.addEventListener("click", () => {
    const item = strategies[Number(btn.dataset.index)];
    state.conditions = [...(item.conditions || [])];
    state.conditionMode = item.condition_mode || "all";
    $("#conditionMode").value = state.conditionMode;
    localStorage.setItem("aShareConditionMode", state.conditionMode);
    $("#hideAbnormalScreener").checked = item.hide_abnormal !== false;
    if (item.sort) $("#screenerSort").value = item.sort;
    state.visibleScreenerColumns = (item.visible_columns || DEFAULT_SCREENER_COLUMNS).filter((key) => SCREENER_COLUMNS.some(([id]) => id === key));
    if (!state.visibleScreenerColumns.length) state.visibleScreenerColumns = [...DEFAULT_SCREENER_COLUMNS];
    localStorage.setItem("aShareScreenerColumns", JSON.stringify(state.visibleScreenerColumns));
    $$(".condition-column button").forEach((b) => b.classList.toggle("active", state.conditions.includes(b.dataset.condition)));
    renderConditions();
    renderScreenerColumnOptions();
    renderScreener({ resetPage: true });
  }));
  $$(".delete-strategy").forEach((btn) => btn.addEventListener("click", () => {
    strategies.splice(Number(btn.dataset.index), 1);
    localStorage.setItem("aShareStrategies", JSON.stringify(strategies));
    renderStrategyDrawer();
  }));
}

function renderQuote() {
  const query = $("#quoteSearch").value.trim();
  const sort = $("#quoteSort").value;
  let rows = [...(SCREENER.items?.length ? SCREENER.items : DATA.quote?.items || [])];
  if (query) {
    rows = rows.filter((r) => matchesStockQuery(r, query));
  }
  rows.sort((a, b) => Number(b[sort] || 0) - Number(a[sort] || 0));
  state.quoteRows = rows;
  renderQuotePage();
  if (!state.selectedStock && rows[0]) state.selectedStock = rows[0].stock_code;
  renderQuoteChart();
}

function renderQuotePage() {
  const rows = state.quoteRows || [];
  const pageSize = state.quotePageSize || 100;
  const pages = Math.max(1, Math.ceil(rows.length / pageSize));
  state.quotePage = Math.min(Math.max(1, state.quotePage), pages);
  const start = (state.quotePage - 1) * pageSize;
  $("#quoteCount").textContent = `共 ${rows.length} 条`;
  $("#quotePageInfo").textContent = `${state.quotePage} / ${pages}`;
  $("#prevQuotePage").disabled = state.quotePage <= 1;
  $("#nextQuotePage").disabled = state.quotePage >= pages;
  table("#quoteTable", rows.slice(start, start + pageSize), [
    ["代码", (r) => stockLink(r)],
    ["名称", (r) => r.stock_name],
    ["主题", (r) => r.security_theme || r.industry],
    ["真实概念", (r) => shortConcepts(r)],
    ["收盘", (r) => fmt(r.close, 2)],
    ["1日", (r) => colorPct(r.pct_1d)],
    ["20日", (r) => colorPct(cleanMetric(r, "pct_20d"))],
    ["60日", (r) => colorPct(cleanMetric(r, "pct_60d"))],
    ["成交额", (r) => yi(r.amount)],
  ]);
}

function openStock(code) {
  state.selectedStock = code;
  navigate("quote");
  renderQuote();
}

function openStockPage(code) {
  const clean = String(code || "").replace(/\D/g, "").padStart(6, "0");
  if (!clean || clean === "000000") return;
  window.location.href = `./stock.html?code=${encodeURIComponent(clean)}`;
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
    state.klineCache[code] = { meta: (SCREENER.items || []).find((r) => r.stock_code === code) || {}, items: DATA.quote.kline[code] };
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
    const items = aggregateWeeklyKline(daily?.items || []);
    const payload = { meta: { ...(daily?.meta || {}), period: "weekly", source: "derived_from_daily" }, items };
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
    const volume = sorted.reduce((sum, r) => sum + Number(r.volume || 0), 0);
    const amount = sorted.reduce((sum, r) => sum + Number(r.amount || r.turnover || 0), 0);
    return {
      date: `${key} · ${String(last.date || "").slice(0, 10)}`,
      open: Number(first.open),
      close: Number(last.close),
      low: Math.min(...lows),
      high: Math.max(...highs),
      volume,
      amount,
    };
  }).filter((row) => [row.open, row.close, row.low, row.high].every(Number.isFinite));
}

function renderStockActions(meta = {}, code = state.selectedStock) {
  const el = $("#stockDetailActions");
  if (!el) return;
  if (!code) {
    el.innerHTML = "";
    return;
  }
  const watched = isCustomWatched(code);
  el.innerHTML = `
    <button class="watch-add ${watched ? "active" : ""}" data-code="${escapeHtml(code)}" type="button">${watched ? "已自选" : "+自选"}</button>
    <button class="ghost-btn" id="openKlineModal" type="button">打开K线</button>
    <button class="ghost-btn" id="openStandaloneStockPage" type="button">个股页</button>
    <span>${escapeHtml(shortConcepts(meta) || meta.security_theme || meta.industry || "")}</span>
  `;
  el.querySelector(".watch-add")?.addEventListener("click", () => toggleCustomWatch(code));
  $("#openKlineModal")?.addEventListener("click", () => openKlineModal(code));
  $("#openStandaloneStockPage")?.addEventListener("click", () => openStockPage(code));
}

async function openKlineModal(code, period = state.modalPeriod || "daily") {
  const clean = String(code || state.selectedStock || "").padStart(6, "0");
  if (!clean || clean === "000000") return;
  state.modalStock = clean;
  state.modalPeriod = period;
  const modal = $("#stockModal");
  modal.hidden = false;
  document.body.classList.add("modal-open");
  const meta = stockByCode(clean);
  $("#modalStockTitle").textContent = `${meta.stock_name || clean} ${clean}`;
  $("#modalStockMeta").textContent = `${shortConcepts(meta) || meta.security_theme || meta.industry || "--"} · ${klinePeriodLabel(period)}`;
  $("#modalAddWatch").textContent = isCustomWatched(clean) ? "已自选" : "+自选";
  $("#modalAddWatch").classList.toggle("active", isCustomWatched(clean));
  $$(".modal-kline-toolbar button[data-kline-period]").forEach((btn) => btn.classList.toggle("active", btn.dataset.klinePeriod === period));
  await renderModalKline(clean, period);
}

function closeKlineModal() {
  $("#stockModal").hidden = true;
  document.body.classList.remove("modal-open");
}

async function renderModalKline(code, period) {
  const loaded = await loadKlinePeriod(code, period);
  const rows = loaded?.items || [];
  const status = $("#modalKlineStatus");
  if (!rows.length) {
    status.textContent = period === "daily"
      ? "暂无日线缓存"
      : (period === "weekly" ? "暂无可聚合的日线缓存" : `暂无${klinePeriodLabel(period)}缓存，全市场分钟线正在后台分批补齐，可稍后刷新`);
    setChart("chartModalKline", { title: { text: status.textContent, left: "center", top: "middle", textStyle: { color: baseTextColor() } } });
    return;
  }
  status.textContent = `${klinePeriodLabel(period)} · ${rows.length} 根 · ${rows.at(-1)?.date || ""}`;
  const periodWindow = { daily: 180, weekly: 160, "60m": 240, "30m": 320, "15m": 420, "5m": 520 };
  const recent = rows.slice(-(periodWindow[period] || 240));
  const closes = recent.map((r) => Number(r.close));
  const ma5Base = movingAvg(closes, 5);
  const ma20Base = movingAvg(closes, 20);
  const ma5 = recent.map((r, i) => r.ma5 ?? ma5Base[i]);
  const ma20 = recent.map((r, i) => r.ma20 ?? ma20Base[i]);
  setChart("chartModalKline", {
    tooltip: { trigger: "axis", axisPointer: { type: "cross" } },
    legend: { top: 0, textStyle: { color: baseTextColor() } },
    dataZoom: [{ type: "inside" }, { type: "slider", height: 22, bottom: 6 }],
    grid: [{ left: 58, right: 24, top: 38, height: "64%" }, { left: 58, right: 24, top: "75%", height: "12%" }],
    xAxis: [
      { type: "category", data: recent.map((r) => r.date), ...axisStyle() },
      { type: "category", gridIndex: 1, data: recent.map((r) => r.date), ...axisStyle() },
    ],
    yAxis: [{ scale: true, ...axisStyle() }, { gridIndex: 1, ...axisStyle() }],
    series: [
      {
        name: "K线",
        type: "candlestick",
        data: recent.map((r) => [r.open, r.close, r.low, r.high]),
        itemStyle: { color: "#ef476f", color0: "#28c76f", borderColor: "#ef476f", borderColor0: "#28c76f" },
      },
      { name: "MA5", type: "line", smooth: true, data: ma5, showSymbol: false, itemStyle: { color: "#8e57ff" } },
      { name: "MA20", type: "line", smooth: true, data: ma20, showSymbol: false, itemStyle: { color: "#1688e8" } },
      { name: "成交量", type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: recent.map((r) => r.volume), itemStyle: { color: "#8da2c7" } },
    ],
  });
}

async function renderQuoteChart() {
  const code = state.selectedStock;
  const loaded = await loadKline(code);
  const rows = loaded?.items || [];
  const meta = loaded?.meta || (SCREENER.items || []).find((r) => r.stock_code === code) || {};
  $("#stockDetailTitle").textContent = meta.stock_name ? `${meta.stock_name} ${code}` : "个股详情";
  $("#stockDetailMeta").textContent = `${shortConcepts(meta) || meta.security_theme || meta.industry || "本地缓存 K 线"} · ${meta.industry || ""}`;
  renderStockSummary(meta);
  renderStockActions(meta, code);
  renderStockSignalStrip(meta);
  if (!rows.length) {
    setChart("chartKline", { title: { text: "暂无 K 线数据", left: "center", top: "middle", textStyle: { color: baseTextColor() } } });
    setChart("chartRelativeStrength", { title: { text: "暂无相对强弱数据", left: "center", top: "middle", textStyle: { color: baseTextColor() } } });
    $("#stockEvidence").innerHTML = "<div class=\"evidence-item\"><strong>数据提示</strong><p>未找到该股票的本地 K 线文件，请重新运行数据构建脚本。</p></div>";
    $("#stockInsightGrid").innerHTML = "";
    $("#stockTimeline").innerHTML = "";
    return;
  }
  const riskPlan = buildStockRiskPlan(rows, meta);
  setChart("chartKline", {
    tooltip: { trigger: "axis" },
    grid: [{ left: 55, right: 20, top: 30, height: 250 }, { left: 55, right: 20, top: 310, height: 80 }],
    xAxis: [
      { type: "category", data: rows.map((r) => r.date), ...axisStyle() },
      { type: "category", gridIndex: 1, data: rows.map((r) => r.date), ...axisStyle() },
    ],
    yAxis: [{ scale: true, ...axisStyle() }, { gridIndex: 1, ...axisStyle() }],
    series: [
      {
        name: "K线",
        type: "candlestick",
        data: rows.map((r) => [r.open, r.close, r.low, r.high]),
        itemStyle: { color: "#ef476f", color0: "#28c76f", borderColor: "#ef476f", borderColor0: "#28c76f" },
        markLine: {
          symbol: "none",
          label: { formatter: "{b}", color: baseTextColor() },
          lineStyle: { type: "dashed" },
          data: [
            { name: `压力 ${fmt(riskPlan.resistance, 2)}`, yAxis: riskPlan.resistance, lineStyle: { color: "#ef476f" } },
            { name: `支撑 ${fmt(riskPlan.support, 2)}`, yAxis: riskPlan.support, lineStyle: { color: "#1688e8" } },
            { name: `风控 ${fmt(riskPlan.stopLoss, 2)}`, yAxis: riskPlan.stopLoss, lineStyle: { color: "#f2a93b" } },
          ],
        },
      },
      { name: "MA5", type: "line", smooth: true, data: rows.map((r) => r.ma5), itemStyle: { color: "#8e57ff" }, showSymbol: false },
      { name: "MA20", type: "line", smooth: true, data: rows.map((r) => r.ma20), itemStyle: { color: "#1688e8" }, showSymbol: false },
      { name: "MA60", type: "line", smooth: true, data: rows.map((r) => r.ma60), itemStyle: { color: "#f2a93b" }, showSymbol: false },
      { name: "成交量", type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: rows.map((r) => r.volume), itemStyle: { color: "#8da2c7" } },
    ],
  });
  $("#chartKline").onclick = () => openKlineModal(code);
  $("#stockEvidence").innerHTML = evidenceForStock(code, meta).map((item) => `
    <div class="evidence-item"><strong>${escapeHtml(item.title)}</strong><p>${escapeHtml(item.text)}</p></div>
  `).join("");
  renderStockInsightGrid(rows, meta, riskPlan);
  renderRelativeStrength(rows, meta);
  renderEvidenceTimeline(code, rows, meta, riskPlan);
}

function buildStockRiskPlan(rows, meta = {}) {
  const recent = rows.slice(-20);
  const latest = rows.at(-1) || {};
  const close = Number(latest.close ?? meta.close ?? 0);
  const support = Math.min(...recent.map((r) => Number(r.low)).filter(Number.isFinite));
  const resistance = Math.max(...recent.map((r) => Number(r.high)).filter(Number.isFinite));
  const volatility = Math.abs(Number(meta.volatility_20d || 0));
  const stopLossPct = Math.min(Math.max(volatility * 0.9 || 8, 5), 15);
  return {
    close,
    support: Number.isFinite(support) ? support : close * 0.94,
    resistance: Number.isFinite(resistance) ? resistance : close * 1.08,
    stopLoss: close * (1 - stopLossPct / 100),
    stopLossPct,
    rewardRisk: close ? ((Number.isFinite(resistance) ? resistance : close * 1.08) - close) / Math.max(close - close * (1 - stopLossPct / 100), 0.01) : 0,
  };
}

function renderStockInsightGrid(rows, meta, riskPlan) {
  const sector = (DATA.sector?.items || []).find((item) => item.industry === meta.security_theme)
    || (DATA.sector?.industry_items || []).find((item) => item.industry === meta.industry)
    || {};
  const latest = rows.at(-1) || {};
  const values = [
    ["主题强度", `${fmt(sector.sector_strength_score, 1)} / 排名 ${sector.rank || meta.sector_rank || "--"}`],
    ["真实概念数", meta.board_count || "--"],
    ["核心概念", shortConcepts(meta) || "--"],
    ["主题20日均涨", pct(sector.avg_pct_20d)],
    ["20日支撑", fmt(riskPlan.support, 2)],
    ["20日压力", fmt(riskPlan.resistance, 2)],
    ["风控线", `${fmt(riskPlan.stopLoss, 2)} (${pct(-riskPlan.stopLossPct)})`],
    ["收益风险比", fmt(riskPlan.rewardRisk, 2)],
    ["MA20", fmt(latest.ma20, 2)],
    ["量比20日", fmt(meta.volume_ratio_20d, 2)],
  ];
  $("#stockInsightGrid").innerHTML = values.map(([label, value]) => `
    <div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>
  `).join("");
}

function renderRelativeStrength(rows, meta) {
  const marketSeries = DATA.market?.series || [];
  const marketByDate = new Map(marketSeries.map((item) => [item.date, item.market_index]));
  const aligned = rows.filter((r) => marketByDate.has(r.date));
  if (aligned.length < 5) {
    setChart("chartRelativeStrength", { title: { text: "暂无相对强弱数据", left: "center", top: "middle", textStyle: { color: baseTextColor() } } });
    return;
  }
  const baseClose = Number(aligned[0].close) || 1;
  const baseMarket = Number(marketByDate.get(aligned[0].date)) || 1;
  const dates = aligned.map((r) => r.date);
  const stockLine = aligned.map((r) => (Number(r.close) / baseClose - 1) * 100);
  const marketLine = aligned.map((r) => (Number(marketByDate.get(r.date)) / baseMarket - 1) * 100);
  const rsLine = stockLine.map((v, i) => v - marketLine[i]);
  setChart("chartRelativeStrength", {
    tooltip: { trigger: "axis" },
    legend: { top: 0, textStyle: { color: baseTextColor() } },
    grid: { left: 52, right: 20, top: 34, bottom: 34 },
    xAxis: { type: "category", data: dates, ...axisStyle() },
    yAxis: { type: "value", axisLabel: { formatter: "{value}%" }, ...axisStyle() },
    series: [
      { name: "个股", type: "line", smooth: true, data: stockLine, showSymbol: false, itemStyle: { color: "#ef476f" } },
      { name: "等权市场", type: "line", smooth: true, data: marketLine, showSymbol: false, itemStyle: { color: "#1688e8" } },
      { name: "相对强弱", type: "line", smooth: true, data: rsLine, showSymbol: false, itemStyle: { color: "#f2a93b" } },
    ],
  });
}

function renderEvidenceTimeline(code, rows, meta, riskPlan) {
  const latest = rows.at(-1) || {};
  const market = DATA.market || {};
  const items = [
    { label: "市场闸门", date: market.latest_trade_date || latest.date, text: `${market.regime || "--"}：${market.reason || "暂无市场解释"}` },
    { label: "价格结构", date: latest.date, text: `收盘 ${fmt(latest.close, 2)}，MA20 ${fmt(latest.ma20, 2)}，距 MA20 ${pct(cleanMetric(meta, "distance_ma20_pct"))}。` },
    { label: "买点/风控", date: latest.date, text: `买点状态 ${meta.buy_point_status || "--"}，20日支撑 ${fmt(riskPlan.support, 2)}，风控线 ${fmt(riskPlan.stopLoss, 2)}。` },
    { label: "因子证据", date: latest.date, text: `Professional ${meta.professional_level || "--"} / ${fmt(meta.professional_score, 1)}，AKQ ${meta.akquant_factor_level || "--"} / ${fmt(meta.akquant_factor_score, 1)}。` },
    meta.repair_status && meta.repair_status !== "clean" && { label: "数据修复审计", date: latest.date, text: `${meta.repair_status}：${meta.repair_actions || "已进入复核队列"}。原始20日动量 ${pct(meta.momentum_20d_raw)}，修复后 ${pct(cleanMetric(meta, "momentum_20d"))}。` },
    meta.next_day_watch_point && { label: "下一观察", date: latest.date, text: meta.next_day_watch_point },
  ].filter(Boolean);
  $("#stockTimeline").innerHTML = `
    <h3>证据链时间轴</h3>
    ${items.map((item) => `
      <div class="timeline-item">
        <span>${escapeHtml(item.date || "--")}</span>
        <strong>${escapeHtml(item.label)}</strong>
        <p>${escapeHtml(item.text)}</p>
      </div>
    `).join("")}
  `;
}

function renderStockSummary(meta) {
  $("#stockDetailSummary").innerHTML = `
    <div><span>最新价</span><strong>${fmt(meta.close, 2)}</strong></div>
    <div><span>1日涨跌</span><strong class="${numClass(meta.pct_1d)}">${pct(meta.pct_1d)}</strong></div>
    <div><span>20日涨跌</span><strong class="${numClass(cleanMetric(meta, "pct_20d"))}">${pct(cleanMetric(meta, "pct_20d"))}</strong></div>
    <div><span>距MA20</span><strong class="${numClass(cleanMetric(meta, "distance_ma20_pct"))}">${pct(cleanMetric(meta, "distance_ma20_pct"))}</strong></div>
    <div><span>Pro</span><strong>${escapeHtml(meta.professional_level || "--")}</strong></div>
    <div><span>AKQ</span><strong>${escapeHtml(meta.akquant_factor_level || "--")}</strong></div>
    <div><span>核心概念</span><strong>${escapeHtml(meta.security_theme || "--")}</strong></div>
    <div><span>RPS60</span><strong>${fmt(meta.rps60, 1)}</strong></div>
    <div><span>风险</span><strong>${escapeHtml(meta.risk_flags || "无")}</strong></div>
  `;
}

function renderStockSignalStrip(meta) {
  const signals = [
    meta.ma_trend_status && `均线：${meta.ma_trend_status}`,
    meta.buy_point_status && `买点：${meta.buy_point_status}`,
    meta.professional_cross_signal && `共振：${meta.professional_cross_signal}`,
    meta.signal_types && `信号：${meta.signal_types}`,
    meta.next_day_watch_point && `观察：${meta.next_day_watch_point}`,
    meta.repair_status === "repaired" && "数据已自动修复待复核",
    meta.repair_status === "unrepaired" && "数据异常阻断",
  ].filter(Boolean);
  $("#stockSignalStrip").innerHTML = signals.length
    ? signals.map((s) => `<span>${escapeHtml(s)}</span>`).join("")
    : "<span>暂无额外信号</span>";
}

function evidenceForStock(code, meta = {}) {
  const watch = (DATA.watchlist || []).find((r) => r.stock_code === code);
  const pro = (DATA.factor?.professional_top || []).find((r) => r.stock_code === code);
  const akq = (DATA.factor?.akq_top || []).find((r) => r.stock_code === code);
  const chan = (DATA.chanlun?.items || []).find((r) => r.stock_code === code);
  return [
    (meta.concept_tags || meta.all_boards) && { title: "真实概念源", text: `a-stock-data / 东财 slist：核心主题 ${meta.security_theme || "--"}；概念 ${shortConcepts(meta) || "--"}；原始归属 ${meta.board_count || "--"} 个板块。` },
    watch && { title: "观察池", text: watch.selection_reason || `${watch.unified_watchlist_score} 分` },
    { title: "Professional", text: `${meta.professional_level || pro?.professional_level || "--"} / ${fmt(meta.professional_score ?? pro?.professional_score, 1)}，${meta.signal_types || pro?.signal_types || "暂无触发信号"}，风险：${meta.risk_flags || pro?.risk_flags || "无"}` },
    { title: "AKQ", text: `${meta.akquant_factor_level || akq?.akquant_factor_level || "--"} / ${fmt(meta.akquant_factor_score ?? akq?.akquant_factor_score, 1)}，${meta.professional_cross_signal || akq?.professional_cross_signal || "暂无共振说明"}` },
    { title: "交易观察", text: `成交额 ${yi(meta.amount)}，MA结构 ${meta.ma_trend_status || "--"}，买点状态 ${meta.buy_point_status || "--"}，下一观察点：${meta.next_day_watch_point || "--"}` },
    meta.repair_status && meta.repair_status !== "clean" && { title: "数据修复", text: `${meta.repair_status}：${meta.repair_actions || "--"}。页面排序与智能体解释优先使用 clean 字段，原始值保留用于复核。` },
    chan && { title: "缠论", text: chan.chan_structure_summary || "已有结构记录" },
  ].filter(Boolean);
}

function renderWatchlist() {
  const systemRows = (DATA.watchlist || []).map((row) => ({ ...row, watch_source: "系统观察池" }));
  const customRows = state.customWatchlist.map((row) => ({ ...stockByCode(row.stock_code), ...row, watch_source: "手动自选" }));
  const rows = [...customRows, ...systemRows.filter((row) => !customRows.some((item) => item.stock_code === row.stock_code))];
  $("#watchCards").innerHTML = rows.map((r) => `
    <article class="watch-card">
      <header>
        <button class="watch-card-main stock-open" data-code="${escapeHtml(r.stock_code)}" type="button">
          <strong>${escapeHtml(r.stock_name)} ${escapeHtml(r.stock_code)}</strong>
          <p>${escapeHtml(r.security_theme || r.industry || "")} · ${escapeHtml(r.watch_source || "")}</p>
        </button>
        <span class="score">${r.unified_watchlist_score !== undefined ? fmt(r.unified_watchlist_score, 1) : "自选"}</span>
      </header>
      <p>${escapeHtml(r.selection_reason || "")}</p>
      <div class="mini-facts">
        <span>${escapeHtml(r.professional_level || "")}</span>
        <span>${escapeHtml(r.akquant_factor_level || "")}</span>
        <span>${escapeHtml(r.paper_status || "")}</span>
        <button class="watch-add ${isCustomWatched(r.stock_code) ? "active" : ""}" data-code="${escapeHtml(r.stock_code)}" type="button">${isCustomWatched(r.stock_code) ? "已自选" : "+自选"}</button>
      </div>
    </article>
  `).join("");
  $("#watchCards").querySelectorAll(".stock-open").forEach((btn) => btn.addEventListener("click", () => openStockPage(btn.dataset.code)));
  $("#watchCards").querySelectorAll(".watch-add").forEach((btn) => btn.addEventListener("click", () => toggleCustomWatch(btn.dataset.code)));
  table("#paperTable", DATA.paper_trading?.records || [], [
    ["日期", (r) => r.signal_date],
    ["代码", (r) => stockLink(r)],
    ["名称", (r) => r.stock_name],
    ["状态", (r) => r.paper_status],
    ["权重", (r) => `${fmt(Number(r.simulated_weight || 0) * 100, 0)}%`],
    ["1日", (r) => colorPct(r.return_1d)],
    ["3日", (r) => colorPct(r.return_3d)],
    ["5日", (r) => colorPct(r.return_5d)],
    ["10日", (r) => colorPct(r.return_10d)],
  ]);
}

function initBacktest() {
  const select = $("#backtestCurveSelect");
  select.innerHTML = (DATA.backtest?.curves || []).map((c, i) => `<option value="${i}">${escapeHtml(c.name)}</option>`).join("");
  select.addEventListener("change", renderBacktest);
}

function renderBacktest() {
  const curves = DATA.backtest?.curves || [];
  const curve = curves[Number($("#backtestCurveSelect").value || 0)];
  const points = curve?.points || [];
  const dates = points.map((p) => p.date);
  const nav = points.map((p) => p.nav);
  const drawdown = nav.map((v, i) => {
    const max = Math.max(...nav.slice(0, i + 1).filter((x) => x !== null));
    return max ? (v / max - 1) * 100 : 0;
  });
  setChart("chartBacktestNav", {
    tooltip: { trigger: "axis" },
    grid: { left: 52, right: 24, top: 34, bottom: 42 },
    xAxis: { type: "category", data: dates, ...axisStyle() },
    yAxis: { type: "value", scale: true, ...axisStyle() },
    series: [{ name: "净值", type: "line", smooth: true, data: nav, itemStyle: { color: "#ef476f" }, areaStyle: { color: "rgba(239,71,111,.12)" } }],
  });
  setChart("chartBacktestDrawdown", {
    tooltip: { trigger: "axis" },
    grid: { left: 52, right: 24, top: 34, bottom: 42 },
    xAxis: { type: "category", data: dates, ...axisStyle() },
    yAxis: { type: "value", ...axisStyle() },
    series: [{ name: "回撤", type: "line", smooth: true, data: drawdown, itemStyle: { color: "#2f6dcc" } }],
  });
  table("#backtestMetrics", DATA.backtest?.metrics || [], [
    ["策略", (r) => r.strategy],
    ["择时", (r) => r.timing_policy],
    ["累计收益", (r) => colorPct(r.cumulative_return)],
    ["最大回撤", (r) => colorPct(r.max_drawdown)],
    ["点数", (r) => r.points],
  ]);
}

function renderLlm() {
  const sectors = DATA.sector?.items || [];
  $("#themeList").innerHTML = sectors.slice(0, 12).map((s, i) => `
    <button class="theme-item ${i === 0 ? "active" : ""}" data-theme="${escapeHtml(s.industry)}" type="button">
      <strong>${escapeHtml(s.industry)}</strong>
      <p>强度 ${fmt(s.sector_strength_score, 1)} · 20日 ${pct(s.avg_pct_20d)}</p>
    </button>
  `).join("");
  $("#themeList").querySelectorAll(".theme-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("#themeList").querySelectorAll(".theme-item").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderLlmDoc(btn.dataset.theme);
    });
  });
  $("#llmTabs").querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("#llmTabs").querySelectorAll("button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.llmTab = btn.dataset.llmTab;
      renderLlmDoc($("#themeList .active")?.dataset.theme || sectors[0]?.industry || "");
    });
  });
  renderLlmDoc(sectors[0]?.industry || "");
}

function renderLlmDoc(theme) {
  const sector = (DATA.sector?.items || []).find((s) => s.industry === theme) || {};
  const stocks = DATA.sector?.sector_stocks?.[theme] || [];
  const news = DATA.news?.items || [];
  const m = DATA.market || {};
  $("#llmContent").innerHTML = `
    <h2>${state.llmTab === "report" ? "产业链研报分析" : "主题研究解释"}</h2>
    <p><strong>市场环境：</strong>${escapeHtml(m.regime || "--")}，${escapeHtml(m.reason || "")}</p>
    <p><strong>${escapeHtml(theme || "主题")}：</strong>行业强度 ${fmt(sector.sector_strength_score, 1)}，20 日均涨 ${pct(sector.avg_pct_20d)}，观察池命中 ${sector.watchlist_count || 0} 只。</p>
    <h3>强势股证据</h3>
    <ul>${stocks.slice(0, 6).map((s) => `<li>${escapeHtml(s.stock_name)}(${escapeHtml(s.stock_code)})：20日 ${pct(s.pct_20d)}，成交额 ${yi(s.amount)}</li>`).join("")}</ul>
    <h3>新闻证据</h3>
    <ul>${news.slice(0, 4).map((n) => `<li>${escapeHtml(n.title)}：${escapeHtml(n.reason || n.summary || "")}</li>`).join("")}</ul>
    <p><strong>风险提醒：</strong>该解释只引用本地行情、因子、观察池和新闻摘要，不构成投资建议；risk_off 时只适合观察和复盘。</p>
  `;
}

function renderChanlun() {
  const summary = DATA.chanlun?.summary || {};
  const source = DATA.chanlun?.items || [];
  $("#chanCount").textContent = `${summary.candidate_count ?? source.length}`;
  $("#chanBuyCount").textContent = `${summary.second_buy_count || 0}/${summary.third_buy_count || 0}`;
  $("#chanStandardCount").textContent = `${summary.standard_count || 0}/${summary.multi_period_ready_count || 0}`;
  $("#chanDivergenceCount").textContent = `${summary.divergence_risk_count || 0}`;

  const query = ($("#chanSearch")?.value || "").trim();
  const filter = $("#chanFilter")?.value || "all";
  const sort = $("#chanSort")?.value || "total_score_100";
  let rows = [...source];
  if (query) {
    rows = rows.filter((r) => [r.stock_code, r.stock_name, r.industry, r.sector, r.strategies].some((v) => String(v || "").includes(query)));
  }
  if (filter === "second") rows = rows.filter((r) => r.approx_second_buy === "是");
  if (filter === "third") rows = rows.filter((r) => r.approx_third_buy === "是");
  if (filter === "breakout") rows = rows.filter((r) => r.breakout_center_upper === "是");
  if (filter === "divergence") rows = rows.filter((r) => r.divergence_risk === "是");
  if (filter === "standard") rows = rows.filter((r) => r.chan_standard_level === "standard");
  rows.sort((a, b) => Number(b[sort] || 0) - Number(a[sort] || 0));
  state.chanRows = rows;
  if (!state.selectedChanCode && rows[0]) state.selectedChanCode = rows[0].stock_code;
  if (!rows.some((r) => r.stock_code === state.selectedChanCode) && rows[0]) state.selectedChanCode = rows[0].stock_code;

  $("#chanCards").innerHTML = rows.length ? rows.map((r) => `
    <button class="chan-card ${r.stock_code === state.selectedChanCode ? "active" : ""}" data-code="${escapeHtml(r.stock_code)}" type="button">
      <header>
        <strong>${escapeHtml(r.stock_name)} ${escapeHtml(r.stock_code)}</strong>
        <span>${fmt(r.total_score_100, 1)}</span>
      </header>
      <p>${escapeHtml(r.industry || "")} · ${escapeHtml(r.chan_standard_level || "--")} · 笔 ${fmt(r.stroke_count, 0)} / 中枢 ${fmt(r.center_count, 0)}</p>
      <div class="chan-tags">
        ${chanTag("二买", r.approx_second_buy)}
        ${chanTag("三买", r.approx_third_buy)}
        ${chanTag("突破", r.breakout_center_upper)}
        ${chanTag("多周期", r.multi_period_ready)}
        ${chanTag("背驰", r.divergence_risk, true)}
      </div>
      <small>${escapeHtml(r.multi_period_alignment || "")} · ${escapeHtml(r.breakout_interpretation || r.chan_structure_summary || "")}</small>
    </button>
  `).join("") : "<p>暂无缠论候选。</p>";
  $("#chanCards").querySelectorAll(".chan-card").forEach((btn) => btn.addEventListener("click", () => {
    state.selectedChanCode = btn.dataset.code;
    renderChanlun();
  }));

  $("#chanTableCount").textContent = `共 ${rows.length} 条 · ${summary.source || ""}`;
  table("#chanTable", rows, [
    ["代码", (r) => stockLink(r)],
    ["名称", (r) => r.stock_name],
    ["日期", (r) => r.data_date],
    ["级别", (r) => r.chan_standard_level],
    ["策略", (r) => r.strategies],
    ["笔/线段/中枢", (r) => `${fmt(r.stroke_count, 0)} / ${fmt(r.segment_count, 0)} / ${fmt(r.center_count, 0)}`],
    ["顶分型", (r) => `${r.recent_top_date || "--"} / ${fmt(r.recent_top_price, 2)}`],
    ["底分型", (r) => `${r.recent_bottom_date || "--"} / ${fmt(r.recent_bottom_price, 2)}`],
    ["最近笔", (r) => r.last_stroke_direction],
    ["20日区间", (r) => pct(r.range_20d_pct)],
    ["中枢", (r) => `${fmt(r.center_lower, 2)} - ${fmt(r.center_upper, 2)}`],
    ["突破", (r) => boolTag(r.breakout_center_upper)],
    ["量能", (r) => boolTag(r.volume_confirmed_breakout)],
    ["回踩", (r) => boolTag(r.pullback_holding)],
    ["二买", (r) => boolTag(r.approx_second_buy)],
    ["三买", (r) => boolTag(r.approx_third_buy)],
    ["背驰", (r) => boolTag(r.divergence_risk, true)],
    ["多周期", (r) => r.multi_period_alignment],
    ["缠论分", (r) => fmt(r.chan_structure_score_20, 1)],
    ["总分", (r) => fmt(r.total_score_100, 1)],
    ["说明", (r) => r.chan_structure_summary],
  ]);
  renderChanlunBacktest();
  renderChanlunDetail(rows.find((r) => r.stock_code === state.selectedChanCode) || rows[0]);
}

function chanTag(label, value, danger = false) {
  const yes = value === "是" || value === true;
  const cls = danger ? (yes ? "bad" : "ok") : (yes ? "ok" : "muted");
  return `<span class="${cls}">${escapeHtml(label)} ${yes ? "是" : "否"}</span>`;
}

function boolTag(value, danger = false) {
  const yes = value === "是" || value === true;
  const cls = danger ? (yes ? "risk-bad" : "risk-ok") : (yes ? "risk-ok" : "risk-warn");
  return `<span class="${cls}">${yes ? "是" : "否"}</span>`;
}

async function renderChanlunDetail(row) {
  if (!row) {
    $("#chanDetailTitle").textContent = "结构详情";
    $("#chanDetailMeta").textContent = "暂无候选";
    $("#chanScoreGrid").innerHTML = "";
    $("#chanLogic").innerHTML = "";
    setChart("chartChanStructure", { title: { text: "暂无缠论结构", left: "center", top: "middle", textStyle: { color: baseTextColor() } } });
    return;
  }
  $("#chanDetailTitle").textContent = `${row.stock_name} ${row.stock_code}`;
  $("#chanDetailMeta").textContent = `${row.pool_level || "--"} · ${row.data_date || "--"}`;
  const scoreItems = [
    ["总分", `${fmt(row.total_score_100, 1)} / 100`],
    ["缠论结构", `${fmt(row.chan_structure_score_20, 1)} / 20`],
    ["算法级别", row.chan_standard_level || "--"],
    ["笔/线段/中枢", `${fmt(row.stroke_count, 0)} / ${fmt(row.segment_count, 0)} / ${fmt(row.center_count, 0)}`],
    ["递归深度", `${fmt(row.center_recursive_depth, 0)}`],
    ["多周期", row.multi_period_ready === "是" ? "已共振" : "待分钟线"],
    ["背驰", row.chan_divergence_type || "--"],
  ];
  $("#chanScoreGrid").innerHTML = scoreItems.map(([label, value]) => `<div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join("");
  $("#chanLogic").innerHTML = `
    <article><strong>分型、笔、线段</strong><p>包含处理后 ${fmt(row.inclusion_bar_count, 0)} 根K线；确认分型 ${fmt(row.fractal_count, 0)} 个；最近顶分型 ${escapeHtml(row.recent_top_date || "--")} / ${fmt(row.recent_top_price, 2)}；最近底分型 ${escapeHtml(row.recent_bottom_date || "--")} / ${fmt(row.recent_bottom_price, 2)}；最近一笔 ${escapeHtml(row.last_stroke_direction || "--")}。</p></article>
    <article><strong>中枢递归</strong><p>${escapeHtml(row.center_source || "--")} ${fmt(row.center_lower, 2)} - ${fmt(row.center_upper, 2)}；中枢数量 ${fmt(row.center_count, 0)}，递归深度 ${fmt(row.center_recursive_depth, 0)}，起止 ${escapeHtml(row.active_center_start || "--")} 至 ${escapeHtml(row.active_center_end || "--")}。</p></article>
    <article><strong>为什么是二买</strong><p>${escapeHtml(row.why_second_buy || "")}</p></article>
    <article><strong>三买判断</strong><p>${escapeHtml(row.why_not_third_buy || "")}</p></article>
    <article><strong>背驰风险</strong><p>${escapeHtml(row.chan_divergence_explanation || "")}</p></article>
    <article><strong>多周期共振</strong><p>${escapeHtml(row.multi_period_summary || "")}</p></article>
    <article><strong>结构摘要</strong><p>${escapeHtml(row.chan_structure_summary || "")}</p><p>${escapeHtml(row.risk_note || "")}</p></article>
  `;
  await renderChanlunChart(row);
}

function renderChanlunBacktest() {
  const summaryRows = DATA.chanlun?.summary?.backtest || [];
  const detailRows = DATA.chanlun?.backtest || [];
  $("#chanBacktestMeta").textContent = `${summaryRows.length || 0} 类信号 · ${DATA.chanlun?.summary?.backtest_source || ""}`;
  $("#chanBacktestCards").innerHTML = summaryRows.length ? summaryRows.map((r) => `
    <article class="chan-backtest-card">
      <span>${escapeHtml(r.signal_type || "--")}</span>
      <strong>${fmt(r.win_rate, 1)}%</strong>
      <p>样本 ${fmt(r.sample_count, 0)} · 10日 ${pct(r.avg_return_10d)} · 回撤 ${pct(r.max_drawdown_20d)}</p>
    </article>
  `).join("") : "<p>暂无回测样本。</p>";
  table("#chanBacktestTable", detailRows, [
    ["代码", (r) => stockLink(r)],
    ["名称", (r) => r.stock_name],
    ["信号", (r) => r.signal_type],
    ["样本", (r) => fmt(r.sample_count, 0)],
    ["胜率", (r) => pct(r.win_rate)],
    ["10日收益", (r) => pct(r.avg_return_10d)],
    ["20日最大回撤", (r) => pct(r.max_drawdown_20d)],
    ["说明", (r) => r.metric_note],
  ]);
}

async function renderChanlunChart(row) {
  const loaded = await loadKline(row.stock_code);
  const rows = loaded?.items || [];
  if (!rows.length) {
    setChart("chartChanStructure", { title: { text: "暂无 K 线缓存", left: "center", top: "middle", textStyle: { color: baseTextColor() } } });
    return;
  }
  const recent = rows.slice(-80);
  const dates = recent.map((item) => item.date);
  const centerUpper = Number(row.center_upper);
  const centerLower = Number(row.center_lower);
  setChart("chartChanStructure", {
    tooltip: { trigger: "axis" },
    legend: { top: 0, textStyle: { color: baseTextColor() } },
    grid: { left: 48, right: 18, top: 34, bottom: 32 },
    xAxis: { type: "category", data: dates, ...axisStyle() },
    yAxis: { type: "value", scale: true, ...axisStyle() },
    series: [
      {
        name: "K线",
        type: "candlestick",
        data: recent.map((item) => [item.open, item.close, item.low, item.high]),
        itemStyle: { color: "#ef476f", color0: "#28c76f", borderColor: "#ef476f", borderColor0: "#28c76f" },
        markLine: {
          symbol: "none",
          label: { color: baseTextColor() },
          data: [
            Number.isFinite(centerUpper) && { name: `中枢上沿 ${fmt(centerUpper, 2)}`, yAxis: centerUpper, lineStyle: { color: "#ef476f", type: "dashed" } },
            Number.isFinite(centerLower) && { name: `中枢下沿 ${fmt(centerLower, 2)}`, yAxis: centerLower, lineStyle: { color: "#1688e8", type: "dashed" } },
          ].filter(Boolean),
        },
        markPoint: {
          symbolSize: 42,
          label: { color: "#fff", formatter: "{b}" },
          data: [
            row.recent_top_date && { name: "顶", coord: [row.recent_top_date, row.recent_top_price], itemStyle: { color: "#f2a93b" } },
            row.recent_bottom_date && { name: "底", coord: [row.recent_bottom_date, row.recent_bottom_price], itemStyle: { color: "#28c76f" } },
          ].filter(Boolean),
        },
      },
      { name: "MA20", type: "line", smooth: true, data: recent.map((item) => item.ma20), showSymbol: false, itemStyle: { color: "#1688e8" } },
    ],
  });
}

function renderQuality() {
  const quality = DATA.data_quality || {};
  const summary = quality.summary || {};
  const checks = quality.checks || [];
  $("#qualityScore").textContent = quality.score !== undefined ? `${fmt(quality.score, 1)}` : "--";
  $("#qualityAbnormal").textContent = `${summary.abnormal_rows || 0} 异常 / ${summary.repaired_rows || 0} 修复`;
  $("#qualityRisk").textContent = `${summary.risk_rows || 0} 行`;
  $("#qualityKline").textContent = `${summary.kline_file_count || DATA.screener_summary?.kline_file_count || 0}`;
  $("#qualityChecks").innerHTML = checks.map((item) => `
    <article class="quality-check ${item.status === "pass" ? "pass" : "warn"}">
      <strong>${escapeHtml(item.name)}</strong>
      <span>${escapeHtml(item.status)}</span>
      <p>${escapeHtml(String(item.value ?? "--"))} · ${escapeHtml(item.detail || "")}</p>
    </article>
  `).join("") || "<p>暂无数据质量检查。</p>";
  table("#qualityTable", quality.issues || [], [
    ["代码", (r) => stockLink(r)],
    ["名称", (r) => r.stock_name],
    ["行业", (r) => r.industry],
    ["收盘", (r) => fmt(r.close, 2)],
    ["1日", (r) => colorPct(r.pct_1d)],
    ["20日", (r) => colorPct(cleanMetric(r, "pct_20d"))],
    ["原始动量", (r) => colorPct(r.momentum_20d_raw ?? r.momentum_20d)],
    ["修复动量", (r) => colorPct(cleanMetric(r, "momentum_20d"))],
    ["距MA20", (r) => colorPct(cleanMetric(r, "distance_ma20_pct"))],
    ["修复状态", (r) => r.repair_status || "--"],
    ["修复动作", (r) => r.repair_actions || "--"],
    ["风险", (r) => riskBadge(r)],
  ]);
}


// ===== New View: 机器人与数据状态 =====
function renderRobot() {
  const r = DATA.robot_status || {};
  const online = r.robot_online;
  $("#robotStatus").innerHTML = `<span class="${online ? "stat-ok" : "stat-bad"}">${online ? "● 在线" : "○ 离线"}</span>`;
  $("#pipelineStatus").textContent = r.pipeline_status === "success" ? "正常运行" : (r.pipeline_status || "--");
  $("#dataFreshStatus").innerHTML = r.data_fresh ? '<span class="stat-ok">✓ 新鲜</span>' : `<span class="stat-warn">✗ 已过 ${r.data_stale_days || 0} 天</span>`;
  $("#coverageStatus").textContent = r.data_coverage_ratio ? `${fmt(r.data_coverage_ratio * 100, 2)}%` : "--";

  // Pipeline detail
  const pipeEl = $("#pipelineDetail");
  pipeEl.innerHTML = [
    ["管线状态", r.pipeline_status || "--"],
    ["生成时间", r.pipeline_generated_at || "--"],
    ["目标日期", r.pipeline_target_date || "--"],
    ["日志文件", r.log_file || "--"],
    r.pipeline_reason ? ["失败原因", r.pipeline_reason] : null,
    ["Telegram 发送", r.telegram_success ? "✓ 成功" : "✗ 失败"],
    ["Telegram 日期", r.telegram_date || "--"],
  ].filter(Boolean).map(([label, value]) => `
    <div class="pipe-row"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>
  `).join("");

  // Baostock detail
  $("#baostockDetail").innerHTML = [
    ["Baostock 状态", r.baostock_available ? "✓ 可用" : "✗ 不可用"],
    ["探测时间", r.baostock_probe_date || "--"],
    r.baostock_error ? ["错误", r.baostock_error] : null,
    ["最新交易日", r.data_latest_trade_date || "--"],
    ["股票覆盖数", `${r.data_stock_count || 0} / ${r.data_max_stock_coverage || 0}`],
    ["中位交易天数", `${r.data_median_trade_days || 0} 天`],
  ].filter(Boolean).map(([label, value]) => `
    <div class="pipe-row"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>
  `).join("");

  // Sync results table
  const sync = r.sync_results || [];
  table("#syncResultsTable", sync, [
    ["报告日期", (r) => r.date || "--"],
    ["目标日期", (r) => r.target_date || "--"],
    ["状态", (r) => r.success ? '<span class="stat-ok">✓</span>' : '<span class="stat-bad">✗</span>'],
    ["消息发送", (r) => r.message_sent ? "✓" : "✗"],
    ["文档发送", (r) => r.document_sent ? "✓" : "✗"],
    ["文档路径", (r) => r.report_docx ? escapeHtml(r.report_docx.split("/").pop()) : "--"],
  ]);

  // Coverage chart
  const cov = r.data_recent_coverage || [];
  setChart("chartCoverage", {
    tooltip: { trigger: "axis" },
    grid: { left: 72, right: 20, top: 24, bottom: 36 },
    xAxis: { type: "category", data: cov.map((d) => d.date), ...axisStyle() },
    yAxis: { type: "value", ...axisStyle() },
    series: [
      { name: "覆盖数", type: "bar", data: cov.map((d) => d.stock_count), itemStyle: { color: "#1688e8", borderRadius: [4, 4, 0, 0] } },
    ],
  });
}

// ===== New View: 大盘走势 =====
function renderIndex() {
  const idx = DATA.index_kline || {};
  const items = idx.items || [];
  const windowSize = Number($("#indexWindow")?.value || 60);
  const recent = items.slice(-windowSize);
  if (!recent.length) {
    $("#indexLatestClose").textContent = "--";
    return;
  }
  const latest = recent.at(-1) || {};
  const closes = recent.map((r) => Number(r.index_close));
  const avgReturn = recent.map((r) => Number(r.avg_return)).filter(Number.isFinite);
  const volatility = avgReturn.length ? Math.sqrt(avgReturn.reduce((sum, v) => sum + v*v, 0) / avgReturn.length) : 0;

  $("#indexLatestClose").textContent = fmt(latest.index_close, 2);
  $("#indexVolatility").textContent = `${fmt(volatility * 1.5, 2)}%`;
  $("#indexUpDown").textContent = `${latest.up_count || 0}/${latest.down_count || 0}`;
  $("#indexStockCount").textContent = `${latest.stock_count || 0} 只`;

  // K-line chart
  const dates = recent.map((r) => r.date);
  const ma5 = recent.map((r) => r.ma5);
  const ma10 = recent.map((r) => r.ma10);
  const ma20 = recent.map((r) => r.ma20);
  setChart("chartIndexKline", {
    tooltip: { trigger: "axis", axisPointer: { type: "cross" } },
    legend: { top: 0, textStyle: { color: baseTextColor() } },
    dataZoom: [{ type: "inside" }, { type: "slider", height: 22, bottom: 6 }],
    grid: [{ left: 58, right: 24, top: 38, height: "64%" }, { left: 58, right: 24, top: "75%", height: "12%" }],
    xAxis: [
      { type: "category", data: dates, ...axisStyle() },
      { type: "category", gridIndex: 1, data: dates, ...axisStyle() },
    ],
    yAxis: [{ scale: true, ...axisStyle() }, { gridIndex: 1, ...axisStyle() }],
    series: [
      {
        name: "指数K线",
        type: "candlestick",
        data: recent.map((r) => [r.index_open, r.index_close, r.index_low, r.index_high]),
        itemStyle: { color: "#ef476f", color0: "#28c76f", borderColor: "#ef476f", borderColor0: "#28c76f" },
      },
      { name: "MA5", type: "line", smooth: true, data: ma5, showSymbol: false, itemStyle: { color: "#8e57ff" } },
      { name: "MA10", type: "line", smooth: true, data: ma10, showSymbol: false, itemStyle: { color: "#f2a93b" } },
      { name: "MA20", type: "line", smooth: true, data: ma20, showSymbol: false, itemStyle: { color: "#1688e8" } },
      { name: "成交量", type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: recent.map((r) => r.volume), itemStyle: { color: "#8da2c7" } },
    ],
  });

  // Volume chart
  setChart("chartIndexVolume", {
    tooltip: { trigger: "axis" },
    grid: { left: 58, right: 24, top: 24, bottom: 34 },
    xAxis: { type: "category", data: dates, ...axisStyle() },
    yAxis: { type: "value", ...axisStyle() },
    series: [
      { name: "成交额(亿)", type: "bar", data: recent.map((r) => fmt(r.amount / 1e8, 2)), itemStyle: { color: "#2f6dcc" } },
    ],
  });

  // Distribution chart
  const dist = DATA.market?.distribution || [];
  setChart("chartIndexDistribution", {
    tooltip: { trigger: "axis" },
    grid: { left: 50, right: 20, top: 30, bottom: 42 },
    xAxis: { type: "category", data: dist.map((d) => d.bucket), ...axisStyle() },
    yAxis: { type: "value", ...axisStyle() },
    series: [{
      type: "bar",
      data: dist.map((d) => d.count),
      itemStyle: { color: (p) => (p.dataIndex < 4 ? "#28c76f" : "#ef476f") },
    }],
  });
}

// ===== New View: 策略合辑 =====
function renderStrategies() {
  const s = DATA.strategies || {};
  const items = s.items || [];
  $("#strategyCount").textContent = s.count || 0;
  $("#strategyExplained").textContent = `${items.length} 个`;
  $("#strategyGrid").innerHTML = items.length ? items.map((strat) => `
    <article class="strategy-card">
      <header>
        <strong>${escapeHtml(strat.chinese_name || strat.strategy_name)}</strong>
        <code>${escapeHtml(strat.key)}</code>
      </header>
      <p class="strategy-meaning">${escapeHtml(strat.meaning)}</p>
      <div class="strategy-detail" hidden>
        <p><strong>信号解释：</strong>${escapeHtml(strat.signal_interpretation)}</p>
        <p><strong>适用环境：</strong>${escapeHtml(strat.suitable_market_environment)}</p>
        <p><strong>误判风险：</strong>${escapeHtml(strat.false_signal_risk)}</p>
        <p><strong>风险提醒：</strong>${escapeHtml(strat.risk_note)}</p>
        ${(strat.measured_indicators || []).length ? `
          <p><strong>监测指标：</strong>
          <ul>${strat.measured_indicators.map((i) => `<li>${escapeHtml(i)}</li>`).join("")}</ul></p>
        ` : ""}
      </div>
      <button class="ghost-btn strategy-toggle" type="button">展开详情</button>
    </article>
  `).join("") : "<p>暂无策略解释。</p>";
  $$(".strategy-toggle").forEach((btn) => btn.addEventListener("click", () => {
    const detail = btn.closest(".strategy-card").querySelector(".strategy-detail");
    detail.hidden = !detail.hidden;
    btn.textContent = detail.hidden ? "展开详情" : "收起详情";
  }));

  // Render portfolio backtest
  const pb = s.portfolio_backtest?.local_portfolio || {};
  const bm = s.backtest_metrics || [];
  const grid = $("#strategyBacktestGrid");
  if (grid) {
    const backtestItems = [
      ["本地组合累计收益", pb.total_return !== undefined ? pct(pb.total_return) : "--"],
      ["本地组合最大回撤", pb.max_drawdown !== undefined ? pct(pb.max_drawdown) : "--"],
      ["日均收益", pb.avg_daily_return !== undefined ? pct(pb.avg_daily_return) : "--"],
      ["回测天数", pb.total_days || "--"],
      ["最新净值", pb.latest_nav !== undefined ? fmt(pb.latest_nav, 4) : "--"],
      ["最新调仓日", pb.latest_date || "--"],
    ].filter(([, v]) => v !== "--");
    grid.innerHTML = backtestItems.map(([label, value]) => `
      <section class="metric-panel"><span>${escapeHtml(label)}</span><strong class="${numClass(parseFloat(value))}">${escapeHtml(value)}</strong></section>
    `).join("");
  }

  // Portfolio backtest metrics table
  table("#strategyBacktestTable", bm, [
    ["策略/择时", (r) => `${escapeHtml(r.strategy)} / ${escapeHtml(r.timing_policy)}`],
    ["累计收益", (r) => colorPct(r.cumulative_return)],
    ["最大回撤", (r) => colorPct(r.max_drawdown)],
    ["回测点数", (r) => r.points || "--"],
  ]);
}

// ===== New View: 预警时间线 =====
function renderAlerts() {
  const a = DATA.alerts || {};
  const items = a.items || [];
  $("#alertTotal").textContent = items.length;
  $("#alertAnomaly").textContent = a.data_anomalies || 0;
  $("#alertRepair").textContent = a.data_repairs || 0;

  const query = ($("#alertSearch")?.value || "").trim().toLowerCase();
  const filter = ($("#alertFilter")?.value || "all");
  let filtered = [...items];
  if (filter !== "all") filtered = filtered.filter((item) => item.type === filter);
  if (query) filtered = filtered.filter((item) =>
    [item.target, item.reason, item.source].some((v) => String(v || "").toLowerCase().includes(query))
  );

  $("#alertTimeline").innerHTML = filtered.length ? filtered.map((item) => `
    <div class="timeline-item ${escapeHtml(item.severity || "info")}">
      <span class="alert-type-badge ${escapeHtml(item.type)}">${escapeHtml(item.type.replace("_", " "))}</span>
      <strong>${escapeHtml(item.target || "")}</strong>
      <p>${escapeHtml(item.reason || "")}</p>
      <small>${escapeHtml(item.source || "")} · ${escapeHtml(item.date || "")}</small>
    </div>
  `).join("") : "<p>暂无预警记录。</p>";
}

// ===== New View: 数据审计 =====
function renderAudit() {
  const a = DATA.audit || {};
  const q = DATA.data_quality || {};
  const issues = a.issues_to_review || [];
  const failed = a.failed_tasks || [];
  const summary = q.summary || {};

  $("#auditQualityScore").textContent = a.data_quality_score !== undefined ? `${fmt(a.data_quality_score, 1)}` : "--";
  $("#auditFailedTasks").textContent = failed.length;
  $("#auditPending").textContent = `${a.unrepaired_rows || 0} 未修复 / ${a.repaired_rows || 0} 已修复`;
  $("#auditKlineCount").textContent = a.kline_file_count || 0;

  // Failed tasks
  $("#auditFailedTaskList").innerHTML = failed.length ? failed.map((task) => `
    <article class="audit-task-card ${task.status === "failed" ? "bad" : ""}">
      <strong>${escapeHtml(task.task)}</strong>
      <span class="${task.status === "failed" ? "stat-bad" : "stat-ok"}">${escapeHtml(task.status)}</span>
      <p>${escapeHtml(task.reason || "")}</p>
      <small>${escapeHtml(task.time || "")} · ${escapeHtml(task.target_date || "")}</small>
    </article>
  `).join("") : "<p>无失败任务。</p>";

  // Audit summary grid
  $("#auditSummaryGrid").innerHTML = [
    ["数据质量分", `${fmt(a.data_quality_score, 1)} / 100`],
    ["异常行数", `${a.abnormal_rows || 0}`],
    ["自动修复", `${a.repaired_rows || 0}`],
    ["未修复阻断", `${a.unrepaired_rows || 0}`],
    ["风险标记", `${a.risk_rows || 0}`],
    ["K线文件", `${a.kline_file_count || 0}`],
  ].map(([label, value]) => `<div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join("");

  // Review table
  table("#auditReviewTable", issues, [
    ["代码", (r) => r.stock_code],
    ["名称", (r) => r.stock_name],
    ["行业", (r) => r.industry],
    ["问题", (r) => r.issue],
    ["风险", (r) => r.risk_flags || "--"],
  ]);
}


function initAgent() {
  $("#agentQuickQuestions").innerHTML = (DATA.agent_context?.quick_questions || []).map((q) => `
    <button type="button" data-question="${escapeHtml(q)}">${escapeHtml(q)}</button>
  `).join("");
  $("#agentQuickQuestions").querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("#agentInput").value = btn.dataset.question;
      answerAgent(btn.dataset.question);
    });
  });
  $("#askAgent").addEventListener("click", () => answerAgent($("#agentInput").value.trim()));
  $("#exportAgentReport").addEventListener("click", exportAgentReport);
  $("#agentMatrix").innerHTML = (DATA.agent_context?.evidence_matrix_dimensions || []).map((d) => {
    const status = matrixStatus(d);
    return `<div class="matrix-row"><span>${escapeHtml(d)}</span><strong class="${status.className}">${status.label}</strong></div>`;
  }).join("");
  answerAgent("今天市场为什么 risk_off？");
}

function matrixStatus(dimension) {
  const m = DATA.market || {};
  if (dimension === "市场环境") return m.regime === "risk_on" ? { label: "绿", className: "matrix-ok" } : { label: "黄", className: "matrix-warn" };
  if (dimension === "风险控制") return m.regime === "risk_off" ? { label: "黄", className: "matrix-warn" } : { label: "绿", className: "matrix-ok" };
  if (dimension === "新闻催化") return (DATA.news?.items || []).length ? { label: "黄", className: "matrix-warn" } : { label: "灰", className: "" };
  if (dimension === "缠论结构") return (DATA.chanlun?.items || []).length ? { label: "黄", className: "matrix-warn" } : { label: "灰", className: "" };
  return { label: "绿", className: "matrix-ok" };
}

async function answerAgent(question) {
  const q = question || "今天市场状态如何？";
  state.agentLastPayload = null;
  $("#exportAgentReport").disabled = true;
  $("#agentAnswer").innerHTML = `
    <p><strong>A股AI智能体</strong> · 正在调用本地证据 API</p>
    <h2>问题：${escapeHtml(q)}</h2>
    <p>正在识别问题意图，并选择市场、行业、个股、质量、新闻工具。</p>
  `;
  try {
    const response = await fetch(`${AGENT_API_BASE}/api/agent?q=${encodeURIComponent(q)}`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    state.agentLastPayload = payload;
    $("#exportAgentReport").disabled = !payload.research_report?.content;
    renderAgentApiAnswer(payload);
    return;
  } catch (error) {
    renderAgentLocalAnswer(q, error);
  }
}

function renderAgentApiAnswer(payload) {
  const stock = payload.stock || {};
  const risk = payload.risk_plan || {};
  const decision = payload.decision || {};
  const evidence = payload.evidence_chain || [];
  const tools = payload.tool_calls || [];
  const intent = payload.intent || {};
  $("#agentAnswer").innerHTML = `
    <p><strong>A股AI智能体</strong> · 后端证据 API 已响应 · ${escapeHtml(DATA.meta?.generated_at || "")}</p>
    <h2>问题：${escapeHtml(payload.question || "")}</h2>
    <div class="agent-workflow">
      <div><span>识别意图</span><strong>${escapeHtml(intent.primary || "--")}</strong><p>${escapeHtml((intent.intents || []).join(" / "))}</p></div>
      <div><span>选择工具</span><strong>${tools.length}</strong><p>${tools.map((item) => escapeHtml(item.tool)).join(" · ")}</p></div>
      <div><span>报告状态</span><strong>${payload.research_report?.content ? "ready" : "pending"}</strong><p>Markdown 证据报告，可本地导出。</p></div>
    </div>
    ${(payload.answer || []).map((line) => `<p>${escapeHtml(line)}</p>`).join("")}
    <section class="agent-decision ${decision.posture === "blocked_review" ? "bad" : decision.posture === "research_watch" ? "good" : "warn"}">
      <span>智能体姿态</span>
      <strong>${escapeHtml(decision.posture || "--")}</strong>
      <p>${escapeHtml(decision.summary || "")}</p>
      <p>黄灯 ${decision.warn_count ?? 0} / 红灯 ${decision.fail_count ?? 0}</p>
    </section>
    <div class="agent-evidence-chain">
      ${evidence.map((item) => `
        <article class="agent-evidence-card ${escapeHtml(item.level || "warn")}">
          <span>${escapeHtml(item.type || "")}</span>
          <strong>${escapeHtml(item.title || "")}</strong>
          <p>${escapeHtml(item.verdict || "")}</p>
          <ul>${(item.facts || []).filter(Boolean).slice(0, 4).map((fact) => `<li>${escapeHtml(fact)}</li>`).join("")}</ul>
          <div>${(item.citations || []).map((citation) => `<em>${escapeHtml(citation)}</em>`).join("")}</div>
        </article>
      `).join("")}
    </div>
    <div class="agent-tool-log">
      <strong>工具调用日志</strong>
      ${tools.map((item) => `
        <div>
          <span>${escapeHtml(item.tool)}</span>
          <code>${escapeHtml(JSON.stringify(item.params || {}))}</code>
          <small>${escapeHtml(toolResultSummary(item))}</small>
        </div>
      `).join("")}
    </div>
    <div class="agent-citations">
      <strong>调用工具</strong>
      ${tools.map((item) => `<span>${escapeHtml(item.tool)}</span>`).join("") || "<span>market</span><span>screener</span><span>stock_profile</span>"}
    </div>
    <div class="agent-citations">
      <strong>引用文件</strong>
      ${(payload.citations || []).map((item) => `<span>${escapeHtml(item)}</span>`).join("")}
    </div>
    <div class="agent-citations">
      <strong>风险参数</strong>
      <span>支撑 ${fmt(risk.support, 2)}</span><span>压力 ${fmt(risk.resistance, 2)}</span><span>风控 ${fmt(risk.stop_loss, 2)}</span><span>${escapeHtml(stock.risk_flags || "无风险标记")}</span>
    </div>
  `;
}

function toolResultSummary(item) {
  const result = item.result || {};
  if (item.tool === "market.snapshot") return `${result.regime || "--"} · 温度 ${result.temperature ?? "--"}`;
  if (item.tool === "screener.lookup") return `${result.found ? "found" : "missing"} · ${result.stock_name || "--"} · ${result.repair_status || "--"}`;
  if (item.tool === "stock.profile") return `支撑 ${fmt(result.risk_plan?.support, 2)} / 压力 ${fmt(result.risk_plan?.resistance, 2)}`;
  if (item.tool === "evidence.stock") return `${result.nodes || 0} nodes · ${result.posture || "--"}`;
  if (item.tool === "sector.rank") return `${Array.isArray(result) ? result.length : 0} sectors`;
  if (item.tool === "news.latest") return `${Array.isArray(result) ? result.length : 0} news`;
  if (item.tool === "quality.summary") return `score ${result.score ?? "--"} · repaired ${result.repaired_rows ?? 0}`;
  if (item.tool === "report.compose") return result.status || "--";
  return JSON.stringify(result).slice(0, 80);
}

function exportAgentReport() {
  const payload = state.agentLastPayload;
  const content = payload?.research_report?.content;
  if (!content) return;
  const stock = payload.stock || {};
  const code = stock.stock_code || "market";
  const date = (DATA.market?.latest_trade_date || "latest").replaceAll("-", "");
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `agent_research_report_${code}_${date}.md`;
  a.click();
  URL.revokeObjectURL(url);
}

function renderAgentLocalAnswer(q, error) {
  const m = DATA.market || {};
  const top = (DATA.watchlist || [])[0] || {};
  const sector = (DATA.sector?.items || [])[0] || {};
  const risks = (DATA.watchlist || []).filter((r) => r.risk_flags && r.risk_flags !== "无").slice(0, 5);
  const news = (DATA.news?.items || []).slice(0, 3);
  $("#agentAnswer").innerHTML = `
    <p><strong>A股AI智能体</strong> · 静态兜底 · API 未连接：${escapeHtml(error?.message || "unknown")}</p>
    <h2>问题：${escapeHtml(q)}</h2>
    <p>当前市场状态是 <strong>${escapeHtml(m.regime || "--")}</strong>。${escapeHtml(m.reason || "")} 上涨家数 ${m.up_count || 0}，下跌家数 ${m.down_count || 0}，MA20 上方比例 ${fmt(m.above_ma20_ratio)}%，近 5 日中位收益 ${pct(m.median_return_5d)}。</p>
    <p>观察池第一名是 <strong>${escapeHtml(top.stock_name || "--")}(${escapeHtml(top.stock_code || "--")})</strong>，统一分 ${fmt(top.unified_watchlist_score, 1)}。证据包括：${escapeHtml(top.selection_reason || "暂无观察池证据")}。</p>
    <p>行业层面，当前强度最高的是 <strong>${escapeHtml(sector.industry || "--")}</strong>，行业强度 ${fmt(sector.sector_strength_score, 1)}，20 日均涨 ${pct(sector.avg_pct_20d)}，观察池命中 ${sector.watchlist_count || 0} 只。</p>
    <p>新闻证据：${news.map((n) => escapeHtml(n.title)).join("；") || "暂无高相关新闻"}。</p>
    <p>风险闸门：${risks.length ? risks.map((r) => `${escapeHtml(r.stock_name)}(${escapeHtml(r.risk_flags)})`).join("；") : "Top 观察池暂无主要风险标记"}。本回答只给研究解释，不输出买入或卖出指令。</p>
  `;
}

function exportCsv(filename, rows) {
  if (!rows?.length) return;
  const cols = Object.keys(rows[0]);
  const csv = [cols.join(","), ...rows.map((r) => cols.map((c) => `"${String(r[c] ?? "").replaceAll('"', '""')}"`).join(","))].join("\n");
  const blob = new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function initExports() {
  $("#exportSectorCsv").addEventListener("click", () => exportCsv("sector_dashboard.csv", DATA.sector?.items || []));
  $("#exportScreenerCsv").addEventListener("click", () => exportCsv("screener_result.csv", state.screenerAllRows || []));
  $("#exportQuoteCsv").addEventListener("click", () => exportCsv("quote_table.csv", state.quoteRows || []));
  $("#exportWatchlistCsv").addEventListener("click", () => exportCsv("unified_watchlist.csv", DATA.watchlist || []));
  $("#exportBacktestCsv").addEventListener("click", () => exportCsv("backtest_metrics.csv", DATA.backtest?.metrics || []));
  $("#exportQualityCsv").addEventListener("click", () => exportCsv("data_quality_issues.csv", DATA.data_quality?.issues || []));
  $("#exportChanCsv").addEventListener("click", () => exportCsv("chanlun_structure.csv", state.chanRows || DATA.chanlun?.items || []));
}

function initEvents() {
  // New view events
  $("#indexWindow")?.addEventListener("change", renderIndex);
  $("#alertSearch")?.addEventListener("input", renderAlerts);
  $("#alertFilter")?.addEventListener("change", renderAlerts);


  $("#renderMarketWindow").addEventListener("click", renderMarket);
  $("#overviewSearch").addEventListener("input", renderOverviewSearch);
  $("#overviewSearchClear").addEventListener("click", () => {
    $("#overviewSearch").value = "";
    renderOverviewSearch();
  });
  $("#sectorMode").addEventListener("change", () => {
    state.selectedSector = "";
    renderSector();
  });
  $("#sectorSort").addEventListener("change", renderSector);
  $("#sectorSearch").addEventListener("input", renderSector);
  $("#quoteSearch").addEventListener("input", () => {
    state.quotePage = 1;
    renderQuote();
  });
  $("#quoteSort").addEventListener("change", () => {
    state.quotePage = 1;
    renderQuote();
  });
  $("#quotePageSize").addEventListener("change", () => {
    state.quotePageSize = Number($("#quotePageSize").value || 100);
    state.quotePage = 1;
    renderQuotePage();
  });
  $("#prevQuotePage").addEventListener("click", () => {
    state.quotePage = Math.max(1, state.quotePage - 1);
    renderQuotePage();
  });
  $("#nextQuotePage").addEventListener("click", () => {
    state.quotePage += 1;
    renderQuotePage();
  });
  $("#chanSearch").addEventListener("input", renderChanlun);
  $("#chanFilter").addEventListener("change", renderChanlun);
  $("#chanSort").addEventListener("change", renderChanlun);
  $("#modalAddWatch").addEventListener("click", () => toggleCustomWatch(state.modalStock));
  $("#modalOpenStockPage").addEventListener("click", () => {
    closeKlineModal();
    openStockPage(state.modalStock);
  });
  $$("[data-close-stock-modal]").forEach((btn) => btn.addEventListener("click", closeKlineModal));
  $$(".modal-kline-toolbar button[data-kline-period]").forEach((btn) => {
    btn.addEventListener("click", () => openKlineModal(state.modalStock, btn.dataset.klinePeriod));
  });
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$("#stockModal").hidden) closeKlineModal();
  });
  window.addEventListener("resize", () => Object.values(echarts.instances || {}).forEach((c) => c.resize?.()));
}

function boot() {
  initShell();
  initNav();
  renderStatus();
  renderOverview();
  initScreener();
  renderScreener();
  renderFactorGuide();
  renderSector();
  renderQuote();
  renderWatchlist();
  initBacktest();
  renderBacktest();
  renderLlm();
  renderChanlun();
  renderQuality();
  renderRobot();
  renderIndex();
  renderStrategies();
  renderAlerts();
  renderAudit();
  initAgent();
  initExports();
  initEvents();
  renderCharts();
}

document.addEventListener("DOMContentLoaded", boot);
