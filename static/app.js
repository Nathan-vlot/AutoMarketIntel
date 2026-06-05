const state = {
  ranking: [],
  product_library: [],
  files: [],
  ocr: [],
  text_entries: [],
  backups: [],
  core_data: [],
  score_history: [],
  score_weights: {},
};

const colors = ["#2563eb", "#f97316", "#16a34a", "#9333ea", "#dc2626", "#0891b2", "#ca8a04", "#be123c"];
const scoreWeightLabels = {
  demand: "销量",
  revenue: "销售额",
  bsr: "BSR",
  profit: "利润",
  review_barrier: "评论壁垒",
  seller_competition: "竞品卖家数",
  fitment: "适配车型",
  lane: "改装赛道",
  keyword: "关键词趋势",
  manual: "人工判断",
};

async function api(url, options = {}) {
  const res = await fetch(url, options);
  if (!res.ok) {
    let detail = await res.text();
    try { detail = JSON.parse(detail).detail || detail; } catch {}
    throw new Error(detail || `HTTP ${res.status}`);
  }
  const type = res.headers.get("content-type") || "";
  return type.includes("application/json") ? res.json() : res.blob();
}

function esc(value) {
  const text = value === null || value === undefined ? "" : String(value);
  return text.replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}

function fmt(value) {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "number") return Number.isInteger(value) ? value.toLocaleString() : value.toLocaleString(undefined, { maximumFractionDigits: 1 });
  return String(value);
}

function todayStamp() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}`;
}

function table(rows, columns) {
  if (!rows || rows.length === 0) return '<div class="empty">暂无数据</div>';
  const head = columns.map((c) => `<th>${esc(c.label)}</th>`).join("");
  const body = rows.map((row) => `<tr>${columns.map((col) => {
    if (col.key === "_pick") return `<td><input type="checkbox" class="analysisPick" value="${esc(row.asin)}" /></td>`;
    if (col.key === "_actions" && row.asin) return `<td class="rowActions"><button data-action="analyze" data-asin="${esc(row.asin)}">分析</button></td>`;
    if (col.key === "_detail" && row.asin) return `<td class="rowActions"><button class="iconBtn" title="Open detail" data-action="detail" data-asin="${esc(row.asin)}">&gt;</button></td>`;
    if (col.render) return `<td>${col.render(row)}</td>`;
    return `<td>${esc(fmt(row[col.key]))}</td>`;
  }).join("")}</tr>`).join("");
  return `<div class="tableWrap"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

function showTab(name) {
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".panel").forEach((p) => p.classList.add("hidden"));
  document.getElementById(`tab-${name}`).classList.remove("hidden");
}

async function loadDashboard() {
  const health = await api("/api/health");
  document.getElementById("status").textContent = `本地数据库：${health.db_path}`;
  const cachePath = document.getElementById("cachePath");
  if (cachePath) cachePath.textContent = health.cache_dir || "";
  const data = await api("/api/dashboard");
  const backups = await api("/api/backups");
  Object.assign(state, data, { backups: backups.items || [] });
  document.getElementById("kFiles").textContent = data.counts.files || 0;
  document.getElementById("kProducts").textContent = data.counts.products || 0;
  document.getElementById("kManual").textContent = data.counts.manual || 0;
  document.getElementById("kCore").textContent = data.counts.core_data || 0;
  document.getElementById("kOcr").textContent = data.counts.ocr || 0;
  document.getElementById("kScores").textContent = data.counts.score_versions || 0;
  renderAll();
}

function renderAll() {
  renderRanking(state.ranking || [], "opportunity");
  renderProductLibrary();
  renderBrandLibrary();
  renderCoreData(state.core_data || []);
  renderUploadTables();
  renderFiles();
  renderScoreControls();
  renderScoreHistory();
}

function renderFiles() {
  document.getElementById("fileTable").innerHTML = table(state.files || [], [
    { key: "file_name", label: "文件名" },
    { key: "file_type", label: "类型" },
    { key: "size_bytes", label: "大小" },
    { key: "imported_at", label: "导入时间" },
  ]);
  document.getElementById("backupTable").innerHTML = table(state.backups || [], [
    { key: "file_name", label: "归档文件" },
    { key: "archive_type", label: "类型" },
    { key: "size_bytes", label: "大小" },
    { key: "created_at", label: "生成时间" },
    { key: "path", label: "本地路径" },
  ]);
}

function renderUploadTables() {
  document.getElementById("ocrTable").innerHTML = table(state.ocr || [], [
    { key: "file_name", label: "截图" },
    { key: "text_count", label: "识别行数" },
    { key: "avg_confidence", label: "置信度" },
    { key: "asins", label: "识别ASIN" },
    { key: "prices", label: "价格候选" },
    { key: "bsr_values", label: "BSR候选" },
  ]);
}

function renderProductLibrary() {
  document.getElementById("productLibraryTable").innerHTML = table(state.product_library || [], [
    { key: "asin", label: "ASIN" },
    { key: "custom_name", label: "自定义名称" },
    { key: "amazon_title", label: "Amazon标题/识别标题" },
    { key: "brand", label: "品牌" },
    { key: "modification_lane", label: "改装赛道" },
    { key: "vehicle_fitment", label: "适配车型" },
    { key: "monthly_sales", label: "月销量" },
    { key: "monthly_revenue", label: "月销售额" },
    { key: "small_bsr", label: "小类BSR" },
    { key: "price", label: "价格" },
    { key: "_detail", label: "详情" },
  ]);
  wireDetailButtons();
  document.getElementById("textEntryTable").innerHTML = table(state.text_entries || [], [
    { key: "asin", label: "ASIN" },
    { key: "title", label: "标题" },
    { key: "brand", label: "品牌" },
    { key: "fitment_years", label: "适配年份" },
    { key: "fitment_models", label: "适配车型" },
    { key: "replace_part_numbers", label: "替换编号" },
    { key: "created_at", label: "时间" },
  ]);
}

function renderBrandLibrary() {
  const grouped = new Map();
  (state.product_library || []).forEach((row) => {
    const brand = row.brand || "未识别品牌";
    const item = grouped.get(brand) || { brand, asin_count: 0, monthly_sales: 0, monthly_revenue: 0, score_sum: 0, score_count: 0 };
    item.asin_count += 1;
    item.monthly_sales += Number(row.monthly_sales || 0);
    item.monthly_revenue += Number(row.monthly_revenue || 0);
    if (Number.isFinite(Number(row.opportunity_score))) {
      item.score_sum += Number(row.opportunity_score);
      item.score_count += 1;
    }
    grouped.set(brand, item);
  });
  const rows = [...grouped.values()].map((row) => ({
    brand: row.brand,
    asin_count: row.asin_count,
    monthly_sales: row.monthly_sales,
    monthly_revenue: row.monthly_revenue,
    avg_score: row.score_count ? row.score_sum / row.score_count : "",
  })).sort((a, b) => Number(b.monthly_sales || 0) - Number(a.monthly_sales || 0));
  document.getElementById("brandLibraryTable").innerHTML = table(rows, [
    { key: "brand", label: "品牌" },
    { key: "asin_count", label: "ASIN数" },
    { key: "monthly_sales", label: "合计月销量" },
    { key: "monthly_revenue", label: "合计月销售额" },
    { key: "avg_score", label: "平均机会分" },
  ]);
}

function sourceName(type) {
  return {
    competitor_lookup: "竞品分析",
    asin_detail: "ASIN详情",
    keepa_info: "Keepa历史",
    traffic_keyword: "流量词反查",
  }[type] || type;
}

function renderCoreData(rows) {
  document.getElementById("coreDataTable").innerHTML = table(rows || [], [
    { key: "source_type", label: "数据源", render: (r) => esc(sourceName(r.source_type)) },
    { key: "asin", label: "ASIN" },
    { key: "competitor_asin", label: "竞品ASIN" },
    { key: "query", label: "查询词/产品名" },
    { key: "monthly_sales", label: "月销量" },
    { key: "monthly_revenue", label: "月销售额" },
    { key: "price", label: "价格" },
    { key: "review_count", label: "评论数" },
    { key: "rating_avg", label: "星级" },
    { key: "brand", label: "Brand" },
    { key: "traffic_keywords", label: "流量词" },
    { key: "created_at", label: "录入时间" },
  ]);
}

function setCoreSource(type) {
  document.querySelector('#coreDataForm [name="source_type"]').value = type;
  document.querySelectorAll(".sourceTab").forEach((btn) => btn.classList.toggle("active", btn.dataset.source === type));
  document.querySelectorAll("[data-core]").forEach((el) => {
    const allowed = (el.dataset.core || "").split(/\s+/).includes(type);
    el.classList.toggle("hidden", !allowed);
    el.querySelectorAll?.("input, textarea, select").forEach((child) => child.disabled = !allowed);
    if ("disabled" in el) el.disabled = !allowed;
  });
}

async function loadCoreData() {
  const type = document.getElementById("coreFilter").value;
  const data = await api(`/api/core-data?source_type=${encodeURIComponent(type)}`);
  renderCoreData(data.items || []);
}

function rankingColumns(mode) {
  if (mode === "category_sales") {
    return [
      { key: "category", label: "品类/赛道" },
      { key: "asin_count", label: "ASIN数" },
      { key: "monthly_sales", label: "合计月销量" },
      { key: "monthly_revenue", label: "合计销售额" },
      { key: "avg_score", label: "平均机会分" },
    ];
  }
  if (mode === "vehicle") {
    return [
      { key: "vehicle_fitment", label: "车型/适配范围" },
      { key: "asin_count", label: "ASIN数" },
      { key: "monthly_sales", label: "合计月销量" },
      { key: "vehicle_score", label: "车型机会系数" },
    ];
  }
  return [
    { key: "opportunity_score", label: "总分" },
    { key: "profit_score", label: "利润分" },
    { key: "seller_competition_score", label: "卖家竞争分" },
    { key: "keyword_score", label: "关键词分" },
    { key: "asin", label: "ASIN" },
    { key: "custom_name", label: "自定义名称" },
    { key: "title", label: "Amazon标题/识别标题" },
    { key: "brand", label: "品牌" },
    { key: "modification_lane", label: "改装赛道" },
    { key: "vehicle_fitment", label: "适配车型" },
    { key: "monthly_sales", label: "月销量" },
    { key: "monthly_revenue", label: "月销售额" },
    { key: "small_bsr", label: "小类BSR" },
    { key: "price", label: "价格" },
    { key: "_actions", label: "操作" },
  ];
}

function renderRanking(rows, mode) {
  document.getElementById("topRanking").innerHTML = table((state.ranking || []).slice(0, 10), rankingColumns("opportunity").slice(0, 10));
  document.getElementById("rankingTable").innerHTML = table(rows || [], rankingColumns(mode));
  wireAnalyzeButtons();
}

function buildSeriesSvg(seriesList, xKey, yKey, options = {}) {
  const pointsBySeries = seriesList.map((series, seriesIndex) => ({
    ...series,
    color: colors[seriesIndex % colors.length],
    points: (series.rows || []).map((row) => ({ row, x: row[xKey], y: Number(row[yKey]) })).filter((p) => Number.isFinite(p.y) && p.y > 0),
  })).filter((series) => series.points.length);
  if (!pointsBySeries.length) return '<div class="empty">No trend data</div>';

  const allValues = pointsBySeries.flatMap((s) => s.points.map((p) => p.y));
  const width = 820, height = options.bsr ? 300 : 240, padL = options.bsr ? 58 : 38, padR = 18, padT = 22, padB = 34;
  const min = Math.min(...allValues), max = Math.max(...allValues);
  const maxLen = Math.max(...pointsBySeries.map((s) => s.points.length));
  const yMin = options.bsr ? Math.max(1, min * 0.75) : min;
  const yMax = options.bsr ? Math.max(max * 1.25, yMin + 1) : max;
  const logMin = Math.log10(yMin);
  const logMax = Math.log10(yMax);
  const denom = options.bsr ? Math.max(logMax - logMin, 0.0001) : (max === min ? 1 : max - min);
  const xFor = (i, len) => padL + (i * (width - padL - padR)) / Math.max(len - 1, 1);
  const yFor = (value) => {
    if (options.bsr) {
      const ratio = (Math.log10(Math.max(value, 1)) - logMin) / denom;
      return padT + ratio * (height - padT - padB);
    }
    const ratio = (value - min) / denom;
    return height - padB - ratio * (height - padT - padB);
  };

  const gridVals = options.bsr ? [1, 10, 100, 1000, 10000, 100000].filter((v) => v >= yMin && v <= yMax) : [];
  const grid = gridVals.map((v) => {
    const y = yFor(v);
    const label = v >= 1000 ? `${v / 1000}k` : String(v);
    return `<line x1="${padL}" x2="${width - padR}" y1="${y}" y2="${y}" class="chartGridLine" />
      <text x="8" y="${y + 4}" class="axisLabel">Top ${label}</text>`;
  }).join("");

  const paths = pointsBySeries.map((series) => {
    const coords = series.points.map((p, i) => ({ ...p, xPos: xFor(i, series.points.length), yPos: yFor(p.y) }));
    const poly = coords.map((p) => `${p.xPos},${p.yPos}`).join(" ");
    const circles = coords.map((p) => `<circle cx="${p.xPos}" cy="${p.yPos}" r="${options.bsr ? 3 : 4}" fill="${series.color}"><title>${esc(series.name)} | ${esc(p.row[xKey])}: ${esc(p.row[yKey])}</title></circle>`).join("");
    return `<polyline fill="none" stroke="${series.color}" stroke-width="${options.bsr ? 2.4 : 3}" points="${poly}" />${circles}`;
  }).join("");
  const legend = pointsBySeries.map((s) => `<span class="legendSwatch" style="background:${s.color}"></span>${esc(s.name)}`).join(" ");
  const caption = options.bsr
    ? `BSR\u6392\u540d\u8d8a\u5c0f\u8d8a\u597d\uff1b\u56fe\u4e2d\u8d8a\u9760\u4e0a\u4ee3\u8868\u6392\u540d\u8d8a\u9760\u524d\u3002\u8303\u56f4 ${fmt(Math.round(min))} - ${fmt(Math.round(max))}`
    : `\u8303\u56f4 ${fmt(min)} - ${fmt(max)}\uff0c\u5e8f\u5217 ${pointsBySeries.length}\uff0c\u6700\u591a ${maxLen} \u4e2a\u70b9`;
  return `<div class="chartLegend">${legend}</div><div class="chartCaption">${caption}</div><svg class="spark ${options.bsr ? 'bsrSpark' : ''}" viewBox="0 0 ${width} ${height}">
    ${grid}
    ${paths}
  </svg>`;
}

function buildBarSvg(seriesList, xKey, yKey) {
  const series = seriesList.filter((s) => (s.rows || []).some((row) => Number(row[yKey]) > 0));
  if (!series.length) return '<div class="empty">No revenue data</div>';
  const width = 820, height = 250, padL = 50, padR = 18, padT = 22, padB = 42;
  const allValues = series.flatMap((s) => (s.rows || []).map((row) => Number(row[yKey] || 0))).filter((v) => Number.isFinite(v) && v >= 0);
  const max = Math.max(...allValues, 1);
  const periods = [...new Set(series.flatMap((s) => (s.rows || []).map((row) => row[xKey]).filter(Boolean)))].sort();
  const xStep = (width - padL - padR) / Math.max(periods.length, 1);
  const barW = Math.max(4, Math.min(18, (xStep * 0.72) / Math.max(series.length, 1)));
  const yFor = (value) => height - padB - (Number(value || 0) / max) * (height - padT - padB);
  const grid = [0.25, 0.5, 0.75, 1].map((ratio) => {
    const y = height - padB - ratio * (height - padT - padB);
    return `<line x1="${padL}" x2="${width - padR}" y1="${y}" y2="${y}" class="chartGridLine" />`;
  }).join("");
  const bars = series.map((s, si) => {
    const color = colors[si % colors.length];
    const byPeriod = new Map((s.rows || []).map((row) => [row[xKey], row]));
    return periods.map((period, pi) => {
      const row = byPeriod.get(period) || {};
      const value = Number(row[yKey] || 0);
      const x = padL + pi * xStep + (xStep - barW * series.length) / 2 + si * barW;
      const y = yFor(value);
      const h = height - padB - y;
      return `<rect x="${x}" y="${y}" width="${barW}" height="${Math.max(0, h)}" fill="${color}" rx="2"><title>${esc(s.name)} | ${esc(period)}: ${fmt(value)}</title></rect>`;
    }).join("");
  }).join("");
  const labels = periods.filter((_p, i) => i % Math.ceil(Math.max(periods.length / 8, 1)) === 0).map((period) => {
    const i = periods.indexOf(period);
    return `<text x="${padL + i * xStep + xStep / 2}" y="${height - 13}" text-anchor="middle" class="axisLabel">${esc(period)}</text>`;
  }).join("");
  const legend = series.map((s, i) => `<span class="legendSwatch" style="background:${colors[i % colors.length]}"></span>${esc(s.name)}`).join(" ");
  return `<div class="chartLegend">${legend}</div><div class="chartCaption">\u9500\u552e\u989d = \u5386\u53f2\u9500\u91cf\u8868\u4e2d\u7684 revenue\uff0c\u60ac\u505c\u67f1\u5b50\u53ef\u770b\u5177\u4f53\u6570\u503c\u3002</div><svg class="spark revenueSpark" viewBox="0 0 ${width} ${height}">${grid}${bars}${labels}</svg>`;
}

function bsrPriorityLabel(value) {
  const v = Number(value);
  if (!Number.isFinite(v) || v <= 0) return "\u65e0BSR";
  if (v <= 10) return "S\u7ea7\uff1a\u7c7b\u76ee\u5934\u90e8\uff0c\u5f3a\u9700\u6c42\u4e5f\u5f3a\u7ade\u4e89";
  if (v <= 100) return "A\u7ea7\uff1a\u9700\u6c42\u5f3a\uff0c\u4f18\u5148\u9a8c\u8bc1\u5229\u6da6/\u58c1\u5792";
  if (v <= 1000) return "B\u7ea7\uff1a\u53ef\u505a\uff0c\u7ed3\u5408\u9500\u91cf\u548c\u9002\u914d\u8f66\u578b\u5224\u65ad";
  if (v <= 10000) return "C\u7ea7\uff1a\u957f\u5c3e\u673a\u4f1a\uff0c\u9700\u770b\u7ec6\u5206\u8f66\u578b/\u5173\u952e\u8bcd";
  return "D\u7ea7\uff1a\u9700\u6c42\u5f31\u6216\u7c7b\u76ee\u4e0d\u51c6\uff0c\u8c28\u614e";
}

function bsrPriorityRows(items) {
  return items.map((item) => {
    const score = item.score || {};
    const values = (item.bsr || []).map((row) => Number(row.bsr_display)).filter((v) => Number.isFinite(v) && v > 0);
    const best = values.length ? Math.min(...values) : Number(score.small_bsr || score.large_bsr || 0);
    const latest = values.length ? values[values.length - 1] : best;
    const volatility = values.length > 1 ? (Math.max(...values) - Math.min(...values)) / Math.max(best, 1) : 0;
    return {
      asin: item.asin,
      best_bsr: best || "",
      latest_bsr: latest || "",
      bsr_score: score.bsr_score ?? "",
      bsr_priority: bsrPriorityLabel(best),
      volatility: values.length > 1 ? (volatility > 5 ? "\u9ad8" : volatility > 1.5 ? "\u4e2d" : "\u4f4e") : "",
      note: volatility > 5 ? "\u6ce2\u52a8\u5927\uff1a\u53ef\u80fd\u5b63\u8282\u6027/\u65ad\u8d27/\u4fc3\u9500" : "",
    };
  });
}

function buildForecastSvg(rows) {
  const series = [
    { name: "GMV", rows: rows || [], yKey: "forecast_gmv", color: "#2563eb" },
    { name: "Profit", rows: rows || [], yKey: "forecast_profit", color: "#16a34a" },
  ];
  const allValues = series.flatMap((s) => s.rows.map((row) => Number(row[s.yKey]))).filter((v) => Number.isFinite(v) && v >= 0);
  if (!allValues.length) return '<div class="empty">No forecast data</div>';
  const width = 820, height = 260, padL = 54, padR = 18, padT = 22, padB = 38;
  const max = Math.max(...allValues, 1);
  const xFor = (i, len) => padL + (i * (width - padL - padR)) / Math.max(len - 1, 1);
  const yFor = (value) => height - padB - (Number(value || 0) / max) * (height - padT - padB);
  const grid = [0, 0.25, 0.5, 0.75, 1].map((ratio) => {
    const y = height - padB - ratio * (height - padT - padB);
    return `<line x1="${padL}" x2="${width - padR}" y1="${y}" y2="${y}" class="chartGridLine" />`;
  }).join("");
  const paths = series.map((s) => {
    const coords = s.rows.map((row, i) => ({ row, x: xFor(i, s.rows.length), y: yFor(row[s.yKey]), value: Number(row[s.yKey] || 0) }));
    const poly = coords.map((p) => `${p.x},${p.y}`).join(" ");
    const circles = coords.map((p) => `<circle cx="${p.x}" cy="${p.y}" r="3.5" fill="${s.color}"><title>${esc(s.name)} | ${esc(p.row.period)}: ${fmt(p.value)}</title></circle>`).join("");
    return `<polyline fill="none" stroke="${s.color}" stroke-width="3" points="${poly}" />${circles}`;
  }).join("");
  const labels = (rows || []).filter((_row, i) => i % 3 === 0).map((row, i) => {
    const idx = i * 3;
    return `<text x="${xFor(idx, rows.length)}" y="${height - 12}" text-anchor="middle" class="axisLabel">${esc(row.period)}</text>`;
  }).join("");
  const legend = series.map((s) => `<span class="legendSwatch" style="background:${s.color}"></span>${esc(s.name)}`).join(" ");
  return `<div class="chartLegend">${legend}</div><div class="chartCaption">Forecast based on historical monthly sales; GMV = units x price, profit = units x estimated unit profit.</div><svg class="spark forecastSpark" viewBox="0 0 ${width} ${height}">${grid}${paths}${labels}</svg>`;
}

function pieSlicePath(cx, cy, r, start, end) {
  const x1 = cx + r * Math.cos(start);
  const y1 = cy + r * Math.sin(start);
  const x2 = cx + r * Math.cos(end);
  const y2 = cy + r * Math.sin(end);
  const largeArc = end - start > Math.PI ? 1 : 0;
  return `M ${cx} ${cy} L ${x1} ${y1} A ${r} ${r} 0 ${largeArc} 1 ${x2} ${y2} Z`;
}

function buildCostPie(row) {
  const items = [
    { key: "purchase_cost_est", label: "\u91c7\u8d2d\u6210\u672c", color: "#2563eb" },
    { key: "packaging_cost_est", label: "\u5305\u88c5", color: "#f97316" },
    { key: "first_leg_cost_est", label: "\u5934\u7a0b/\u6d77\u8fd0", color: "#0891b2" },
    { key: "duty_cost_est", label: "\u5173\u7a0e", color: "#ca8a04" },
    { key: "referral_fee_est", label: "Amazon\u4f63\u91d1", color: "#9333ea" },
    { key: "fba_fees", label: "FBA", color: "#dc2626" },
    { key: "ad_cost_est", label: "\u5e7f\u544a", color: "#be123c" },
    { key: "true_profit_per_unit_est", label: "\u4f30\u7b97\u5229\u6da6", color: "#16a34a" },
  ].map((item) => ({ ...item, value: Number(row[item.key] || 0) })).filter((item) => Number.isFinite(item.value) && item.value > 0);
  if (!items.length) return '<div class="empty">\u6682\u65e0\u5229\u6da6\u62c6\u5206\u6570\u636e</div>';
  const total = items.reduce((sum, item) => sum + item.value, 0);
  let angle = -Math.PI / 2;
  const slices = items.map((item) => {
    const next = angle + (item.value / total) * Math.PI * 2;
    const path = `<path d="${pieSlicePath(90, 90, 74, angle, next)}" fill="${item.color}"><title>${esc(item.label)}: ${fmt(item.value)}</title></path>`;
    angle = next;
    return path;
  }).join("");
  const legend = items.map((item) => `<span><i style="background:${item.color}"></i>${esc(item.label)} ${fmt(item.value)}</span>`).join("");
  const note = row.profit_model_note ? `<div class="chartCaption">${esc(row.profit_model_note)}</div>` : "";
  return `<div class="profitPie"><svg viewBox="0 0 180 180">${slices}<circle cx="90" cy="90" r="38" fill="white" /><text x="90" y="86" text-anchor="middle" class="pieCenter">${fmt(row.true_margin_est)}%</text><text x="90" y="106" text-anchor="middle" class="axisLabel">\u771f\u5b9e\u4f30\u7b97</text></svg><div class="pieLegend">${legend}</div></div>${note}`;
}

function wireAnalyzeButtons() {
  document.querySelectorAll('[data-action="analyze"]').forEach((btn) => {
    btn.addEventListener("click", async () => {
      showTab("analysis");
      document.getElementById("analysisQuery").value = btn.dataset.asin;
      await analyzeAsins([btn.dataset.asin]);
    });
  });
}


function wireDetailButtons() {
  document.querySelectorAll('[data-action="detail"]').forEach((btn) => {
    btn.addEventListener("click", () => openProductDetail(btn.dataset.asin));
  });
}

const editFields = [
  "asin", "custom_name", "amazon_title", "brand", "category_path", "amazon_url", "first_available_date",
  "image_url",
  "price", "monthly_sales", "monthly_revenue", "small_bsr", "large_bsr", "rating_avg", "review_count",
  "modification_lane", "vehicle_fitment", "fitment_years", "fitment_models", "replace_part_numbers",
  "material", "connector_type", "notes"
];

function fillProductEditForm(detail) {
  const form = document.getElementById("productEditForm");
  const data = { ...(detail.library || {}), ...(detail.edit || {}) };
  form.reset();
  editFields.forEach((field) => {
    const el = form.elements[field];
    if (el) el.value = data[field] ?? "";
  });
  form.elements.asin.value = detail.asin;
  document.getElementById("detailTitle").textContent = `${detail.asin} 详情`;
  document.getElementById("detailSubtitle").textContent = data.amazon_title || data.custom_name || "基础信息和改装补充统一归档在此 ASIN 下。";
  const amazonUrl = data.amazon_url || `https://www.amazon.com/dp/${detail.asin}`;
  const imageUrl = data.image_url || "";
  form.elements.amazon_url.value = amazonUrl;
  document.getElementById("detailAmazonLink").href = amazonUrl;
  document.getElementById("detailAmazonLink").textContent = amazonUrl;
  const img = document.getElementById("detailImage");
  img.src = imageUrl;
  img.classList.toggle("emptyImage", !imageUrl);
}

function renderProductDetail(detail) {
  fillProductEditForm(detail);
  const base = detail.library || {};
  const latestText = (detail.text_entries || [])[0] || {};
  const profit = [{ ...base, ...latestText }];
  document.getElementById("detailSnapshots").innerHTML = table(detail.snapshots || [], [
    { key: "source_sheet", label: "来源" },
    { key: "title", label: "标题" },
    { key: "brand", label: "品牌" },
    { key: "price", label: "价格" },
    { key: "monthly_sales", label: "月销量" },
    { key: "small_bsr", label: "小类BSR" },
    { key: "imported_at", label: "时间" },
  ]);
  document.getElementById("detailProfit").innerHTML = buildCostPie(profit[0]) + table(profit, [
    { key: "fulfillment", label: "\u914d\u9001" },
    { key: "seller_count", label: "\u5356\u5bb6\u6570" },
    { key: "price", label: "\u552e\u4ef7" },
    { key: "fba_fees", label: "FBA\u8d39\u7528" },
    { key: "gross_margin", label: "\u5356\u5bb6\u7cbe\u7075\u6bdb\u5229\u7387%" },
    { key: "purchase_cost_est", label: "\u91c7\u8d2d\u6210\u672c\u4f30\u7b97" },
    { key: "packaging_cost_est", label: "\u5305\u88c5\u4f30\u7b97" },
    { key: "first_leg_cost_est", label: "\u5934\u7a0b/\u6d77\u8fd0\u4f30\u7b97" },
    { key: "duty_cost_est", label: "\u5173\u7a0e\u4f30\u7b97" },
    { key: "referral_fee_est", label: "Amazon\u4f63\u91d1\u4f30\u7b97" },
    { key: "ad_cost_est", label: "\u5e7f\u544a\u4f30\u7b97" },
    { key: "true_profit_per_unit_est", label: "\u771f\u5b9e\u5355\u4ef6\u5229\u6da6\u4f30\u7b97" },
    { key: "true_margin_est", label: "\u771f\u5b9e\u5229\u6da6\u7387\u4f30\u7b97%" },
    { key: "true_monthly_profit_est", label: "\u4f30\u7b97\u6708\u5229\u6da6" },
    { key: "package_weight_kg", label: "\u5305\u88c5\u91cd\u91cfkg" },
    { key: "product_weight", label: "\u4ea7\u54c1\u91cd\u91cf" },
    { key: "product_dimensions", label: "\u4ea7\u54c1\u5c3a\u5bf8" },
    { key: "package_weight", label: "\u5305\u88c5\u91cd\u91cf" },
    { key: "package_dimensions", label: "\u5305\u88c5\u5c3a\u5bf8" },
    { key: "launch_date", label: "\u4e0a\u67b6\u65e5\u671f" },
    { key: "days_live", label: "\u4e0a\u67b6\u5929\u6570" },
    { key: "total_keywords", label: "\u5173\u952e\u8bcd\u6570" },
  ]);
  const forecast = detail.forecast || { rows: [] };
  document.getElementById("detailForecastSummary").innerHTML = table([forecast], [
    { key: "history_months", label: "历史月份数" },
    { key: "price", label: "预测价格" },
    { key: "unit_profit", label: "预测单件利润" },
    { key: "total_forecast_units", label: "未来12月销量" },
    { key: "total_forecast_gmv", label: "未来12月GMV" },
    { key: "total_forecast_profit", label: "未来12月利润" },
    { key: "method", label: "模型" },
  ]);
  document.getElementById("detailForecastChart").innerHTML = buildForecastSvg(forecast.rows || []) + table(forecast.rows || [], [
    { key: "period", label: "月份" },
    { key: "forecast_units", label: "预测销量" },
    { key: "forecast_gmv", label: "预测GMV" },
    { key: "forecast_profit", label: "预测利润" },
  ]);
  document.getElementById("detailManual").innerHTML = table(detail.manual || [], [
    { key: "product_name", label: "自定义名称" },
    { key: "modification_lane", label: "改装赛道" },
    { key: "vehicle_fitment", label: "适配车型" },
    { key: "self_score", label: "主观分" },
    { key: "notes", label: "备注" },
    { key: "created_at", label: "时间" },
  ]);
  document.getElementById("detailTextEntries").innerHTML = table(detail.text_entries || [], [
    { key: "title", label: "标题" },
    { key: "brand", label: "品牌" },
    { key: "fulfillment", label: "配送" },
    { key: "price", label: "价格" },
    { key: "monthly_sales", label: "月销量" },
    { key: "monthly_revenue", label: "月销售额" },
    { key: "fba_fees", label: "FBA费用" },
    { key: "gross_margin", label: "毛利率%" },
    { key: "fitment_years", label: "年份" },
    { key: "fitment_models", label: "车型" },
    { key: "replace_part_numbers", label: "替换编号" },
  ]);
  document.getElementById("detailCoreData").innerHTML = table(detail.core_data || [], [
    { key: "source_type", label: "数据源", render: (r) => esc(sourceName(r.source_type)) },
    { key: "monthly_sales", label: "月销量" },
    { key: "monthly_revenue", label: "月销售额" },
    { key: "price", label: "价格" },
    { key: "traffic_keywords", label: "流量词" },
    { key: "created_at", label: "时间" },
  ]);
  document.getElementById("detailSales").innerHTML = table(detail.sales || [], [
    { key: "period", label: "周期" },
    { key: "units", label: "销量" },
    { key: "revenue", label: "销售额" },
    { key: "source_file", label: "来源文件" },
  ]);
  document.getElementById("detailBsr").innerHTML = table(detail.bsr || [], [
    { key: "observed_at", label: "日期" },
    { key: "bsr_automotive", label: "大类BSR" },
    { key: "bsr_subcategory", label: "小类BSR" },
    { key: "source_file", label: "来源文件" },
  ]);
}

async function openProductDetail(asin) {
  const detail = await api(`/api/product/${encodeURIComponent(asin)}`);
  renderProductDetail(detail);
  showTab("productDetail");
}

function filterCandidates(rows, q, field) {
  if (!q) return rows;
  const needle = q.toUpperCase();
  const keys = {
    asin: ["asin"],
    vehicle: ["vehicle_fitment", "fitment_models", "fitment_years"],
    lane: ["modification_lane"],
    brand: ["brand"],
    part: ["replace_part_numbers"],
    all: ["asin", "custom_name", "amazon_title", "brand", "modification_lane", "vehicle_fitment", "fitment_models", "replace_part_numbers", "traffic_keywords"],
  }[field || "all"];
  return rows.filter((row) => keys.some((key) => String(row[key] || "").toUpperCase().includes(needle)));
}

async function searchAnalysis() {
  const q = document.getElementById("analysisQuery").value.trim();
  const field = document.getElementById("analysisFilter").value;
  const data = await api(`/api/search?q=${encodeURIComponent(q)}`);
  const rows = filterCandidates(data.items || [], q, field);
  document.getElementById("analysisCandidates").innerHTML = table(rows, [
    { key: "_pick", label: "选择" },
    { key: "asin", label: "ASIN" },
    { key: "custom_name", label: "自定义名称" },
    { key: "amazon_title", label: "Amazon标题/识别标题" },
    { key: "brand", label: "品牌" },
    { key: "modification_lane", label: "赛道" },
    { key: "vehicle_fitment", label: "车型" },
    { key: "_actions", label: "操作" },
  ]);
  document.getElementById("analysisSelectionSummary").textContent = rows.length ? `找到 ${rows.length} 个候选，勾选后点击“分析选中”。` : "没有找到候选。";
  wireAnalyzeButtons();
}

async function analyzeSelected() {
  const selected = [...document.querySelectorAll(".analysisPick:checked")].map((el) => el.value);
  if (selected.length) return analyzeAsins(selected);
  const q = document.getElementById("analysisQuery").value.trim().toUpperCase();
  const direct = [...q.matchAll(/B0[A-Z0-9]{8}|[A-Z0-9]{10}/g)].map((m) => m[0]);
  if (direct.length) return analyzeAsins(direct);
  alert("请先勾选候选 ASIN，或直接输入一个 ASIN。");
}

async function analyzeAsins(asins) {
  const unique = [...new Set(asins.map((x) => x.trim().toUpperCase()).filter(Boolean))];
  if (!unique.length) return;
  const data = await api(`/api/compare?asins=${encodeURIComponent(unique.join(","))}`);
  renderAnalysisItems(data.items || []);
}

function renderAnalysisItems(items) {
  const rows = items.map((item) => ({ ...(item.score || {}), ...(item.library || {}), asin: item.asin }));
  document.getElementById("analysisSummary").innerHTML = table(rows, [
    { key: "asin", label: "ASIN" },
    { key: "opportunity_score", label: "\u603b\u5206" },
    { key: "title", label: "\u4ea7\u54c1" },
    { key: "monthly_sales", label: "\u6708\u9500\u91cf" },
    { key: "monthly_revenue", label: "\u6708\u9500\u552e\u989d" },
    { key: "price", label: "\u552e\u4ef7" },
    { key: "true_profit_per_unit_est", label: "\u5355\u4ef6\u5229\u6da6\u4f30\u7b97" },
    { key: "true_margin_est", label: "\u771f\u5b9e\u5229\u6da6\u7387%" },
    { key: "small_bsr", label: "\u5c0f\u7c7bBSR" },
  ]);
  const salesSeries = items.map((item) => ({ name: item.asin, rows: item.sales || [] }));
  const bsrSeries = items.map((item) => ({ name: item.asin, rows: item.bsr || [] }));
  document.getElementById("salesTrend").innerHTML = buildSeriesSvg(salesSeries, "period", "units", { label: "\u9500\u91cf" });
  const revenueEl = document.getElementById("revenueTrend");
  if (revenueEl) revenueEl.innerHTML = buildBarSvg(salesSeries, "period", "revenue");
  const profitEl = document.getElementById("analysisProfitModel");
  if (profitEl) {
    profitEl.innerHTML = rows.map((row) => `<div class="analysisProfitItem"><h3>${esc(row.asin)}</h3>${buildCostPie(row)}</div>`).join("");
  }
  document.getElementById("bsrTrend").innerHTML = buildSeriesSvg(bsrSeries, "observed_at", "bsr_display", { bsr: true, label: "BSR" });
  document.getElementById("bsrPriorityTable").innerHTML = table(bsrPriorityRows(items), [
    { key: "asin", label: "ASIN" },
    { key: "best_bsr", label: "\u6700\u4f73BSR" },
    { key: "latest_bsr", label: "\u6700\u65b0BSR" },
    { key: "bsr_score", label: "BSR\u8bc4\u5206" },
    { key: "bsr_priority", label: "\u4f18\u5148\u7ea7\u89e3\u91ca" },
    { key: "volatility", label: "\u6ce2\u52a8\u5e45\u5ea6" },
    { key: "note", label: "\u63d0\u793a" },
  ]);
  document.getElementById("keywordTable").innerHTML = items.length === 1 ? table(items[0].keywords || [], [
    { key: "keyword", label: "\u5173\u952e\u8bcd" },
    { key: "search_volume", label: "\u641c\u7d22\u91cf" },
    { key: "traffic_share", label: "\u6d41\u91cf\u5360\u6bd4" },
  ]) : '<div class="empty">\u591a ASIN \u6a21\u5f0f\u5148\u53e0\u52a0\u5c55\u793a\u9500\u91cf\u3001\u9500\u552e\u989d\u548c BSR\uff0c\u5173\u952e\u8bcd\u540e\u7eed\u5355\u72ec\u505a\u77e9\u9635\u3002</div>';
  document.getElementById("analysisSelectionSummary").textContent = `\u5df2\u52a0\u8f7d ${items.length} \u4e2a ASIN\u3002\u6298\u7ebf/\u67f1\u72b6\u56fe\u5df2\u53e0\u52a0\uff0c\u4e0d\u540c\u989c\u8272\u4ee3\u8868\u4e0d\u540c ASIN\u3002`;
}

function collectScoreWeights() {
  const weights = {};
  document.querySelectorAll(".scoreWeightInput").forEach((input) => {
    weights[input.dataset.key] = Number(input.value || 0);
  });
  return weights;
}

async function refreshScorePreview() {
  const data = await api("/api/score/save-preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ weights: collectScoreWeights() }),
  });
  state.ranking = data.items || [];
  state.score_weights = data.weights || state.score_weights || {};
  renderRanking(state.ranking || [], document.getElementById("rankingMode").value || "opportunity");
  renderScorePreview();
}

function renderScoreControls() {
  const weights = state.score_weights || {};
  const host = document.getElementById("scoreWeights");
  if (!host) return;
  host.innerHTML = Object.keys(scoreWeightLabels).map((key) => {
    const value = weights[key] ?? "";
    return `<label class="scoreWeightRow">
      <span>${esc(scoreWeightLabels[key])}</span>
      <input class="scoreWeightInput" data-key="${esc(key)}" type="number" min="0" max="100" step="1" value="${esc(value)}" />
    </label>`;
  }).join("") + '<button id="btnPreviewScore" type="button">刷新评分预览</button>';
  document.getElementById("btnPreviewScore").addEventListener("click", refreshScorePreview);
  renderScorePreview();
}

function renderScorePreview() {
  const host = document.getElementById("scorePreviewTable");
  if (!host) return;
  host.innerHTML = table((state.ranking || []).slice(0, 30), [
    { key: "opportunity_score", label: "总分" },
    { key: "asin", label: "ASIN" },
    { key: "custom_name", label: "自定义名称" },
    { key: "brand", label: "品牌" },
    { key: "demand_score", label: "销量" },
    { key: "revenue_score", label: "销售额" },
    { key: "bsr_score", label: "BSR" },
    { key: "profit_score", label: "利润" },
    { key: "review_barrier_score", label: "评论壁垒" },
    { key: "seller_competition_score", label: "卖家竞争" },
    { key: "fitment_score", label: "车型适配" },
    { key: "lane_score", label: "赛道" },
    { key: "keyword_score", label: "关键词" },
    { key: "manual_score", label: "人工" },
  ]);
}

function renderScoreHistory() {
  document.getElementById("scoreHistoryTable").innerHTML = table(state.score_history || [], [
    { key: "score_version", label: "版本" },
    { key: "score_date", label: "时间" },
    { key: "rank_no", label: "排名" },
    { key: "asin", label: "ASIN" },
    { key: "opportunity_score", label: "总分" },
    { key: "profit_score", label: "利润分" },
    { key: "seller_competition_score", label: "卖家竞争分" },
    { key: "keyword_score", label: "关键词分" },
    { key: "notes", label: "备注" },
  ]);
}

async function deleteAsin() {
  const asin = document.getElementById("deleteAsinInput").value.trim().toUpperCase();
  if (!asin) return alert("请输入 ASIN。");
  if (!confirm(`这是不可逆操作。确认准备删除 ${asin} 的全部关联数据吗？`)) return;
  const phrase = prompt(`请再次输入：删除 ${asin}`);
  if (phrase !== `删除 ${asin}`) return alert("确认短语不匹配，已取消删除。");
  const data = await api(`/api/asin/${encodeURIComponent(asin)}`, { method: "DELETE" });
  alert(`已删除 ${asin}: ${JSON.stringify(data.deleted)}`);
  await loadDashboard();
}

document.querySelectorAll(".tab").forEach((button) => button.addEventListener("click", () => showTab(button.dataset.tab)));
document.querySelectorAll(".sourceTab").forEach((button) => button.addEventListener("click", () => setCoreSource(button.dataset.source)));
document.getElementById("btnRefresh").addEventListener("click", loadDashboard);
document.getElementById("btnAnalysisSearch").addEventListener("click", searchAnalysis);
document.getElementById("btnAnalyzeSelected").addEventListener("click", analyzeSelected);
document.getElementById("analysisQuery").addEventListener("keydown", (event) => { if (event.key === "Enter") searchAnalysis(); });
document.getElementById("btnDeleteAsin").addEventListener("click", deleteAsin);
document.getElementById("btnLoadCoreData").addEventListener("click", loadCoreData);

document.getElementById("coreDataForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  try {
    const data = await api("/api/core-data", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    document.getElementById("coreDataResult").textContent = data.message || "已保存核心数据。";
    const source = payload.source_type;
    form.reset();
    setCoreSource(source);
    await loadDashboard();
    showTab("core");
  } catch (err) {
    document.getElementById("coreDataResult").textContent = err.message;
  }
});

document.getElementById("btnUpload").addEventListener("click", async () => {
  const input = document.getElementById("fileInput");
  if (!input.files.length) return alert("请先选择文件或截图。");
  const fd = new FormData();
  [...input.files].forEach((file) => fd.append("files", file));
  fd.append("run_import", document.getElementById("runImport").checked ? "true" : "false");
  fd.append("run_ocr_images", document.getElementById("runOcr").checked ? "true" : "false");
  document.getElementById("uploadResult").textContent = "处理中，OCR 可能需要几十秒...";
  try {
    const data = await api("/api/upload", { method: "POST", body: fd });
    document.getElementById("uploadResult").textContent = JSON.stringify(data, null, 2);
    await loadDashboard();
  } catch (err) {
    document.getElementById("uploadResult").textContent = err.message;
  }
});

document.getElementById("btnRebuild").addEventListener("click", async () => {
  document.getElementById("uploadResult").textContent = "正在全量重建历史数据，文件多时会比较慢...";
  try {
    const data = await api("/api/rebuild?run_ocr_images=true", { method: "POST" });
    document.getElementById("uploadResult").textContent = JSON.stringify(data, null, 2);
    await loadDashboard();
  } catch (err) {
    document.getElementById("uploadResult").textContent = err.message;
  }
});

document.getElementById("btnProcessCacheFast").addEventListener("click", async () => {
  document.getElementById("uploadResult").textContent = "正在处理缓存 Excel/CSV，不重跑历史数据...";
  try {
    const data = await api("/api/cache/process?run_import=true&run_ocr_images=false", { method: "POST" });
    document.getElementById("uploadResult").textContent = JSON.stringify(data, null, 2);
    await loadDashboard();
  } catch (err) {
    document.getElementById("uploadResult").textContent = err.message;
  }
});

document.getElementById("btnProcessCacheOcr").addEventListener("click", async () => {
  document.getElementById("uploadResult").textContent = "正在 OCR 处理缓存截图，只处理 cache_inbox 内的新截图...";
  try {
    const data = await api("/api/cache/process?run_import=true&run_ocr_images=true", { method: "POST" });
    document.getElementById("uploadResult").textContent = JSON.stringify(data, null, 2);
    await loadDashboard();
  } catch (err) {
    document.getElementById("uploadResult").textContent = err.message;
  }
});

document.getElementById("btnLoadRanking").addEventListener("click", async () => {
  const mode = document.getElementById("rankingMode").value;
  const data = await api(`/api/rankings/${encodeURIComponent(mode)}`);
  renderRanking(data.items || [], mode);
});

document.getElementById("btnSaveScore").addEventListener("click", async () => {
  const payload = {
    version: document.getElementById("scoreVersion").value.trim(),
    notes: document.getElementById("scoreNotes").value.trim(),
    weights: collectScoreWeights(),
  };
  const data = await api("/api/score/save", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  document.getElementById("scoreResult").textContent = JSON.stringify(data, null, 2);
  await loadDashboard();
});


document.getElementById("btnBackToLibrary").addEventListener("click", () => showTab("manual"));
document.getElementById("btnFetchAmazon").addEventListener("click", async () => {
  const asin = document.querySelector('#productEditForm [name="asin"]').value.trim().toUpperCase();
  if (!asin) return alert("请先进入一个 ASIN 详情。");
  document.getElementById("productEditResult").textContent = "正在获取 Amazon US 基础信息...";
  try {
    const data = await api("/api/amazon-url", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ asin }) });
    document.getElementById("productEditResult").textContent = data.warning || "已更新 Amazon 基础信息。";
    await loadDashboard();
    await openProductDetail(asin);
  } catch (err) {
    document.getElementById("productEditResult").textContent = err.message;
  }
});

document.getElementById("productEditForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  const asin = (payload.asin || "").trim().toUpperCase();
  if (!asin) return alert("ASIN 不能为空。");
  try {
    const data = await api(`/api/product/${encodeURIComponent(asin)}/edit`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    document.getElementById("productEditResult").textContent = "已保存修正。";
    await loadDashboard();
    await openProductDetail(asin);
  } catch (err) {
    document.getElementById("productEditResult").textContent = err.message;
  }
});

document.getElementById("amazonUrlForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  document.getElementById("amazonUrlResult").textContent = "正在保存网址并尝试读取公开字段...";
  try {
    const data = await api("/api/amazon-url", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    document.getElementById("amazonUrlResult").textContent = JSON.stringify(data, null, 2);
    form.reset();
    await loadDashboard();
  } catch (err) {
    document.getElementById("amazonUrlResult").textContent = err.message;
  }
});

document.getElementById("manualForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  try {
    const result = await api("/api/manual", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    document.getElementById("manualResult").textContent = result.message || "已保存。";
    form.reset();
    await loadDashboard();
    showTab("manual");
  } catch (err) {
    document.getElementById("manualResult").textContent = err.message;
  }
});

document.getElementById("textEntryForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  try {
    const data = await api("/api/text-entry", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    document.getElementById("textEntryResult").textContent = JSON.stringify(data.parsed, null, 2);
    form.reset();
    await loadDashboard();
    showTab("upload");
  } catch (err) {
    document.getElementById("textEntryResult").textContent = err.message;
  }
});

document.getElementById("btnExport").addEventListener("click", async () => {
  const data = await api("/api/export/build", { method: "POST" });
  alert(`已导出主控表：${data.file_name}\n\n保存位置：${data.path}`);
  await loadDashboard();
});

const backupButton = document.getElementById("btnBackup");
if (backupButton) {
  backupButton.addEventListener("click", async () => {
    const includeUploads = confirm("高级 ZIP 备份默认只包含 SQLite、Excel 导出和文档。\n\n点击“确定”包含 uploads 原始文件；点击“取消”生成轻量 ZIP。");
    const data = await api("/api/backup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ include_uploads: includeUploads }),
    });
    alert(`已生成高级 ZIP 备份：${data.file_name}\n\n保存位置：${data.path}`);
    await loadDashboard();
  });
}

setCoreSource("competitor_lookup");
loadDashboard().catch((err) => {
  document.getElementById("status").textContent = `连接失败：${err.message}`;
});
