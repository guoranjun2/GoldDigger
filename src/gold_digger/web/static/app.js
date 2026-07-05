const PAGES = {
  "/": {
    path: "/",
    kind: "total",
    title: "总览",
    kicker: "All-platform control room",
    intro: "跨平台虚拟资金、证据和账本状态。",
  },
  "/a-shares": {
    path: "/a-shares",
    kind: "platform",
    platform: "a-shares",
    title: "A股",
    kicker: "Mainland equity desk",
    intro: "只看 A股相关的宏观、指数和本平台账本，避免和其他平台信号混在一起。",
    defaultCategory: "macro/equity",
    defaultMarket: "A股宽基或行业机会",
  },
  "/us-stocks": {
    path: "/us-stocks",
    kind: "platform",
    platform: "us-stocks",
    title: "美股",
    kicker: "US equity desk",
    intro: "聚焦美股交易日历、指数轮动、公司与宏观资料，单独维护美股虚拟账户。",
    defaultCategory: "macro/equity",
    defaultMarket: "美股指数或公司机会",
  },
  "/crypto": {
    path: "/crypto",
    kind: "platform",
    platform: "crypto",
    title: "虚拟货币",
    kicker: "Crypto asset desk",
    intro: "单独维护 BTC、ETH、稳定币、链上主题和宏观流动性相关的虚拟货币模拟账户。",
    defaultCategory: "crypto",
    defaultMarket: "BTC / ETH / crypto market opportunity",
  },
  "/polymarket": {
    path: "/polymarket",
    kind: "platform",
    platform: "polymarket",
    title: "Polymarket",
    kicker: "Prediction market desk",
    intro: "只处理预测市场概率、流动性和结算风险，不和股票仓位判断混用。",
    defaultCategory: "prediction-market",
    defaultMarket: "Polymarket 市场机会",
  },
  "/reports": {
    path: "/reports",
    kind: "reports",
    title: "报告",
    kicker: "Automatic reports",
    intro: "自动生成的日报、周报和月报集中放在这里查看，总览和平台页不再显示重复头部。",
  },
  "/strategy": {
    path: "/strategy",
    kind: "strategy",
    title: "策略",
    kicker: "Current playbook",
    intro: "展示当前 GoldDigger 投资流程、仓位纪律、资料标准、报告标准和自我迭代规则。",
  },
};

const PLATFORM_SYNONYMS = {
  "a-shares": ["a-shares", "a股", "china", "shanghai", "csi"],
  "us-stocks": ["us-stocks", "美股", "us equity", "nasdaq", "s&p"],
  crypto: ["crypto", "虚拟货币", "加密货币", "数字货币", "bitcoin", "btc", "ethereum", "eth"],
  polymarket: ["polymarket", "prediction"],
};

const tradeActions = new Set(["BUY", "MARK", "SELL", "SETTLE"]);

const state = {
  summary: null,
  sources: [],
  ledger: [],
  reports: [],
  strategy: { files: [], sections: [] },
  sourceFilters: {
    query: "",
    category: "",
    dateFrom: "",
    dateTo: "",
    sortKey: "",
    sortDirection: "",
    page: 1,
    pageSize: 10,
  },
  reportFilters: {
    query: "",
    period: "",
    dateFrom: "",
    dateTo: "",
    sortKey: "",
    sortDirection: "",
    page: 1,
    pageSize: 10,
  },
  predictionFilters: {
    query: "",
    category: "",
    status: "all",
    dateFrom: "",
    dateTo: "",
    sortKey: "",
    sortDirection: "",
    page: 1,
    pageSize: 10,
  },
  charts: {},
};

const currentPage = () => {
  const path = normalizePath(window.location.pathname);
  if (path === "/polymarket-predictions") return PAGES["/polymarket"];
  return PAGES[path] || PAGES["/"];
};

const normalizePath = path => {
  if (!path || path === "/") return "/";
  return path.endsWith("/") ? path.slice(0, -1) : path;
};

const money = value => new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
}).format(Number(value || 0));

const percent = value => `${Number(value || 0).toFixed(2)}%`;

const setStatus = (message, kind = "ok") => {
  const el = document.getElementById("statusMessage");
  el.textContent = message;
  el.className = kind;
};

const api = async (path, options = {}) => {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.error || `Request failed: ${response.status}`);
  }
  return payload;
};

const loadData = async () => {
  const [summary, sourcesPayload, ledger, reportsPayload, strategyPayload] = await Promise.all([
    api("/api/summary"),
    api("/api/sources?page_size=200"),
    api("/api/ledger"),
    api("/api/reports?page_size=200"),
    api("/api/strategy"),
  ]);
  state.summary = summary;
  state.sources = sourcesPayload.rows || sourcesPayload;
  state.ledger = ledger;
  state.reports = reportsPayload.rows || reportsPayload;
  state.strategy = strategyPayload;
};

const renderApp = () => {
  disposeCharts();
  const page = currentPage();
  document.title = `GoldDigger | ${page.title}`;
  renderNav(page);
  document.getElementById("pageRoot").innerHTML = pageContent(page);
  bindPageEvents();
  renderSourceList();
  if (page.kind !== "reports") {
    renderCharts(page);
  }
};

const renderNav = page => {
  document.querySelectorAll(".side-link").forEach(link => {
    link.classList.toggle("active", normalizePath(link.getAttribute("data-route")) === page.path);
  });
};

const pageContent = page => {
  if (page.kind === "reports") return reportsPage(page);
  if (page.kind === "strategy") return strategyPage(page);
  if (page.kind === "total") return totalPage();
  return platformPage(page);
};

const totalPage = () => {
  const platforms = state.summary.platforms || [];
  const sources = pageSources(PAGES["/"]);
  return `
    <section class="hero-panel total-hero">
      <div>
        <p class="eyebrow">Evidence first</p>
        <h2>总览</h2>
        <p>${escapeHtml(PAGES["/"].intro)}</p>
      </div>
      <div class="hero-stat-grid">
        <article><span>平台</span><strong>${platforms.length}</strong></article>
        <article><span>资料</span><strong>${sources.length}</strong></article>
        <article><span>账本</span><strong>${state.ledger.length}</strong></article>
      </div>
    </section>

    <section class="section-board">
      <div class="board-head">
        <div>
          <p class="eyebrow">Portfolio state</p>
          <h2>总账户状态</h2>
        </div>
        <span>仅展示虚拟投资结果</span>
      </div>
      ${metricGrid(totalMetrics(state.summary.totals))}
      <div class="platform-grid">
        ${platforms.map(platformCard).join("")}
      </div>
    </section>

    ${chartSection("跨平台图表", "净值、现金暴露和判断质量")}
    ${sourceBoard("跨平台资料库", "所有平台归档资料")}
    ${ledgerSection("最新账本", state.ledger)}
  `;
};

const platformPage = page => {
  const platform = platformMeta(page.platform);
  const rows = pageLedger(page);
  const sources = pageSources(page);
  return `
    <section class="hero-panel platform-hero">
      <div>
        <p class="eyebrow">${escapeHtml(page.kicker)}</p>
        <h2>${escapeHtml(page.title)}工作台</h2>
        <p>${escapeHtml(page.intro)}</p>
      </div>
      <div class="hero-stat-grid">
        <article><span>现金</span><strong>${money(platform.cash_balance_usd)}</strong></article>
        <article><span>暴露</span><strong>${money(platform.exposure_usd)}</strong></article>
        <article><span>资料</span><strong>${sources.length}</strong></article>
      </div>
    </section>

    <section class="section-board">
      <div class="board-head">
        <div>
          <p class="eyebrow">Platform account</p>
          <h2>${escapeHtml(page.title)}账户状态</h2>
        </div>
        <span>${escapeHtml(platform.display_name || page.title)}</span>
      </div>
      ${metricGrid(platformMetrics(platform))}
    </section>

    ${chartSection(`${page.title}图表`, "只过滤当前平台")}
    ${page.platform === "polymarket" ? predictionsPanel() : ""}
    ${sourceBoard(`${page.title}资料库`, "跨平台与外部对标资料")}
    ${ledgerSection(`${page.title}账本`, rows)}
  `;
};

const reportsPage = page => {
  const table = reportTableState(state.reports || []);
  const featured = table.allRows[0] || {};
  return `
    <section class="report-studio">
      <div class="report-film">
        ${(table.allRows || []).slice(0, 8).map(report => `
          <a href="#report-${escapeAttribute(report.id)}">
            <span>${escapeHtml(report.period)}</span>
            <strong>${escapeHtml(report.report_date || "")}</strong>
          </a>
        `).join("")}
      </div>
      <div class="report-lead">
        <p class="eyebrow">${escapeHtml(page.kicker)}</p>
        <h2>${escapeHtml(featured.title || "投资复盘")}</h2>
        <p>${escapeHtml(featured.executive_summary || page.intro)}</p>
        <div class="report-signal-grid">
          ${reportSignal("组合净值", money(featured.metrics?.portfolio_value_usd))}
          ${reportSignal("本期账本", featured.metrics?.ledger_rows ?? 0)}
          ${reportSignal("证据资料", featured.metrics?.source_rows ?? 0)}
          ${reportSignal("预测待验", featured.metrics?.prediction_pending ?? 0)}
        </div>
      </div>
    </section>

    <section class="section-board ledger-board">
      <div class="board-head">
        <div>
          <p class="eyebrow">Report database</p>
          <h2>报告库</h2>
        </div>
        <span>${table.total} rows · page ${table.page} / ${table.totalPages}</span>
      </div>
      ${reportFilters(table)}
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              ${reportHeader("report_date", "日期")}
              ${reportHeader("period", "周期")}
              ${reportHeader("title", "标题")}
              <th>核心复盘</th>
              <th>策略迭代</th>
            </tr>
          </thead>
          <tbody>${reportRows(table.rows)}</tbody>
        </table>
      </div>
      ${reportPagination(table)}
    </section>

    <section class="report-grid">
      ${table.rows.map(reportCard).join("") || `<div class="empty-state">当前筛选条件下没有报告。</div>`}
    </section>
  `;
};

const strategyPage = page => `
  <section class="hero-panel platform-hero">
    <div>
      <p class="eyebrow">${escapeHtml(page.kicker)}</p>
      <h2>${escapeHtml(page.title)}面板</h2>
      <p>${escapeHtml(page.intro)} 策略内容来自当前 skill 和规范文件；Agent 后续调整策略时必须同步更新这些文件。</p>
    </div>
    <div class="hero-stat-grid">
      <article><span>策略文件</span><strong>${(state.strategy.files || []).length}</strong></article>
      <article><span>策略章节</span><strong>${(state.strategy.sections || []).length}</strong></article>
      <article><span>状态</span><strong>只读</strong></article>
    </div>
  </section>

  <section class="strategy-grid">
    ${(state.strategy.sections || []).map(strategyCard).join("") || `<div class="empty-state">当前没有可展示的策略内容。</div>`}
  </section>
`;

const strategyCard = section => `
  <article class="strategy-card">
    <div class="strategy-head">
      <div>
        <p class="eyebrow">${escapeHtml(section.source_file || "")}</p>
        <h3>${escapeHtml(section.title || "")}</h3>
      </div>
      <span>${escapeHtml(shortDate(section.updated_at) || "")}</span>
    </div>
    <pre>${escapeHtml(section.content || "")}</pre>
  </article>
`;

const predictionsPanel = () => {
  const audit = predictionAudit();
  const table = predictionTableState(audit.predictions || []);
  return `
    <section class="section-board">
      <div class="board-head">
        <div>
          <p class="eyebrow">Prediction audit</p>
          <h2>Polymarket 预测追踪</h2>
        </div>
        <span>${audit.pending || 0} pending · ${audit.verified || 0} verified · ${audit.accuracy == null ? "N/A" : percent(audit.accuracy * 100)}</span>
      </div>
      ${metricGrid(predictionMetrics(audit))}
      <div class="chart-grid compact">
        <article class="panel">
          <div class="panel-head"><h3>验证结果</h3><span>数量</span></div>
          <div id="predictionStatusChart" class="chart"></div>
        </article>
        <article class="panel">
          <div class="panel-head"><h3>分类准确率</h3><span>按主题</span></div>
          <div id="predictionCategoryChart" class="chart"></div>
        </article>
      </div>
    </section>

    <section class="section-board ledger-board">
      <div class="board-head">
        <div>
          <p class="eyebrow">Full prediction table</p>
          <h2>预测事项库</h2>
        </div>
        <span>${table.total} rows · page ${table.page} / ${table.totalPages}</span>
      </div>
      ${predictionFilters(table)}
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              ${predictionHeader("date", "日期")}
              ${predictionHeader("category", "类别")}
              ${predictionHeader("market_title", "事项")}
              ${predictionHeader("subjective_probability", "主观/市场概率")}
              ${predictionHeader("due_date", "到期")}
              ${predictionHeader("predicted_outcome", "预测")}
              ${predictionHeader("status", "状态")}
              <th>备注</th>
              <th>链接</th>
            </tr>
          </thead>
          <tbody>${predictionRows(table.rows)}</tbody>
        </table>
      </div>
      ${predictionPagination(table)}
    </section>
  `;
};

const predictionsPage = () => predictionsPanel();

const predictionFilters = table => {
  const filters = state.predictionFilters;
  const categories = ["", ...table.categories];
  return `
    <div class="prediction-toolbar">
      <label>
        <span>搜索</span>
        <input id="predictionSearch" type="search" value="${escapeAttribute(filters.query)}" placeholder="搜索事项、预测、理由、复盘、原链接">
      </label>
      <label>
        <span>类别</span>
        <select id="predictionCategory">
          ${categories.map(category => `<option value="${escapeAttribute(category)}" ${category === filters.category ? "selected" : ""}>${escapeHtml(category || "全部类别")}</option>`).join("")}
        </select>
      </label>
      <div class="prediction-status-filter" aria-label="预测验证状态">
        ${[
          ["all", "所有"],
          ["unverified", "未验证"],
          ["verified", "已验证"],
        ].map(([value, label]) => `
          <button type="button" data-prediction-status="${escapeAttribute(value)}" class="${filters.status === value ? "active" : ""}">${escapeHtml(label)}</button>
        `).join("")}
      </div>
      <label>
        <span>开始日期</span>
        <input id="predictionDateFrom" type="date" value="${escapeAttribute(filters.dateFrom)}">
      </label>
      <label>
        <span>结束日期</span>
        <input id="predictionDateTo" type="date" value="${escapeAttribute(filters.dateTo)}">
      </label>
      <label>
        <span>每页</span>
        <select id="predictionPageSize">
          ${[10, 20, 50].map(size => `<option value="${size}" ${size === filters.pageSize ? "selected" : ""}>${size}</option>`).join("")}
        </select>
      </label>
      ${resetButton("predictionReset")}
    </div>
  `;
};

const predictionHeader = (key, label) => {
  const filters = state.predictionFilters;
  const active = filters.sortKey === key;
  const marker = active ? (filters.sortDirection === "asc" ? "↑" : "↓") : "↕";
  return `<th><button class="table-sort" type="button" data-sort-key="${escapeAttribute(key)}">${escapeHtml(label)} <span>${marker}</span></button></th>`;
};

const predictionAudit = () => state.summary.polymarket_predictions || {
  total: 0,
  pending: 0,
  success: 0,
  failed: 0,
  void: 0,
  verified: 0,
  accuracy: null,
  by_category: [],
  pending_items: [],
  predictions: [],
  recent_checks: [],
};

const predictionMetrics = audit => [
  ["全部预测", audit.total || 0],
  ["待验证", audit.pending || 0],
  ["成功", audit.success || 0],
  ["失败", audit.failed || 0],
  ["作废", audit.void || 0],
  ["准确率", audit.accuracy == null ? "N/A" : percent(audit.accuracy * 100)],
];

const predictionCard = prediction => `
  <article class="prediction-card">
    <div class="prediction-head">
      <div>
        <p class="eyebrow">${escapeHtml(prediction.category || "other")} · #${escapeHtml(prediction.id)}</p>
        <h3>${escapeHtml(prediction.market_title)}</h3>
      </div>
      <span class="status-pill ${escapeAttribute(prediction.status)}">${escapeHtml(prediction.status)}</span>
    </div>
    <dl class="prediction-facts">
      <div><dt>预测</dt><dd>${escapeHtml(predictionStatement(prediction))}</dd></div>
      <div><dt>方向</dt><dd>${escapeHtml(prediction.side || "")}</dd></div>
      <div><dt>市场概率</dt><dd>${probabilityLabel(prediction.market_probability)}</dd></div>
      <div><dt>主观概率</dt><dd>${probabilityLabel(prediction.subjective_probability)}</dd></div>
      <div><dt>置信度</dt><dd>${probabilityLabel(prediction.confidence)}</dd></div>
      <div><dt>到期</dt><dd>${escapeHtml(prediction.due_date || "未设定")}</dd></div>
    </dl>
    <p>${escapeHtml(prediction.prediction_reason || "")}</p>
    ${prediction.market_url ? `<a class="source-link" href="${escapeAttribute(prediction.market_url)}" target="_blank" rel="noopener noreferrer">打开原市场</a>` : ""}
  </article>
`;

const predictionRows = predictions => {
  if (!predictions.length) {
    return `<tr><td colspan="9" class="empty-cell">当前筛选条件下没有预测事项。</td></tr>`;
  }
  return predictions.map(prediction => `
    <tr>
      <td>${escapeHtml(prediction.date || "")}</td>
      <td>${escapeHtml(prediction.category || "")}</td>
      <td>${escapeHtml(prediction.market_title || "")}</td>
      <td>${probabilityLabel(prediction.subjective_probability)} / ${probabilityLabel(prediction.market_probability)}</td>
      <td>${escapeHtml(prediction.due_date || "")}</td>
      <td>${predictionTruthPill(prediction)}</td>
      <td><span class="status-pill ${escapeAttribute(prediction.status)}">${escapeHtml(prediction.status || "")}</span></td>
      <td>${escapeHtml(predictionReviewText(prediction))}</td>
      <td>${prediction.market_url ? `<a href="${escapeAttribute(prediction.market_url)}" target="_blank" rel="noopener noreferrer">原链接</a>` : ""}</td>
    </tr>
  `).join("");
};

const predictionTruthPill = prediction => {
  const value = predictionTruthPrefix(prediction);
  return `<span class="status-pill truth-${escapeAttribute(value.toLowerCase())}">${escapeHtml(value)}</span>`;
};

const predictionTableState = predictions => {
  const filters = state.predictionFilters;
  const categories = [...new Set(predictions.map(item => item.category || "other"))].sort((a, b) => a.localeCompare(b));
  const query = filters.query.trim().toLowerCase();
  let rows = predictions.filter(prediction => {
    if (filters.status === "unverified" && prediction.status !== "pending") return false;
    if (filters.status === "verified" && prediction.status === "pending") return false;
    if (filters.category && prediction.category !== filters.category) return false;
    if (filters.dateFrom && String(prediction.date || "") < filters.dateFrom) return false;
    if (filters.dateTo && String(prediction.date || "") > filters.dateTo) return false;
    if (!query) return true;
    return [
      prediction.date,
      prediction.category,
      prediction.market_title,
      prediction.market_url,
      prediction.side,
      prediction.predicted_outcome,
      prediction.prediction_reason,
      prediction.resolution_criteria,
      prediction.status,
      prediction.verification_result,
      prediction.verification_notes,
      prediction.success_takeaway,
      prediction.failure_review,
      prediction.source_files,
    ].join(" ").toLowerCase().includes(query);
  });
  rows = sortPredictions(rows);
  const total = rows.length;
  const pageSize = filters.pageSize;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const page = Math.min(Math.max(1, filters.page), totalPages);
  if (page !== filters.page) {
    state.predictionFilters.page = page;
  }
  const start = (page - 1) * pageSize;
  return {
    rows: rows.slice(start, start + pageSize),
    total,
    page,
    pageSize,
    totalPages,
    categories,
  };
};

const sortPredictions = predictions => {
  const { sortKey, sortDirection } = state.predictionFilters;
  if (!sortKey || !sortDirection) return predictions;
  const multiplier = sortDirection === "asc" ? 1 : -1;
  return predictions.slice().sort((a, b) => {
    const left = predictionSortValue(a, sortKey);
    const right = predictionSortValue(b, sortKey);
    if (left < right) return -1 * multiplier;
    if (left > right) return 1 * multiplier;
    return Number(b.id || 0) - Number(a.id || 0);
  });
};

const predictionSortValue = (prediction, key) => {
  if (["market_probability", "subjective_probability", "confidence", "id"].includes(key)) {
    return Number(prediction[key] ?? -1);
  }
  return String(prediction[key] || "").toLowerCase();
};

const predictionPagination = table => `
  <div class="pagination-bar">
    <button id="predictionPrev" type="button" ${table.page <= 1 ? "disabled" : ""}>上一页</button>
    <span>${table.page} / ${table.totalPages}</span>
    <button id="predictionNext" type="button" ${table.page >= table.totalPages ? "disabled" : ""}>下一页</button>
  </div>
`;

const predictionReviewText = prediction => {
  if (prediction.status === "success") {
    return compactText("成功复盘", noteText(prediction.success_takeaway), noteText(prediction.verification_result), noteText(prediction.verification_notes));
  }
  if (prediction.status === "failed") {
    return compactText("失败复盘", noteText(prediction.failure_review), noteText(prediction.verification_result), noteText(prediction.verification_notes));
  }
  if (prediction.status === "void") {
    return compactText("作废备注", noteText(prediction.verification_notes), noteText(prediction.verification_result));
  }
  const latestCheck = prediction.latest_check || {};
  const latestReview = compactText(
    latestCheck.check_date ? `最近追踪 ${latestCheck.check_date}` : "最近追踪",
    noteText(latestCheck.verification_result),
    noteText(latestCheck.verification_notes),
  );
  if (latestReview) return latestReview;
  return compactText("分析依据", noteText(prediction.prediction_reason), noteText(prediction.resolution_criteria), prediction.confidence ? `置信度 ${probabilityLabel(prediction.confidence)}` : "");
};

const predictionStatement = prediction => `${predictionTruthPrefix(prediction)}: ${stripTruthPrefixes(prediction.predicted_outcome || "")}`;

const predictionTruthPrefix = prediction => {
  const side = String(prediction.side || "").trim().toUpperCase();
  const outcome = String(prediction.predicted_outcome || "").trim().toLowerCase();
  if (side === "YES" || outcome.startsWith("yes") || outcome.startsWith("true")) return "True";
  if (side === "NO" || outcome.startsWith("no") || outcome.startsWith("false")) return "False";
  return "True";
};

const stripTruthPrefixes = value => String(value || "").replace(/^(\s*(True|False)\s*:\s*)+/i, "").trim();

const noteText = value => stripTruthPrefixes(value);

const compactText = (label, ...parts) => {
  const text = parts.filter(Boolean).join(" ");
  return text ? `${label}: ${text}` : "";
};

const probabilityLabel = value => value === null || value === undefined || value === "" ? "N/A" : `${(Number(value) * 100).toFixed(1)}%`;

const resetButton = id => `
  <button id="${escapeAttribute(id)}" class="icon-button reset-filter" type="button" aria-label="清除筛选" title="清除筛选">
    <svg aria-hidden="true" viewBox="0 0 24 24">
      <path d="M3 12a9 9 0 1 0 3-6.7"></path>
      <path d="M3 3v6h6"></path>
    </svg>
  </button>
`;

const reportSignal = (label, value) => `
  <article>
    <span>${escapeHtml(label)}</span>
    <strong>${escapeHtml(String(value ?? "N/A"))}</strong>
  </article>
`;

const reportFilters = table => {
  const filters = state.reportFilters;
  return `
    <div class="prediction-toolbar">
      <label>
        <span>搜索</span>
        <input id="reportSearch" type="search" value="${escapeAttribute(filters.query)}" placeholder="搜索复盘、经验、策略、标题">
      </label>
      <label>
        <span>周期</span>
        <select id="reportPeriod">
          ${["", "daily", "weekly", "monthly"].map(period => `<option value="${escapeAttribute(period)}" ${period === filters.period ? "selected" : ""}>${escapeHtml(period || "全部周期")}</option>`).join("")}
        </select>
      </label>
      <label>
        <span>开始日期</span>
        <input id="reportDateFrom" type="date" value="${escapeAttribute(filters.dateFrom)}">
      </label>
      <label>
        <span>结束日期</span>
        <input id="reportDateTo" type="date" value="${escapeAttribute(filters.dateTo)}">
      </label>
      <label>
        <span>每页</span>
        <select id="reportPageSize">
          ${[10, 20, 50].map(size => `<option value="${size}" ${size === filters.pageSize ? "selected" : ""}>${size}</option>`).join("")}
        </select>
      </label>
      ${resetButton("reportReset")}
    </div>
  `;
};

const reportHeader = (key, label) => tableHeader("report", key, label, state.reportFilters);

const reportRows = reports => {
  if (!reports.length) return `<tr><td colspan="5" class="empty-cell">当前筛选条件下没有报告。</td></tr>`;
  return reports.map(report => `
    <tr>
      <td>${escapeHtml(report.report_date || "")}</td>
      <td>${escapeHtml(report.period || "")}</td>
      <td>${escapeHtml(report.title || "")}</td>
      <td>${escapeHtml(report.executive_summary || "")}</td>
      <td>${escapeHtml(report.skill_updates || report.strategy_review || "")}</td>
    </tr>
  `).join("");
};

const reportTableState = reports => {
  const filters = state.reportFilters;
  const query = filters.query.trim().toLowerCase();
  let rows = reports.filter(report => {
    if (filters.period && report.period !== filters.period) return false;
    if (filters.dateFrom && String(report.report_date || "") < filters.dateFrom) return false;
    if (filters.dateTo && String(report.report_date || "") > filters.dateTo) return false;
    if (!query) return true;
    return [
      report.period,
      report.report_date,
      report.title,
      report.executive_summary,
      report.account_review,
      report.activity_review,
      report.pnl_review,
      report.strategy_review,
      report.lessons,
      report.next_actions,
      report.skill_updates,
    ].join(" ").toLowerCase().includes(query);
  });
  rows = sortRows(rows, filters, reportSortValue);
  return paginateRows(rows, filters);
};

const reportSortValue = (report, key) => String(report[key] || "").toLowerCase();

const reportPagination = table => tablePagination("report", table);

const reportCard = report => {
  return `
    <article class="report-card report-review-card" id="report-${escapeAttribute(report.id || "")}">
      <div class="report-card-head">
        <div>
          <p class="eyebrow">${escapeHtml(report.period || "")} · ${escapeHtml(report.report_date || "")}</p>
          <h3>${escapeHtml(report.title || "")}</h3>
        </div>
        <span>SQLite</span>
      </div>
      <div class="report-review-grid">
        ${reportBlock("结论", report.executive_summary)}
        ${reportBlock("账户", report.account_review)}
        ${reportBlock("活动", report.activity_review)}
        ${reportBlock("收益", report.pnl_review)}
        ${reportBlock("策略", report.strategy_review)}
        ${reportBlock("经验", report.lessons)}
        ${reportBlock("明日动作", report.next_actions)}
        ${reportBlock("自我迭代", report.skill_updates)}
      </div>
    </article>
  `;
};

const reportBlock = (title, content) => `
  <section>
    <h4>${escapeHtml(title)}</h4>
    <p>${escapeHtml(content || "暂无记录。")}</p>
  </section>
`;

const sourceFilters = table => {
  const filters = state.sourceFilters;
  const categories = ["", ...table.categories];
  return `
    <div class="prediction-toolbar">
      <label>
        <span>搜索</span>
        <input id="sourceSearch" type="search" value="${escapeAttribute(filters.query)}" placeholder="搜索标题、发布方、关键事实、路径">
      </label>
      <label>
        <span>类别</span>
        <select id="sourceCategory">
          ${categories.map(category => `<option value="${escapeAttribute(category)}" ${category === filters.category ? "selected" : ""}>${escapeHtml(category || "全部类别")}</option>`).join("")}
        </select>
      </label>
      <label>
        <span>开始日期</span>
        <input id="sourceDateFrom" type="date" value="${escapeAttribute(filters.dateFrom)}">
      </label>
      <label>
        <span>结束日期</span>
        <input id="sourceDateTo" type="date" value="${escapeAttribute(filters.dateTo)}">
      </label>
      <label>
        <span>每页</span>
        <select id="sourcePageSize">
          ${[10, 20, 50].map(size => `<option value="${size}" ${size === filters.pageSize ? "selected" : ""}>${size}</option>`).join("")}
        </select>
      </label>
      ${resetButton("sourceReset")}
    </div>
  `;
};

const sourceHeader = (key, label) => tableHeader("source", key, label, state.sourceFilters);

const sourceRows = sources => {
  if (!sources.length) return `<tr><td colspan="6" class="empty-cell">当前筛选条件下没有资料。</td></tr>`;
  return sources.map(source => `
    <tr>
      <td>${escapeHtml(source.published_day || source.date || "")}</td>
      <td>${escapeHtml(source.category || "")}</td>
      <td><strong>${escapeHtml(source.title || source.name || "")}</strong><br><code class="source-path">${escapeHtml(source.path || "")}</code></td>
      <td>${escapeHtml(source.publisher || "")}</td>
      <td>${escapeHtml(sourceSummary(source))}</td>
      <td>${source.url ? `<a href="${escapeAttribute(source.url)}" target="_blank" rel="noopener noreferrer">原文</a>` : ""}</td>
    </tr>
  `).join("");
};

const sourceTableState = sources => {
  const filters = state.sourceFilters;
  const categories = [...new Set(sources.map(source => source.category || "other"))].sort((a, b) => a.localeCompare(b));
  const query = filters.query.trim().toLowerCase();
  let rows = sources.filter(source => {
    if (filters.category && source.category !== filters.category) return false;
    const sourceDate = source.published_day || source.date || "";
    if (filters.dateFrom && sourceDate < filters.dateFrom) return false;
    if (filters.dateTo && sourceDate > filters.dateTo) return false;
    return sourceMatchesQuery(source, query);
  });
  rows = sortRows(rows, filters, sourceSortValue);
  return { ...paginateRows(rows, filters), categories };
};

const sourceSortValue = (source, key) => String(source[key] || "").toLowerCase();

const sourcePagination = table => tablePagination("source", table);

const tableHeader = (scope, key, label, filters) => {
  const active = filters.sortKey === key;
  const marker = active ? (filters.sortDirection === "asc" ? "↑" : "↓") : "↕";
  return `<th><button class="table-sort" type="button" data-table-scope="${escapeAttribute(scope)}" data-sort-key="${escapeAttribute(key)}">${escapeHtml(label)} <span>${marker}</span></button></th>`;
};

const sortRows = (rows, filters, valueFor) => {
  if (!filters.sortKey || !filters.sortDirection) return rows;
  const multiplier = filters.sortDirection === "asc" ? 1 : -1;
  return rows.slice().sort((a, b) => {
    const left = valueFor(a, filters.sortKey);
    const right = valueFor(b, filters.sortKey);
    if (left < right) return -1 * multiplier;
    if (left > right) return 1 * multiplier;
    return Number(b.id || 0) - Number(a.id || 0);
  });
};

const paginateRows = (rows, filters) => {
  const total = rows.length;
  const pageSize = filters.pageSize;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const page = Math.min(Math.max(1, filters.page), totalPages);
  filters.page = page;
  const start = (page - 1) * pageSize;
  return {
    rows: rows.slice(start, start + pageSize),
    allRows: rows,
    total,
    page,
    pageSize,
    totalPages,
  };
};

const tablePagination = (scope, table) => `
  <div class="pagination-bar">
    <button data-page-action="prev" data-table-scope="${escapeAttribute(scope)}" type="button" ${table.page <= 1 ? "disabled" : ""}>上一页</button>
    <span>${table.page} / ${table.totalPages}</span>
    <button data-page-action="next" data-table-scope="${escapeAttribute(scope)}" type="button" ${table.page >= table.totalPages ? "disabled" : ""}>下一页</button>
  </div>
`;

const platformCard = platform => {
  const page = Object.values(PAGES).find(item => item.platform === platform.platform);
  const sources = page ? pageSources(page).length : 0;
  return `
    <a class="platform-card" href="${escapeAttribute(page?.path || "/")}">
      <span>${escapeHtml(platform.display_name || platform.platform)}</span>
      <strong>${money(platform.portfolio_value_usd)}</strong>
      <small>${escapeHtml(String(platform.rows || 0))} 条账本 · ${escapeHtml(String(sources))} 条资料 · 暴露 ${money(platform.exposure_usd)}</small>
    </a>
  `;
};

const totalMetrics = totals => [
  ["组合净值", money(totals.portfolio_value_usd)],
  ["可用现金", money(totals.cash_balance_usd)],
  ["总本金", money(totals.bankroll_usd)],
  ["收益率", percent(totals.return_pct)],
  ["已实现", money(totals.realized_pnl_usd)],
  ["未实现", money(totals.unrealized_pnl_usd)],
];

const platformMetrics = platform => [
  ["平台净值", money(platform.portfolio_value_usd)],
  ["可用现金", money(platform.cash_balance_usd)],
  ["平台本金", money(platform.bankroll_usd)],
  ["收益率", percent(platform.return_pct)],
  ["当前暴露", money(platform.exposure_usd)],
  ["账本记录", platform.rows || 0],
];

const metricGrid = metrics => `
  <div class="metric-grid">
    ${metrics.map(([label, value]) => `
      <article class="metric-card">
        <span>${escapeHtml(label)}</span>
        <strong>${escapeHtml(String(value))}</strong>
      </article>
    `).join("")}
  </div>
`;

const chartSection = (title, subtitle) => `
  <section class="section-board">
    <div class="board-head">
      <div>
        <p class="eyebrow">Charts</p>
        <h2>${escapeHtml(title)}</h2>
      </div>
      <span>${escapeHtml(subtitle)}</span>
    </div>
    <div class="chart-grid">
      <article class="panel wide">
        <div class="panel-head">
          <h3>组合净值</h3>
          <span>USD</span>
        </div>
        <div id="portfolioChart" class="chart"></div>
      </article>
      <article class="panel">
        <div class="panel-head">
          <h3>现金与暴露</h3>
          <span>按当前页面</span>
        </div>
        <div id="allocationChart" class="chart"></div>
      </article>
      <article class="panel">
        <div class="panel-head">
          <h3>Edge / Confidence</h3>
          <span>判断质量</span>
        </div>
        <div id="edgeChart" class="chart"></div>
      </article>
    </div>
  </section>
`;

const sourceBoard = (title, subtitle) => `
  <section class="source-board table-source-board">
    <div class="source-stream">
      <div class="stream-head">
        <div>
          <p class="eyebrow">Research sources</p>
          <h2>${escapeHtml(title)}</h2>
          <span id="sourceCount">${escapeHtml(subtitle)}</span>
        </div>
      </div>
      <div id="sourceList"></div>
    </div>
  </section>
`;

const ledgerSection = (title, rows) => `
  <section class="section-board ledger-board">
    <div class="board-head">
      <div>
        <p class="eyebrow">Append-only ledger</p>
        <h2>${escapeHtml(title)}</h2>
      </div>
      <span>${escapeHtml(String(rows.length))} rows</span>
    </div>
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>日期</th>
            <th>平台</th>
            <th>动作</th>
            <th>机会</th>
            <th>金额</th>
            <th>现金</th>
            <th>判断</th>
          </tr>
        </thead>
        <tbody>${ledgerRows(rows)}</tbody>
      </table>
    </div>
  </section>
`;

const ledgerRows = rows => {
  if (!rows.length) {
    return `<tr><td colspan="7" class="empty-cell">当前页面还没有账本记录。</td></tr>`;
  }
  return rows.slice().reverse().map(row => `
    <tr>
      <td>${escapeHtml(row.date || "")}</td>
      <td>${escapeHtml(platformLabel(row.platform))}</td>
      <td>${escapeHtml(row.action || "")}</td>
      <td>${escapeHtml(row.market_title || "")}</td>
      <td>${money(row.notional_usd)}</td>
      <td>${money(row.cash_balance_usd)}</td>
      <td>${escapeHtml(row.thesis || "")}</td>
    </tr>
  `).join("");
};

const renderSourceList = () => {
  const count = document.getElementById("sourceCount");
  const list = document.getElementById("sourceList");
  if (!count || !list) return;
  const page = currentPage();
  const sources = pageSources(page);
  const table = sourceTableState(sources);
  count.textContent = `${table.total} / ${sources.length} sources`;
  list.innerHTML = `
    ${sourceFilters(table)}
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            ${sourceHeader("date", "日期")}
            ${sourceHeader("category", "类别")}
            ${sourceHeader("title", "资料")}
            ${sourceHeader("publisher", "发布方")}
            <th>关键事实</th>
            <th>原文</th>
          </tr>
        </thead>
        <tbody>${sourceRows(table.rows)}</tbody>
      </table>
    </div>
    ${sourcePagination(table)}
  `;
};

const sourceMatchesQuery = (source, query) => {
  if (!query) return true;
  const haystack = [
    source.title,
    source.publisher,
    source.platform,
    source.category,
    source.path,
    source.html_content,
    ...(source.key_facts || []),
    source.relevance,
  ].join(" ").toLowerCase();
  return haystack.includes(query);
};

const sourceItem = source => `
  <article class="source-item">
    <div class="source-time">${escapeHtml(sourceTime(source))}</div>
    <div class="source-card">
      <div class="source-card-main">
        <div class="source-topline">
          <span>${escapeHtml(source.publisher || "未记录发布方")}</span>
          <code class="source-path">${escapeHtml(source.path)}</code>
        </div>
        <div class="source-title-row">
          <h3>${escapeHtml(source.title || source.name)}</h3>
          ${source.url ? `<a href="${escapeAttribute(source.url)}" target="_blank" rel="noopener noreferrer">原文 ↗</a>` : ""}
        </div>
        <p>${escapeHtml(sourceSummary(source))}</p>
        <div class="source-tags">
          <span>${escapeHtml(source.platform || "未分类平台")}</span>
          <span>${escapeHtml(source.category || "未分类")}</span>
          <span>${escapeHtml(sourceDateLabel(source))}</span>
        </div>
      </div>
      <p class="source-reason">推荐理由：${escapeHtml(source.relevance || "这条资料已归档，可作为后续判断的证据。")}</p>
    </div>
  </article>
`;

const sourceSummary = source => (source.key_facts || []).slice(0, 2).join(" ") || source.excerpt || "没有可展示的摘要。";

const pageSources = page => {
  if (page.kind === "total") return state.sources;
  if (page.kind === "platform") return state.sources;
  return [];
};

const pageLedger = page => {
  if (page.kind === "total") return state.ledger;
  if (page.kind !== "platform") return [];
  return state.ledger.filter(row => row.platform === page.platform);
};

const sourceMatchesPlatform = (source, platform) => {
  const text = [source.platform, source.category, source.path, source.title].join(" ").toLowerCase();
  return (PLATFORM_SYNONYMS[platform] || [platform]).some(token => text.includes(token.toLowerCase()));
};

const platformMeta = platform => {
  const row = (state.summary.platforms || []).find(item => item.platform === platform);
  return row || {
    platform,
    display_name: platformLabel(platform),
    bankroll_usd: 0,
    cash_balance_usd: 0,
    portfolio_value_usd: 0,
    return_pct: 0,
    exposure_usd: 0,
    rows: 0,
  };
};

const platformLabel = platform => ({
  "a-shares": "A股",
  "us-stocks": "美股",
  crypto: "虚拟货币",
  polymarket: "Polymarket",
}[platform] || platform || "");

const chart = id => {
  if (!window.echarts) return null;
  const element = document.getElementById(id);
  if (!element) return null;
  if (!state.charts[id]) {
    state.charts[id] = echarts.init(element, null, { renderer: "canvas" });
  }
  return state.charts[id];
};

const disposeCharts = () => {
  Object.values(state.charts).forEach(instance => instance.dispose());
  state.charts = {};
};

const renderCharts = page => {
  if (!window.echarts) {
    setStatus("ECharts CDN 未加载，表格数据仍可用。", "error");
    return;
  }
  if (page.kind === "strategy") return;
  renderPortfolioChart(page);
  renderAllocationChart(page);
  renderEdgeChart(page);
  if (page.platform === "polymarket") {
    renderPredictionCharts();
  }
};

const renderPredictionCharts = () => {
  const audit = predictionAudit();
  const statusChart = chart("predictionStatusChart");
  if (statusChart) {
    statusChart.setOption({
      color: ["#66d7b3", "#16a7c8", "#b65353", "#8293a8"],
      tooltip: {},
      xAxis: { type: "category", data: ["pending", "success", "failed", "void"] },
      yAxis: { type: "value" },
      series: [{
        type: "bar",
        data: [audit.pending || 0, audit.success || 0, audit.failed || 0, audit.void || 0],
      }],
    });
  }
  const categoryChart = chart("predictionCategoryChart");
  if (categoryChart) {
    const categories = audit.by_category || [];
    categoryChart.setOption({
      color: ["#66d7b3", "#b65353", "#8293a8"],
      tooltip: { trigger: "axis" },
      legend: { top: 0 },
      grid: { left: 42, right: 12, top: 42, bottom: 34 },
      xAxis: { type: "category", data: categories.map(item => item.category) },
      yAxis: { type: "value" },
      series: [
        { name: "success", type: "bar", stack: "result", data: categories.map(item => item.success || 0) },
        { name: "failed", type: "bar", stack: "result", data: categories.map(item => item.failed || 0) },
        { name: "pending", type: "bar", stack: "result", data: categories.map(item => item.pending || 0) },
      ],
    });
  }
};

const renderPortfolioChart = page => {
  const points = page.kind === "total"
    ? state.summary.equity || []
    : (state.summary.equity || []).filter(item => item.platform === page.platform);
  const dates = [...new Set(points.map(item => item.date))].sort();
  const platforms = page.kind === "total" ? [...new Set(points.map(item => item.platform))] : [page.platform];
  const instance = chart("portfolioChart");
  if (!instance) return;
  instance.setOption({
    color: ["#16a7c8", "#66d7b3", "#d89b38", "#596a87"],
    tooltip: { trigger: "axis" },
    legend: { top: 0 },
    grid: { left: 54, right: 18, top: 42, bottom: 34 },
    xAxis: { type: "category", data: dates },
    yAxis: { type: "value", axisLabel: { formatter: value => money(value) } },
    series: platforms.map(platform => ({
      name: platformLabel(platform),
      type: "line",
      smooth: true,
      data: dates.map(date => {
        const point = points.find(item => item.platform === platform && item.date === date);
        return point ? point.portfolio_value_usd : null;
      }),
    })),
  });
};

const renderAllocationChart = page => {
  const instance = chart("allocationChart");
  if (!instance) return;
  if (page.kind === "total") {
    const platforms = state.summary.platforms || [];
    instance.setOption({
      color: ["#66d7b3", "#d89b38"],
      tooltip: { trigger: "axis" },
      legend: { top: 0 },
      grid: { left: 48, right: 12, top: 42, bottom: 34 },
      xAxis: { type: "category", data: platforms.map(item => platformLabel(item.platform)) },
      yAxis: { type: "value", axisLabel: { formatter: value => money(value) } },
      series: [
        { name: "Cash", type: "bar", stack: "account", data: platforms.map(item => item.cash_balance_usd) },
        { name: "Exposure", type: "bar", stack: "account", data: platforms.map(item => item.exposure_usd) },
      ],
    });
    return;
  }

  const platform = platformMeta(page.platform);
  instance.setOption({
    color: ["#66d7b3", "#d89b38"],
    tooltip: { trigger: "axis" },
    grid: { left: 48, right: 12, top: 20, bottom: 34 },
    xAxis: { type: "category", data: ["现金", "暴露"] },
    yAxis: { type: "value", axisLabel: { formatter: value => money(value) } },
    series: [{ name: page.title, type: "bar", data: [platform.cash_balance_usd, platform.exposure_usd] }],
  });
};

const renderEdgeChart = page => {
  const points = page.kind === "total"
    ? state.summary.edge_scatter || []
    : (state.summary.edge_scatter || []).filter(item => item.platform === page.platform);
  const instance = chart("edgeChart");
  if (!instance) return;
  instance.setOption({
    color: ["#16a7c8"],
    tooltip: {
      formatter: item => {
        const row = item.data;
        return `${escapeHtml(row[3])}<br>Edge: ${(row[0] * 100).toFixed(1)}%<br>Confidence: ${(row[1] * 100).toFixed(1)}%<br>Notional: ${money(row[2])}`;
      },
    },
    grid: { left: 44, right: 16, top: 20, bottom: 36 },
    xAxis: { name: "Edge", axisLabel: { formatter: value => `${(value * 100).toFixed(0)}%` } },
    yAxis: { name: "Confidence", axisLabel: { formatter: value => `${(value * 100).toFixed(0)}%` } },
    series: [{
      type: "scatter",
      symbolSize: point => Math.max(8, Math.min(34, Math.sqrt(Math.abs(point[2] || 0)))),
      data: points.map(item => [item.edge, item.confidence, item.notional_usd, item.market_title]),
    }],
  });
};

const bindPageEvents = () => {
  bindSourceTableEvents();
  bindReportTableEvents();
  bindPredictionTableEvents();
};

const bindSourceTableEvents = () => {
  bindFilterInput("sourceSearch", state.sourceFilters, "query");
  bindFilterInput("sourceCategory", state.sourceFilters, "category", "change");
  bindFilterInput("sourceDateFrom", state.sourceFilters, "dateFrom", "change");
  bindFilterInput("sourceDateTo", state.sourceFilters, "dateTo", "change");
  bindPageSize("sourcePageSize", state.sourceFilters);
  const reset = document.getElementById("sourceReset");
  if (reset) {
    reset.addEventListener("click", () => {
      state.sourceFilters = { query: "", category: "", dateFrom: "", dateTo: "", sortKey: "", sortDirection: "", page: 1, pageSize: 10 };
      renderApp();
    });
  }
  bindTableSort("source", state.sourceFilters);
  bindPaginationButtons("source", state.sourceFilters);
};

const bindReportTableEvents = () => {
  bindFilterInput("reportSearch", state.reportFilters, "query");
  bindFilterInput("reportPeriod", state.reportFilters, "period", "change");
  bindFilterInput("reportDateFrom", state.reportFilters, "dateFrom", "change");
  bindFilterInput("reportDateTo", state.reportFilters, "dateTo", "change");
  bindPageSize("reportPageSize", state.reportFilters);
  const reset = document.getElementById("reportReset");
  if (reset) {
    reset.addEventListener("click", () => {
      state.reportFilters = { query: "", period: "", dateFrom: "", dateTo: "", sortKey: "", sortDirection: "", page: 1, pageSize: 10 };
      renderApp();
    });
  }
  bindTableSort("report", state.reportFilters);
  bindPaginationButtons("report", state.reportFilters);
};

const bindFilterInput = (id, filters, key, eventName = "input") => {
  const element = document.getElementById(id);
  if (!element) return;
  element.addEventListener(eventName, event => {
    filters[key] = event.currentTarget.value;
    filters.page = 1;
    renderApp();
  });
};

const bindPageSize = (id, filters) => {
  const element = document.getElementById(id);
  if (!element) return;
  element.addEventListener("change", event => {
    filters.pageSize = Number(event.currentTarget.value);
    filters.page = 1;
    renderApp();
  });
};

const bindTableSort = (scope, filters) => {
  document.querySelectorAll(`.table-sort[data-table-scope="${scope}"]`).forEach(button => {
    button.addEventListener("click", event => {
      const key = event.currentTarget.getAttribute("data-sort-key");
      if (!key) return;
      cycleSort(filters, key);
      renderApp();
    });
  });
};

const bindPaginationButtons = (scope, filters) => {
  document.querySelectorAll(`[data-table-scope="${scope}"][data-page-action]`).forEach(button => {
    button.addEventListener("click", event => {
      const action = event.currentTarget.getAttribute("data-page-action");
      filters.page += action === "next" ? 1 : -1;
      renderApp();
    });
  });
};

const cycleSort = (filters, key) => {
  if (filters.sortKey !== key) {
    filters.sortKey = key;
    filters.sortDirection = "asc";
  } else if (filters.sortDirection === "asc") {
    filters.sortDirection = "desc";
  } else {
    filters.sortKey = "";
    filters.sortDirection = "";
  }
  filters.page = 1;
};

const bindPredictionTableEvents = () => {
  const search = document.getElementById("predictionSearch");
  if (search) {
    search.addEventListener("input", event => {
      state.predictionFilters.query = event.currentTarget.value;
      state.predictionFilters.page = 1;
      renderApp();
    });
  }
  const category = document.getElementById("predictionCategory");
  if (category) {
    category.addEventListener("change", event => {
      state.predictionFilters.category = event.currentTarget.value;
      state.predictionFilters.page = 1;
      renderApp();
    });
  }
  const dateFrom = document.getElementById("predictionDateFrom");
  if (dateFrom) {
    dateFrom.addEventListener("change", event => {
      state.predictionFilters.dateFrom = event.currentTarget.value;
      state.predictionFilters.page = 1;
      renderApp();
    });
  }
  const dateTo = document.getElementById("predictionDateTo");
  if (dateTo) {
    dateTo.addEventListener("change", event => {
      state.predictionFilters.dateTo = event.currentTarget.value;
      state.predictionFilters.page = 1;
      renderApp();
    });
  }
  const pageSize = document.getElementById("predictionPageSize");
  if (pageSize) {
    pageSize.addEventListener("change", event => {
      state.predictionFilters.pageSize = Number(event.currentTarget.value);
      state.predictionFilters.page = 1;
      renderApp();
    });
  }
  const reset = document.getElementById("predictionReset");
  if (reset) {
    reset.addEventListener("click", () => {
      state.predictionFilters = {
        query: "",
        category: "",
        status: "all",
        dateFrom: "",
        dateTo: "",
        sortKey: "",
        sortDirection: "",
        page: 1,
        pageSize: 10,
      };
      renderApp();
    });
  }
  document.querySelectorAll("[data-prediction-status]").forEach(button => {
    button.addEventListener("click", event => {
      state.predictionFilters.status = event.currentTarget.getAttribute("data-prediction-status") || "all";
      state.predictionFilters.page = 1;
      renderApp();
    });
  });
  document.querySelectorAll(".table-sort:not([data-table-scope])").forEach(button => {
    button.addEventListener("click", event => {
      const key = event.currentTarget.getAttribute("data-sort-key");
      if (!key) return;
      cycleSort(state.predictionFilters, key);
      renderApp();
    });
  });
  const prev = document.getElementById("predictionPrev");
  if (prev) {
    prev.addEventListener("click", () => {
      state.predictionFilters.page -= 1;
      renderApp();
    });
  }
  const next = document.getElementById("predictionNext");
  if (next) {
    next.addEventListener("click", () => {
      state.predictionFilters.page += 1;
      renderApp();
    });
  }
};

const formPayload = form => {
  const data = Object.fromEntries(new FormData(form).entries());
  for (const key of ["position_id", "notional_usd", "quantity", "price_usd", "fees_usd", "confidence"]) {
    if (data[key] === "") {
      delete data[key];
    }
  }
  data.close_all = data.close_all === "1";
  return data;
};

const predictionPayload = form => {
  const data = Object.fromEntries(new FormData(form).entries());
  for (const key of ["date", "market_id", "market_url", "side", "market_probability", "subjective_probability", "confidence", "due_date", "source_files", "resolution_criteria"]) {
    if (data[key] === "") delete data[key];
  }
  return data;
};

const predictionCheckPayload = form => {
  const data = Object.fromEntries(new FormData(form).entries());
  data.prediction_id = Number(form.getAttribute("data-prediction-id"));
  for (const key of ["verification_date", "verification_result", "verification_notes", "success_takeaway", "failure_review", "source_files"]) {
    if (data[key] === "") delete data[key];
  }
  return data;
};

const displaySourceDay = source => {
  if (!source) return "资料日期";
  return shortDate(source.published_day || source.accessed_date || source.date) || "资料日期";
};

const sourceTime = source => {
  if (source.published_time) return source.published_time;
  return shortDate(source.published_day || source.accessed_date || source.date) || "无时间";
};

const sourceDateLabel = source => {
  if (source.published_date) return `发布时间 ${cleanDateText(source.published_date)}`;
  if (source.accessed_date) return `访问日期 ${cleanDateText(source.accessed_date)}`;
  if (source.date) return `资料日期 ${source.date}`;
  return "未记录日期";
};

const cleanDateText = raw => String(raw || "").replace(/^accessed\s+/i, "").trim();

const shortDate = raw => {
  if (!raw) return "";
  const match = String(raw).match(/(\d{4})[-/](\d{2})[-/](\d{2})/);
  if (!match) return String(raw);
  return `${Number(match[2])}月${Number(match[3])}日`;
};

const escapeHtml = value => String(value)
  .replaceAll("&", "&amp;")
  .replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;")
  .replaceAll('"', "&quot;")
  .replaceAll("'", "&#039;");

const escapeAttribute = value => escapeHtml(value).replaceAll("`", "&#096;");

document.getElementById("refreshButton").addEventListener("click", async () => {
  try {
    await loadData();
    renderApp();
    setStatus("已刷新");
  } catch (error) {
    setStatus(error.message, "error");
  }
});

document.getElementById("exportButton").addEventListener("click", async () => {
  try {
    const result = await api("/api/export-csv", { method: "POST", body: "{}" });
    await loadData();
    renderApp();
    setStatus(`已导出 ${result.entries} 条账本`);
  } catch (error) {
    setStatus(error.message, "error");
  }
});

window.addEventListener("resize", () => {
  Object.values(state.charts).forEach(instance => instance.resize());
});

loadData()
  .then(() => {
    renderApp();
    setStatus("已连接 SQLite");
  })
  .catch(error => setStatus(error.message, "error"));
