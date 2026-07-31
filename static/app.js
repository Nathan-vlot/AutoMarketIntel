const state = {
  ranking: [],
  product_library: [],
  files: [],
  ocr: [],
  text_entries: [],
  core_data: [],
  score_history: [],
  score_weights: {},
  score_standards: [],
  score_samples: [],
  score_ranking: [],
  selected_score_version: "V1.0",
  categories: [],
  vehicle_library: [],
  vehicles: [],
  platform_library: [],
  platforms: [],
  current_category: null,
  current_product_detail: null,
  detail_return_target: null,
};
let selectedVehicleMake = "";
let selectedVehicleKey = "";
let selectedPlatformKey = "";
let pendingFitmentVehicleIds = new Set();
let vehicleBrowserCategory = "全部";
let vehicleBrowserMake = "";
let fitmentBrowserCategory = "全部";
let fitmentBrowserMake = "";
let fitmentCascadeVehicleId = "";
let platformVehicleQuickRows = [{ year_range: "", brand: "Chevrolet", model: "" }];
let platformUrlRows = [{ url: "", label: "", notes: "" }];

const colors = ["#2563eb", "#f97316", "#16a34a", "#9333ea", "#dc2626", "#0891b2", "#ca8a04", "#be123c"];
const categoryImageRefreshes = new Set();
document.title = "改装产品选品工作台";
const brandEl = document.querySelector(".brand");
if (brandEl) brandEl.textContent = "改装选品";
const scoreWeightLabels = {
  demand: "市场需求（月销量）",
  revenue: "销售额空间",
  bsr: "BSR",
  profit: "价格/利润空间",
  review_barrier: "评论壁垒",
  seller_competition: "卖家竞争",
  keyword: "关键词需求",
};
const amazonScoreKeys = ["demand", "revenue", "bsr", "profit", "review_barrier", "seller_competition", "keyword"];
const scoreZh = {
  "Amazon Opportunity Score": "Amazon Opportunity Score",
  V1_0_PURPOSE: "用于判断改装细分品类在亚马逊上的数据机会，尽量自动计算。",
  V1_0_STRATEGY_NOTE: "Modification Strategy Score 用于判断改装战略机会，车型库、平台库、发动机库作为核心支撑资产，后续人工判断，不参与 Amazon 自动分。",
  V1_0_PENDING: "V1.0先建立一级维度和样品记录入口；具体阈值后续样本量增加后校准。",
  V1_0_PURPOSE: "用于判断改装细分品类在亚马逊上的数据机会，尽量自动计算。",
  V1_0_STRATEGY_NOTE: "Modification Strategy Score 用于判断改装战略机会，车型库、平台库、发动机库作为核心支撑资产，后续人工判断，不参与 Amazon 自动分。",
  demand_strength_score: "市场需求",
  revenue_potential_score: "销售额空间",
  category_entry_opportunity_score: "改装细分品类进入机会",
  competition_entry_score: "竞争进入难度",
  monthly_sales_score: "月销量表现",
  bsr_stability_score: "BSR 稳定性",
  sales_trend_score: "销量趋势",
  keyword_demand_score: "关键词需求",
  keyword_search_volume_score: "核心关键词搜索量",
  avg_revenue_per_valid_asin_score: "有效ASIN平均月销售额",
  median_revenue_per_valid_asin_score: "有效ASIN月销售额中位数",
  top5_revenue_performance_score: "Top5销售额表现",
  price_value_score: "客单价价值分",
  low_review_high_revenue_score: "低评论高销售机会点",
  new_listing_sales_score: "新品出单能力",
  asin_cr4_revenue_score: "CR4头部商品集中度",
  rating_health_score: "商品评分",
  ad_competition_score: "广告竞争强度",
  monthly_sales_performance: "月销量表现",
  bsr_stability: "BSR 稳定性",
  sales_trend: "销量趋势",
  keyword_demand: "关键词需求",
  core_keyword_search_volume: "核心关键词搜索量",
  keyword_richness: "关键词丰富度",
  keyword_precision: "关键词精准度",
  demand: "市场需求/月销量相对分",
  revenue: "销售额空间相对分",
  bsr: "BSR相对分",
  profit: "价格/利润空间",
  review_barrier: "评论壁垒",
  seller_competition: "卖家竞争",
  keyword: "关键词需求",
  active_baseline: "当前基准版本",
  legacy_reference: "历史参考版本",
  monthly_sales_gte_1000: ">= 1,000 件/月",
  monthly_sales_700_999: "700 - 999 件/月",
  monthly_sales_500_699: "500 - 699 件/月",
  monthly_sales_300_499: "300 - 499 件/月",
  monthly_sales_200_299: "200 - 299 件/月",
  monthly_sales_100_199: "100 - 199 件/月",
  monthly_sales_50_99: "50 - 99 件/月",
  monthly_sales_20_49: "20 - 49 件/月",
  monthly_sales_10_19: "10 - 19 件/月",
  monthly_sales_lt_10: "< 10 件/月",
  bsr_90d_stable_or_improving: "近90天BSR稳定/改善",
  bsr_90d_stable_growth_minor_fluctuation: "近90天稳定增长，少数波动",
  bsr_90d_continuous_large_fluctuation: "近90天连续，波动较大",
  bsr_recorded_but_gaps_or_volatility: "BSR有记录，但断档/波动",
  short_term_bsr_spike_then_decline: "短期BSR冲高回落",
  no_valid_bsr_data: "无有效BSR数据",
  quarterly_sales_clear_growth: "季度销量明显增长",
  quarterly_sales_stable_slight_growth: "季度销量稳定小幅增长",
  quarterly_sales_basically_stable: "季度销量基本稳定",
  monthly_sales_visible_quarterly_insufficient: "月销明显，季度销量不足",
  sales_significant_volatility: "销量波动明显",
  quarterly_sales_declining: "季度销量下滑",
  no_sales_trend_data: "无销量趋势数据",
  sales_90d_clear_growth: "近90天销量明显增长",
  sales_90d_stable_slight_growth: "近90天销量稳定小幅增长",
  sales_90d_basically_stable: "近90天销量基本稳定",
  sales_30d_visible_90d_insufficient: "近30天月销表现明显，但90天数据不足",
  sales_90d_obvious_volatility_no_direction: "近90天销量波动明显，无明确方向",
  sales_90d_declining: "近90天销量下滑",
  bsr_90d_continuous_stable_and_improving: "近90天 BSR 持续稳定，且整体改善",
  bsr_90d_mostly_continuous_stable_minor_fluctuation: "近90天 BSR 基本连续，整体稳定，少数正常波动",
  bsr_recorded_many_gaps_or_obvious_volatility: "有 BSR 记录，但断档较多或波动明显",
  keyword_volume_high_or_mid_high: "搜索量高/中高，有明确市场需求",
  keyword_volume_average_stable: "搜索量一般，但有稳定搜索",
  keyword_volume_low_or_unclear: "搜索量低或无明显搜索量",
  more_than_3_effective_related_keywords: "3个以上有效相关关键词",
  few_keywords_or_single_keyword_dependency: "相关关键词少，或依赖单一关键词",
  effective_sample_ratio_gte_70: "有效样本比例 >= 70%",
  effective_sample_ratio_below_standard: "有效样本比例不达标",
  keyword_precision_gte_70: "关键词精准度 ≥70%",
  keyword_precision_50_69: "关键词精准度 50%-69%",
  keyword_precision_lt_50: "关键词精准度 <50%",
  avg_revenue_gte_100000: "≥100000 USD/月",
  avg_revenue_80000_99999: "80000-99999 USD/月",
  avg_revenue_50000_79999: "50000-79999 USD/月",
  avg_revenue_30000_49999: "30000-49999 USD/月",
  avg_revenue_20000_29999: "20000-29999 USD/月",
  avg_revenue_15000_19999: "15000-19999 USD/月",
  avg_revenue_8000_14999: "8000-14999 USD/月",
  avg_revenue_4000_7999: "4000-7999 USD/月",
  avg_revenue_1500_3999: "1500-3999 USD/月",
  avg_revenue_lt_1500: "<1500 USD/月",
  median_revenue_gte_50000: "≥50000 USD/月",
  median_revenue_30000_49999: "30000-49999 USD/月",
  median_revenue_15000_29999: "15000-29999 USD/月",
  median_revenue_8000_14999: "8000-14999 USD/月",
  median_revenue_4000_7999: "4000-7999 USD/月",
  median_revenue_1500_3999: "1500-3999 USD/月",
  median_revenue_lt_1500: "<1500 USD/月",
  top5_at_least_3_skus_revenue_gte_50000: "Top5 中 ≥3 个 SKU 月销售额 ≥50000",
  top5_at_least_2_skus_revenue_gte_40000: "Top5 中 ≥2 个 SKU 月销售额 ≥40000",
  top5_at_least_3_skus_revenue_gte_30000: "Top5 中 ≥3 个 SKU 月销售额 ≥30000",
  top5_at_least_2_skus_revenue_gte_20000: "Top5 中 ≥2 个 SKU 月销售额 ≥20000",
  top5_at_least_2_skus_revenue_gte_10000: "Top5 中 ≥2 个 SKU 月销售额 ≥10000",
  top5_less_than_2_skus_revenue_gte_10000: "Top5 中不足 2 个 SKU ≥10000",
  median_price_gte_150: "售价中位数 ≥150",
  median_price_80_149: "售价中位数 80-149",
  median_price_40_79: "售价中位数 40-79",
  median_price_lt_40: "售价中位数 <40",
  low_review_count_gte_3_revenue_gte_20000: "≥3 个低评论 ASIN，且月销售额 ≥20000",
  low_review_count_gte_2_revenue_gte_20000: "≥2 个低评论 ASIN，且月销售额 ≥20000",
  low_review_count_gte_2_revenue_gte_10000: "≥2 个低评论 ASIN，且月销售额 ≥10000",
  low_review_count_1_revenue_gte_10000: "1 个低评论 ASIN，且月销售额 ≥10000",
  low_review_has_sales_revenue_lt_10000: "有低评论 ASIN 出单，但月销售额 <10000",
  no_low_review_high_revenue_asin: "无低评论高销售 ASIN",
  new_listing_count_gte_3_revenue_gte_20000: "≥3 个新品 ASIN，且月销售额 ≥20000",
  new_listing_count_gte_2_revenue_gte_20000: "≥2 个新品 ASIN，且月销售额 ≥20000",
  new_listing_count_gte_2_revenue_gte_10000: "≥2 个新品 ASIN，且月销售额 ≥10000",
  new_listing_count_1_revenue_gte_10000: "1 个新品 ASIN，且月销售额 ≥10000",
  new_listing_with_sales_but_weak: "24个月内新品有出单，但销售额较弱",
  new_listing_no_sales_or_missing_listing_age: "新品基本卖不动 / 无法识别新品数据",
  asin_cr4_20_40_low_concentration_competitive: "20% ≤ CR4 < 40%：低集中竞争型",
  asin_cr4_lt_20_fragmented_competitive: "CR4 < 20%：分散竞争型",
  asin_cr4_40_70_low_concentration_oligopoly: "40% ≤ CR4 < 70%：低集中寡占",
  asin_cr4_gte_70_high_concentration_oligopoly: "CR4 ≥ 70%：高集中寡占",
  amazon_rating_gte_3_8_score_equals_rating: "Amazon Rating ≥3.8：直接按评分计分",
  amazon_rating_lt_3_8: "Amazon Rating <3.8：0分",
  acos_lt_10: "ACOS <10%",
  acos_10_20: "ACOS 10%-20%",
  acos_20_35: "ACOS 20%-35%",
  acos_35_50: "ACOS 35%-50%",
  acos_gt_50: "ACOS >50%",
  no_ad_data: "暂无广告数据，默认5/10，并标记广告数据待补",
  "Is demand sustained rather than a short-term ranking spike?": "需求是不是长期存在，而不是短期冲榜？",
  "Are sales growing, stable, or declining?": "销量是增长、稳定，还是下滑？",
  "effective_sample_count / original_sample_count": "有效样本数 / 原始样本数",
};

function scoreDisplay(value, fallback = "") {
  const key = String(value || "");
  return scoreZh[key] || fallback || key;
}

function formulaDisplay(value = "") {
  const text = String(value || "");
  if (!text) return "";
  if (text.includes("Monthly sales performance")) return "月销量表现、BSR稳定性、销量趋势、关键词需求合计。";
  if (text.includes("V1.0 establishes")) return scoreZh.V1_0_PENDING;
  if (text.includes("current sample pool")) return "旧版按当前样本池做相对归一化，样本池变化会影响分数；不作为V1.0市场标准。";
  return scoreDisplay(text);
}

async function api(url, options = {}) {
  const res = await fetch(url, options);
  if (!res.ok) {
    let detail = await res.text();
    try { detail = JSON.parse(detail).detail || detail; } catch {}
    if (res.status === 401) showAuthOverlay(detail || "请先输入访问密码");
    throw new Error(detail || `HTTP ${res.status}`);
  }
  const type = res.headers.get("content-type") || "";
  return type.includes("application/json") ? res.json() : res.blob();
}

function showAuthOverlay(message = "") {
  const overlay = document.getElementById("authOverlay");
  const input = document.getElementById("authPassword");
  const result = document.getElementById("authResult");
  if (!overlay) return;
  overlay.classList.remove("hidden");
  if (result) result.textContent = message;
  setTimeout(() => input?.focus(), 0);
}

function hideAuthOverlay() {
  const overlay = document.getElementById("authOverlay");
  const result = document.getElementById("authResult");
  const input = document.getElementById("authPassword");
  overlay?.classList.add("hidden");
  if (result) result.textContent = "";
  if (input) input.value = "";
}

async function initializeAuthenticatedApp() {
  const res = await fetch("/api/auth/status");
  const data = await res.json();
  if (!data.authenticated) {
    document.getElementById("status").textContent = "请输入访问密码后进入后台";
    showAuthOverlay();
    return;
  }
  hideAuthOverlay();
  await loadDashboard();
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function filenameFromDisposition(disposition, fallback) {
  const text = String(disposition || "");
  const match = text.match(/filename="?([^"]+)"?/i);
  return match ? match[1] : fallback;
}

async function saveBlobWithPicker(blob, filename) {
  if (window.showSaveFilePicker) {
    const handle = await window.showSaveFilePicker({
      suggestedName: filename,
      types: [{
        description: "SQLite database backup",
        accept: { "application/vnd.sqlite3": [".sqlite"] },
      }],
    });
    const writable = await handle.createWritable();
    await writable.write(blob);
    await writable.close();
    return { picked: true, filename };
  }
  downloadBlob(blob, filename);
  return { picked: false, filename };
}

function esc(value) {
  const text = value === null || value === undefined ? "" : String(value);
  return text.replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}

function amazonAsinLink(row) {
  const asin = String(row?.asin || "").trim().toUpperCase();
  if (!asin) return "";
  const libraryRow = (state.product_library || []).find((item) => String(item?.asin || "").trim().toUpperCase() === asin) || {};
  const displayRow = { ...libraryRow, ...(row || {}) };
  const tags = [
    ...((displayRow.vehicle_fitment_tags || []).map((tag) => ({ ...tag, type: "vehicle", typeLabel: "车型" }))),
    ...((displayRow.platform_fitment_tags || []).map((tag) => ({ ...tag, type: "platform", typeLabel: "平台" }))),
  ].filter((tag) => String(tag?.label || "").trim());
  const visibleTags = tags.slice(0, 3);
  const allTagTitle = tags.map((tag) => `${tag.typeLabel}：${tag.full_label || tag.label}`).join("\n");
  const tagsHtml = tags.length ? `<div class="asinSubtags" title="${esc(allTagTitle)}">${visibleTags.map((tag) => (
    `<span class="asinFitmentTag ${esc(tag.type)}" title="${esc(`${tag.typeLabel}：${tag.full_label || tag.label}`)}">${esc(tag.label)}</span>`
  )).join("")}${tags.length > visibleTags.length ? `<span class="asinFitmentTag more" title="${esc(allTagTitle)}">+${tags.length - visibleTags.length}</span>` : ""}</div>` : "";
  return `<div class="asinWithThumb">${imageThumb(displayRow.image_url, asin)}${amazonCodeLink(asin)}<button type="button" class="miniRefreshBtn" data-action="refresh-asin-metadata" data-asin="${esc(asin)}" title="手动刷新商品图片和简介">↻ 图片/简介</button>${tagsHtml}</div>`;
}

function amazonCodeLink(value) {
  const asin = String(value || "").trim().toUpperCase();
  if (!asin) return "";
  const url = `https://www.amazon.com/dp/${encodeURIComponent(asin)}`;
  return `<a class="asinAmazonLink" href="${url}" target="_blank" rel="noopener noreferrer" title="在新标签页打开 Amazon 商品页">${esc(asin)} ↗</a>`;
}

function fmt(value) {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "number") return Number.isInteger(value) ? value.toLocaleString() : value.toLocaleString(undefined, { maximumFractionDigits: 1 });
  return String(value);
}

function fmtPercent2(value) {
  const n = Number(value);
  return Number.isFinite(n) ? `${n.toFixed(2)}%` : "";
}

function fmtRatioPercent2(value) {
  const ratio = Number(value);
  if (!Number.isFinite(ratio)) return "";
  const percent = ratio * 100;
  if (ratio > 0 && percent < 0.01) return "<0.01%";
  return `${percent.toFixed(2)}%`;
}

function fmtCr4Value(value, sampleCount) {
  if (value != null && value !== "") return fmtPercent2(value);
  const count = Number(sampleCount || 0);
  return count > 0 && count < 10 ? "样本<10不算" : "";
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

function groupRows(rows, keyFn) {
  const grouped = new Map();
  (rows || []).forEach((row) => {
    const key = keyFn(row) || "未归类";
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(row);
  });
  return [...grouped.entries()].sort((a, b) => a[0].localeCompare(b[0]));
}

function productCategoryGroupName(row) {
  const summary = String(row.category_summary || "").split("|")[0]?.trim();
  if (summary) return summary.replace(/\(.+?\)$/, "").trim() || summary;
  return String(row.category_path || "").trim() || "未归类 / 待补品类";
}

function productPlatformGroupName(row) {
  const platformSummary = String(row.platform_summary || "").split("|")[0]?.trim();
  return platformSummary || "";
}

function renderProductGroups(title, groups, productColumns, openLimit = 4) {
  if (!groups.length) return "";
  return `
    <section class="productLibrarySection">
      <h3>${esc(title)}</h3>
      ${groups.map(([name, items], index) => `
        <details class="asinGroup" ${index < openLimit ? "open" : ""}>
          <summary>
            <strong>${esc(name)}</strong>
            <span>${esc(items.length)} 个 ASIN</span>
          </summary>
          ${table(items, productColumns)}
        </details>
      `).join("")}
    </section>
  `;
}

function chartCard(title, body) {
  return `<div class="chartCard"><h3>${esc(title)}</h3>${body}</div>`;
}

function chartValue(value) {
  const n = Number(value);
  return Number.isFinite(n) ? n : 0;
}

function shortLabel(value, limit = 12) {
  const text = String(value || "");
  return text.length > limit ? `${text.slice(0, limit - 1)}...` : text;
}

function clippedText(value, limit = 72) {
  const text = String(value || "").trim();
  if (!text) return "";
  const label = text.length > limit ? `${text.slice(0, limit - 1)}...` : text;
  return `<span class="clippedText" title="${esc(text)}">${esc(label)}</span>`;
}

function multiLineClip(value, lines = 4) {
  const text = String(value || "").trim();
  if (!text) return "";
  return `<span class="multiLineClip" style="-webkit-line-clamp:${Number(lines) || 4}" title="${esc(text)}">${esc(text)}</span>`;
}

function imageThumb(url, alt = "") {
  const src = String(url || "").trim();
  if (!src) return '<span class="imageThumb emptyThumb"></span>';
  return `<img class="imageThumb" data-hover-preview="1" src="${esc(src)}" alt="${esc(alt)}" loading="lazy" referrerpolicy="no-referrer" />`;
}

function wireImageHoverPreview() {
  let preview = null;
  const selector = "img[data-hover-preview], img.imageThumb, img.productThumb, img.vehicleThumb, .asinWithThumb img";
  const move = (event) => {
    if (!preview) return;
    const margin = 18;
    const width = preview.offsetWidth || 260;
    const height = preview.offsetHeight || 260;
    let left = event.clientX + margin;
    let top = event.clientY + margin;
    if (left + width > window.innerWidth - 12) left = event.clientX - width - margin;
    if (top + height > window.innerHeight - 12) top = window.innerHeight - height - 12;
    preview.style.left = `${Math.max(12, left)}px`;
    preview.style.top = `${Math.max(12, top)}px`;
  };
  document.addEventListener("mouseover", (event) => {
    const img = event.target?.closest?.(selector);
    if (!img || !img.src) return;
    preview?.remove();
    preview = document.createElement("div");
    preview.className = "imageHoverPreview";
    preview.innerHTML = `<img src="${esc(img.src)}" alt="${esc(img.alt || "preview")}" />`;
    document.body.appendChild(preview);
    move(event);
  });
  document.addEventListener("mousemove", move);
  document.addEventListener("mouseout", (event) => {
    const img = event.target?.closest?.(selector);
    if (!img) return;
    preview?.remove();
    preview = null;
  });
}

function sampleQualityBadge(row) {
  const status = row.sample_quality_status || "";
  const cls = status === "\u7591\u4f3c\u9519\u7c7b" ? "bad" : status === "\u9700\u4eba\u5de5\u590d\u6838" ? "warn" : "ok";
  return `<span class="sampleBadge ${cls}" title="${esc(row.sample_quality_reason || "")}">${esc(status || "\u672a\u5224\u65ad")}</span>`;
}

function evidenceSourceName(type) {
  return {
    competitor_lookup: "竞品分析",
    asin_detail: "ASIN详情",
    keepa_info: "Keepa历史",
    traffic_keyword: "\u6d41\u91cf\u8bcd\u53cd\u67e5",
  }[type] || type;
}

function lineChart(rows, xKey, series) {
  const data = rows || [];
  if (!data.length) return '<div class="empty">暂无趋势数据</div>';
  const width = 820;
  const height = 280;
  const pad = { left: 58, right: 20, top: 24, bottom: 48 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const allValues = [];
  series.forEach((s) => data.forEach((row) => allValues.push(chartValue(row[s.key]))));
  const max = Math.max(...allValues, 1);
  const min = Math.min(...allValues, 0);
  const range = max - min || 1;
  const x = (i) => pad.left + (data.length === 1 ? innerW / 2 : (i * innerW) / (data.length - 1));
  const y = (value) => pad.top + innerH - ((chartValue(value) - min) / range) * innerH;
  const grid = [0, 0.25, 0.5, 0.75, 1].map((t) => {
    const gy = pad.top + innerH * t;
    const label = max - range * t;
    return `<line x1="${pad.left}" y1="${gy}" x2="${width - pad.right}" y2="${gy}" class="chartGridLine" /><text x="8" y="${gy + 4}" class="chartAxis">${fmt(Math.round(label))}</text>`;
  }).join("");
  const lines = series.map((s) => {
    const points = data.map((row, i) => `${x(i)},${y(row[s.key])}`).join(" ");
    const dots = data.map((row, i) => `<circle cx="${x(i)}" cy="${y(row[s.key])}" r="3" fill="${s.color}" />`).join("");
    return `<polyline points="${points}" fill="none" stroke="${s.color}" stroke-width="2.5" />${dots}`;
  }).join("");
  const step = Math.max(1, Math.ceil(data.length / 8));
  const labels = data.map((row, i) => i % step ? "" : `<text x="${x(i)}" y="${height - 18}" class="chartAxis" text-anchor="middle">${esc(shortLabel(row[xKey]))}</text>`).join("");
  const legend = series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.label)}</span>`).join("");
  return `<div class="chartLegend">${legend}</div><svg class="chartSvg" viewBox="0 0 ${width} ${height}" role="img">${grid}${lines}${labels}</svg>`;
}

function barChart(rows, labelKey, valueKey, options = {}) {
  const data = (rows || []).slice(0, options.limit || 12);
  if (!data.length) return '<div class="empty">暂无图表数据</div>';
  const width = 820;
  const height = 300;
  const pad = { left: 52, right: 20, top: 24, bottom: 72 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const max = Math.max(...data.map((row) => chartValue(row[valueKey])), 1);
  const gap = 8;
  const barW = Math.max(12, (innerW - gap * (data.length - 1)) / data.length);
  const bars = data.map((row, i) => {
    const value = chartValue(row[valueKey]);
    const h = (value / max) * innerH;
    const x = pad.left + i * (barW + gap);
    const y = pad.top + innerH - h;
    const valueLabel = options.percent ? fmtRatioPercent2(value) : fmt(Math.round(value));
    return `<rect x="${x}" y="${y}" width="${barW}" height="${h}" rx="3" class="chartBar" />
      <text x="${x + barW / 2}" y="${Math.max(12, y - 6)}" class="chartAxis" text-anchor="middle">${esc(valueLabel)}</text>
      <text x="${x + barW / 2}" y="${height - 42}" class="chartAxis" text-anchor="end" transform="rotate(-38 ${x + barW / 2} ${height - 42})">${esc(shortLabel(row[labelKey]))}</text>`;
  }).join("");
  return `<svg class="chartSvg" viewBox="0 0 ${width} ${height}" role="img">
    <line x1="${pad.left}" y1="${pad.top + innerH}" x2="${width - pad.right}" y2="${pad.top + innerH}" class="chartGridLine" />
    ${bars}
  </svg>`;
}

function groupSum(rows, keyFn, valueFn) {
  const map = new Map();
  (rows || []).forEach((row) => {
    const key = keyFn(row) || "\u672a\u5206\u7c7b";
    const value = Number(valueFn(row) || 0);
    const item = map.get(key) || { name: key, value: 0, count: 0 };
    item.value += Number.isFinite(value) ? value : 0;
    item.count += 1;
    map.set(key, item);
  });
  return [...map.values()].sort((a, b) => b.value - a.value);
}

function shareRows(rows, limit = 8) {
  const data = (rows || []).filter((row) => Number(row.value || 0) > 0);
  const total = data.reduce((sum, row) => sum + Number(row.value || 0), 0);
  const top = data.slice(0, limit);
  const restRows = data.slice(limit);
  const rest = restRows.reduce((sum, row) => sum + Number(row.value || 0), 0);
  const finalRows = rest > 0 ? [...top, { name: `其他 ${restRows.length} 类`, value: rest, count: restRows.length }] : top;
  return finalRows.map((row) => ({
    ...row,
    share: total ? Number(row.value || 0) / total : 0,
    value_label: fmt(Math.round(Number(row.value || 0))),
  }));
}

function compactPieChart(rows, options = {}) {
  const limit = options.limit || 6;
  const sourceRows = (rows || []).filter((row) => Number(row.value || 0) > 0);
  const sourceCount = sourceRows.length;
  const hiddenCount = Math.max(sourceCount - limit, 0);
  const data = shareRows(sourceRows, limit);
  const total = data.reduce((sum, row) => sum + Number(row.value || 0), 0);
  if (!data.length || !total) return '<div class="empty compactEmpty">暂无占比数据</div>';
  let angle = -Math.PI / 2;
  const valueText = (value) => `${options.money ? "$" : ""}${fmt(Math.round(Number(value || 0)))}`;
  const slices = data.map((row, i) => {
    const next = angle + Math.PI * 2 * row.share;
    const mid = (angle + next) / 2;
    const labelX = 64 + 42 * Math.cos(mid);
    const labelY = 64 + 42 * Math.sin(mid);
    const percentLabel = row.share >= 0.14
      ? `<text x="${labelX}" y="${labelY + 3}" text-anchor="middle" class="miniPiePercent">${fmt(row.share * 100)}%</text>`
      : "";
    const slice = `<path d="${pieSlicePath(64, 64, 54, angle, next)}" fill="${colors[i % colors.length]}"><title>${esc(row.name)} ${fmt(row.share * 100)}% · ${esc(valueText(row.value))}</title></path>${percentLabel}`;
    angle = next;
    return slice;
  }).join("");
  const legend = data.map((row, i) => `
    <div class="miniPieLegendItem" title="${esc(row.name)}">
      <i style="background:${colors[i % colors.length]}"></i>
      <span>${esc(shortLabel(row.name, 14))}</span>
      <strong>${esc(valueText(row.value))}</strong>
    </div>
  `).join("");
  const scopeLabel = hiddenCount
    ? `显示 Top ${limit} + 其他 ${hiddenCount} 类`
    : `显示全部 ${sourceCount} 类`;
  return `<div class="compactPieChart">
    <div class="compactTotal"><span>${esc(valueText(total))}</span><label>${esc(options.unit || "合计")}</label><small class="compactScope">${esc(scopeLabel)}</small></div>
    <div class="miniPieBody">
      <svg class="miniPieSvg" viewBox="0 0 128 128" role="img" aria-label="共 ${esc(sourceCount)} 类，${esc(scopeLabel)}">${slices}<circle cx="64" cy="64" r="30" fill="white" /><text x="64" y="61" text-anchor="middle" class="miniPieCenter">${sourceCount}</text><text x="64" y="76" text-anchor="middle" class="axisLabel">类</text></svg>
      <div class="miniPieLegend">${legend}</div>
    </div>
  </div>`;
}

function normalizeLane(row) {
  return row.modification_lane || row.category_summary || row.category_path || "\u672a\u5f52\u7c7b";
}

function opportunityScoreBucket(row) {
  const score = Number(row.opportunity_score || 0);
  if (score >= 80) return "80+ High";
  if (score >= 60) return "60-79 Review";
  if (score >= 45) return "45-59 Watch";
  return "Below 45";
}

function averageRevenuePerSample(row) {
  const revenue = Number(row.monthly_revenue || 0);
  const sampleSize = Number(row.product_count || row.related_asin_count || 0);
  if (!revenue || !sampleSize) return 0;
  return revenue / sampleSize;
}

function renderOverviewDashboard() {
  const host = document.getElementById("overviewDashboard");
  if (!host) return;
  const categories = state.categories || [];
  const products = state.product_library || [];
  const normalizedOpportunityRevenue = groupSum(categories, (row) => row.category_name || row.category_name_en, averageRevenuePerSample);
  const productRevenueByAmazonCategory = groupSum(products, (row) => row.category_path, (row) => row.monthly_revenue);
  const productRevenueByLane = groupSum(products, normalizeLane, (row) => row.monthly_revenue);
  const actionRows = groupSum(categories, (row) => row.status || "Unknown", () => 1);
  const brandRows = groupSum(products, (row) => row.brand || "Unknown", (row) => row.monthly_revenue);
  const reportScopeRows = categories.map((row) => ({
    category_name: row.category_name || row.category_name_en,
    analysis_period: row.analysis_period,
    product_count: row.product_count,
    avg_revenue_sample: averageRevenuePerSample(row),
    opportunity_score: row.opportunity_score,
    related_asin_count: row.related_asin_count,
  })).slice(0, 8);
  const topAsins = [...products]
    .sort((a, b) => Number(b.monthly_revenue || 0) - Number(a.monthly_revenue || 0))
    .slice(0, 8)
    .map((row) => ({
      asin: row.asin,
      title: row.amazon_title || row.custom_name,
      brand: row.brand,
      monthly_revenue: row.monthly_revenue,
      monthly_sales: row.monthly_sales,
      category_path: row.category_path,
      _detail: row.asin,
    }));

  host.innerHTML = `
    <div class="dashboardGrid">
      ${chartCard("Opportunity GMV", compactPieChart(normalizedOpportunityRevenue, { unit: "GMV", limit: 6, money: true }))}
      ${chartCard("Amazon Category GMV", compactPieChart(productRevenueByAmazonCategory, { unit: "GMV", limit: 6, money: true }))}
      ${chartCard("Modification Lane GMV", compactPieChart(productRevenueByLane, { unit: "GMV", limit: 6, money: true }))}
      ${chartCard("Status Distribution", compactPieChart(actionRows, { unit: "Count", limit: 6 }))}
      ${chartCard("Brand GMV Top", compactPieChart(brandRows, { unit: "GMV", limit: 8, money: true }))}
      ${chartCard("Report Scope", table(reportScopeRows, [
        { key: "category_name", label: "品类名称" },
        { key: "analysis_period", label: "周期" },
        { key: "product_count", label: "product_count" },
        { key: "related_asin_count", label: "ASIN" },
        { key: "avg_revenue_sample", label: "样本平均GMV", render: (r) => `$${esc(fmt(Math.round(Number(r.avg_revenue_sample || 0))))}` },
        { key: "opportunity_score", label: "opportunity_score" },
      ]))}
      ${chartCard("Product GMV Top ASIN", table(topAsins, [
        { key: "asin", label: "ASIN" },
        { key: "title", label: "标题", render: (r) => clippedText(r.title, 44) },
        { key: "brand", label: "品牌" },
        { key: "monthly_revenue", label: "月销售额" },
        { key: "monthly_sales", label: "月销量" },
        { key: "_detail", label: "详情" },
      ]))}
    </div>
  `;
  wireDetailButtons();
}

function showTab(name) {
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".panel").forEach((p) => p.classList.add("hidden"));
  document.getElementById(`tab-${name}`).classList.remove("hidden");
}

function setReturnTargetFromProduct() {
  const asin = String(state.current_product_detail?.asin || "").trim().toUpperCase();
  state.detail_return_target = asin ? { tab: "productDetail", asin, label: `\u8fd4\u56de ASIN ${asin}` } : null;
}

async function returnToDetailTarget() {
  const target = state.detail_return_target;
  if (!target) return;
  if (target.tab === "productDetail" && target.asin) {
    await openProductDetail(target.asin);
  } else {
    showTab(target.tab || "manual");
  }
}

function returnButtonHtml() {
  const target = state.detail_return_target;
  return target ? `<button type="button" class="secondary detailBackBtn" data-action="return-to-source">${esc(target.label || "\u8fd4\u56de")}</button>` : "";
}

function wireReturnButtons() {
  document.querySelectorAll('[data-action="return-to-source"]').forEach((btn) => {
    btn.addEventListener("click", () => returnToDetailTarget());
  });
}

function openVehicleLibraryFromProduct(vehicleId) {
  const id = String(vehicleId || "");
  const row = buildVehicleLibraryRows().find((vehicle) => String(vehicle.vehicle_id || vehicle.id || "") === id);
  if (!row) return alert("\u6ca1\u6709\u627e\u5230\u8fd9\u4e2a\u8f66\u578b\uff0c\u8bf7\u5148\u786e\u8ba4\u5df2\u5165\u5e93\u3002");
  setReturnTargetFromProduct();
  selectedVehicleMake = row.make || "";
  selectedVehicleKey = row.key || "";
  showTab("vehicles");
  renderVehicleLibrary();
  document.getElementById("vehicleDetailView")?.scrollIntoView({ behavior: "smooth", block: "start" });
}

function openPlatformLibraryFromProduct(platformId) {
  const id = String(platformId || "");
  const row = (state.platform_library || []).find((platform) => String(platform.platform_id || platform.id || "") === id);
  if (!row) return alert("\u6ca1\u6709\u627e\u5230\u8fd9\u4e2a\u5e73\u53f0\uff0c\u8bf7\u5148\u786e\u8ba4\u5df2\u5165\u5e93\u3002");
  setReturnTargetFromProduct();
  selectedPlatformKey = `platform_${id}`;
  showTab("platforms");
  renderPlatformLibrary();
  document.getElementById("platformDetailView")?.scrollIntoView({ behavior: "smooth", block: "start" });
}

function linkButton(label, action, attrs = {}) {
  const attrText = Object.entries(attrs)
    .map(([key, value]) => ` ${key}="${esc(value)}"`)
    .join("");
  return `<button type="button" class="textLinkBtn" data-action="${esc(action)}"${attrText}>${esc(label)}</button>`;
}

async function loadDashboard() {
  const health = await api("/api/health");
  const envLabel = health.environment_label || (health.app_env === "test" ? "Test" : "Production");
  const port = health.port || window.location.port || "";
  const dbName = health.db_name || "";
  document.title = `${envLabel} - 改装产品选品工作台`;
  if (brandEl) brandEl.textContent = envLabel === "Test" ? "Test" : "改装选品";
  document.getElementById("status").textContent = `${envLabel} / ${port} / ${dbName}：${health.db_path}`;
  const envBadge = document.getElementById("envBadge");
  if (envBadge) {
    envBadge.className = `envBadge ${health.app_env === "test" ? "test" : "production"}`;
    envBadge.innerHTML = `<strong>${esc(envLabel)} / ${esc(port)} / ${esc(dbName)}</strong><span>${esc(health.environment_notice || "")}</span>`;
  }
  const cachePath = document.getElementById("cachePath");
  if (cachePath) cachePath.textContent = health.cache_dir || "";
  const data = await api("/api/dashboard");
  Object.assign(state, data);
  document.getElementById("kFiles").textContent = data.counts.files || 0;
  const productKpi = document.getElementById("kProducts");
  productKpi.textContent = data.counts.products || 0;
  productKpi.title = `样品ASIN ${data.counts.category_sample_asins || 0} + 产品库ASIN ${data.counts.product_library_asins || 0}，重叠 ${data.counts.asin_overlap || 0}，已去重`;
  document.getElementById("kCategories").textContent = data.counts.categories || 0;
  document.getElementById("kCore").textContent = data.counts.vehicles || 0;
  document.getElementById("kOcr").textContent = data.counts.platforms || 0;
  document.getElementById("kScores").textContent = "V1.0";
  renderAll();
}

async function refreshAsinMetadata(button) {
  const asin = String(button?.dataset.asin || "").trim().toUpperCase();
  if (!asin) return;
  const inCategoryDetail = Boolean(button.closest("#categoryAsinPane"));
  const categoryId = inCategoryDetail ? state.current_category?.category?.id : null;
  const activeSubtab = document.querySelector(".categorySubTab.active")?.dataset.categorySubtab || "asin";
  const previousText = button.textContent;
  button.disabled = true;
  button.textContent = "刷新中…";
  try {
    const result = await api(`/api/product/${encodeURIComponent(asin)}/refresh-metadata`, { method: "POST" });
    if (!result.has_image && !result.has_intro) {
      throw new Error(result.warning || "Amazon 暂未返回可读取的图片或简介");
    }
    await loadDashboard();
    if (categoryId) await openCategoryDetail(categoryId, activeSubtab);
    const sourceLabel = result.metadata_source === "amazon_live" ? "Amazon 实时页面" : "公司 ASIN 数据（Amazon 验证码回退）";
    alert(`${asin} 已刷新：${result.has_image ? "图片已获取" : "未获取图片"}，${result.has_intro ? "简介已获取" : "未获取简介"}。\n来源：${sourceLabel}`);
  } catch (err) {
    button.disabled = false;
    button.textContent = previousText;
    alert(`${asin} 刷新失败：${err.message || err}`);
  }
}

async function refreshVehicleMetadata(button) {
  const vehicleId = String(button?.dataset.vehicleId || "").trim();
  if (!vehicleId) return;
  const previousText = button.textContent;
  button.disabled = true;
  button.textContent = "刷新中…";
  try {
    const result = await api(`/api/vehicles/${encodeURIComponent(vehicleId)}/wikipedia-enrich`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ apply: true }),
    });
    if (!result.ok) throw new Error(result.message || "没有找到可信的车型资料");
    await loadDashboard();
    alert(`车型资料已刷新：${result.evidence?.image_url ? "图片已获取" : "未获取图片"}，${result.evidence?.extract ? "简介已获取" : "未获取简介"}。`);
  } catch (err) {
    button.disabled = false;
    button.textContent = previousText;
    alert(`车型刷新失败：${err.message || err}`);
  }
}

const vehicleMakeAliases = [
  ["Toyota", /\b(toyota|tacoma|tundra|4runner|camry|corolla|supra|rav4)\b/i],
  ["Honda", /\b(honda|civic|accord|cr-v|crv|pilot|ridgeline|fk8|fl5)\b/i],
  ["Ford", /\b(ford|f-?150|f-?250|f-?350|mustang|bronco|ranger|super duty)\b/i],
  ["Chevrolet", /\b(chevrolet|chevy|silverado|camaro|corvette|tahoe|suburban)\b/i],
  ["GMC", /\b(gmc|sierra|yukon|denali|canyon)\b/i],
  ["BMW", /\b(bmw|m2|m3|m4|g80|g82|g87|f80|f82)\b/i],
  ["Jeep", /\b(jeep|wrangler|gladiator|cherokee|grand cherokee|jk|jl|jt)\b/i],
  ["Dodge", /\b(dodge|ram|charger|challenger|durango|cummins)\b/i],
  ["Nissan", /\b(nissan|frontier|titan|370z|350z|z\b|sentra)\b/i],
  ["Subaru", /\b(subaru|wrx|sti|brz|forester|outback)\b/i],
];

const vehicleModelAliases = [
  "Tacoma", "Tundra", "4Runner", "Civic", "Accord", "Mustang", "Bronco", "Ranger",
  "F-150", "F-250", "F-350", "Silverado", "Sierra", "Tahoe", "Yukon", "Camaro",
  "Corvette", "Wrangler", "Gladiator", "Charger", "Challenger", "Ram", "M2", "M3", "M4",
  "Frontier", "Titan", "WRX", "BRZ",
];

function vehicleText(row) {
  return [
    row.vehicle_fitment,
    row.fitment_models,
    row.fitment_years,
    row.amazon_title,
    row.custom_name,
    row.modification_lane,
    row.category_path,
  ].filter(Boolean).join(" ");
}

function detectVehicleMake(row) {
  const text = vehicleText(row);
  const found = vehicleMakeAliases.find(([, re]) => re.test(text));
  return found ? found[0] : "Unknown Make";
}

function detectVehicleModel(row) {
  const text = vehicleText(row);
  const found = vehicleModelAliases.find((name) => new RegExp(`\\b${name.replace("-", "-?")}\\b`, "i").test(text));
  if (found) return found;
  return row.vehicle_fitment || row.fitment_models || row.fitment_years || "Unknown";
}

function vehicleTags(row) {
  const text = vehicleText(row).toLowerCase();
  const tags = new Set();
  if (/truck|pickup|f-?150|silverado|sierra|tacoma|tundra|ram|frontier|titan/.test(text)) tags.add("皮卡");
  if (/mustang|camaro|corvette|charger|challenger|m2|m3|m4|wrx|brz|civic|supra/.test(text)) tags.add("性能车");
  if (/toyota|honda|nissan|subaru|civic|tacoma|wrx|brz|jdm/.test(text)) tags.add("日系");
  if (/off-?road|overland|wrangler|gladiator|4runner|bronco|lift|rack|skid/.test(text)) tags.add("越野/Overland");
  if (/diesel|cummins|powerstroke|duramax/.test(text)) tags.add("柴油");
  return [...tags];
}

function productByAsin() {
  const map = new Map();
  (state.product_library || []).forEach((row) => {
    const asin = String(row.asin || "").toUpperCase();
    if (asin) map.set(asin, row);
  });
  return map;
}

function buildStructuredVehicleRows() {
  const rows = state.vehicle_library || [];
  if (!rows.length) return [];
  const products = productByAsin();
  return rows.map((vehicle) => {
    const asins = String(vehicle.related_asins || "")
      .split("|")
      .map((x) => x.trim().toUpperCase())
      .filter(Boolean);
    const linkedProducts = new Map((vehicle.related_products || []).map((row) => [String(row.asin || "").toUpperCase(), row]));
    const productRows = asins.map((asin) => linkedProducts.get(asin) || products.get(asin)).filter(Boolean);
    const categoryNames = String(vehicle.related_categories || "")
      .split("|")
      .map((x) => x.trim())
      .filter(Boolean);
    const productTypes = new Set(categoryNames);
    const lanes = new Set();
    productRows.forEach((row) => {
      if (row.category_path) productTypes.add(row.category_path);
      if (row.modification_lane) lanes.add(row.modification_lane);
    });
    const modelLabel = vehicle.family_model || vehicle.model || vehicle.vehicle_label || [vehicle.generation, vehicle.chassis_code, fitmentYearRange(vehicle), vehicle.engine_code].filter(Boolean).join(" ");
    const variantText = (vehicle.variants || []).map((variant) => variant.label || [variant.model, fitmentYearRange(variant), variant.engine_code].filter(Boolean).join(" ")).join(" ");
    return {
      key: vehicle.library_key || `fitment_${vehicle.vehicle_id || modelLabel || vehicle.model}`,
      vehicle_id: vehicle.vehicle_id,
      make: vehicle.brand || "Unknown",
      model: modelLabel || vehicle.model || "Unknown",
      family_model: vehicle.family_model || vehicle.model || "",
      variant_count: Number(vehicle.variant_count || (vehicle.variants || []).length || 0),
      variants: vehicle.variants || [],
      zh_summary: vehicle.zh_summary || "",
      wiki_title: vehicle.wiki_title || "",
      wiki_extract: vehicle.wiki_extract || "",
      source_url: vehicle.source_url || "",
      platform_family: vehicle.platform_family || "",
      asin_count: Number(vehicle.asin_count || asins.length || 0),
      latent_asin_count: Number(vehicle.latent_asin_count || 0),
      latent_asins: vehicle.latent_asins || "",
      monthly_sales: Number(vehicle.monthly_sales || 0),
      monthly_revenue: Number(vehicle.monthly_revenue || 0),
      shared_monthly_sales: Number(vehicle.shared_monthly_sales || 0),
      shared_monthly_revenue: Number(vehicle.shared_monthly_revenue || 0),
      shared_sales_asin_count: Number(vehicle.shared_sales_asin_count || 0),
      sales_scope: vehicle.sales_scope || "direct",
      avg_score: "",
      product_types: productTypes,
      lanes,
      image_url: vehicle.image_url || "",
      raw_vehicle: vehicle,
      tags: new Set(vehicle.vehicle_type ? [vehicle.vehicle_type] : ["Structured Vehicle"]),
      rows: productRows,
      product_type_count: productTypes.size,
      top_product_types: [...productTypes].join(" | "),
      lanes_text: [...lanes].slice(0, 4).join(" | "),
      tags_text: vehicle.variant_count ? `${vehicle.variant_count} 个具体版本` : (vehicle.vehicle_type || "Unknown"),
      search_text: `${modelLabel} ${variantText}`,
    };
  }).sort((a, b) => Number(b.monthly_revenue || 0) - Number(a.monthly_revenue || 0));
}

function buildVehicleLibraryRows() {
  const structuredRows = buildStructuredVehicleRows();
  if (structuredRows.length) return structuredRows;
  const grouped = new Map();
  (state.product_library || []).forEach((row) => {
    const make = detectVehicleMake(row);
    const model = detectVehicleModel(row);
    const key = `${make}__${model}`;
    const item = grouped.get(key) || {
      key,
      vehicle_id: "",
      make,
      model,
      asin_count: 0,
      monthly_sales: 0,
      monthly_revenue: 0,
      score_sum: 0,
      score_count: 0,
      product_types: new Set(),
      lanes: new Set(),
      tags: new Set(),
      rows: [],
    };
    item.asin_count += 1;
    item.monthly_sales += Number(row.monthly_sales || 0);
    item.monthly_revenue += Number(row.monthly_revenue || 0);
    if (Number.isFinite(Number(row.opportunity_score))) {
      item.score_sum += Number(row.opportunity_score);
      item.score_count += 1;
    }
    if (row.category_path) item.product_types.add(row.category_path);
    if (row.modification_lane) item.lanes.add(row.modification_lane);
    vehicleTags(row).forEach((tag) => item.tags.add(tag));
    item.rows.push(row);
    grouped.set(key, item);
  });
  return [...grouped.values()].map((item) => ({
    ...item,
    avg_score: item.score_count ? item.score_sum / item.score_count : "",
    product_type_count: item.product_types.size,
    top_product_types: [...item.product_types].join(" | "),
    lanes_text: [...item.lanes].slice(0, 4).join(" | "),
    tags_text: [...item.tags].join(" / "),
  })).sort((a, b) => Number(b.monthly_revenue || 0) - Number(a.monthly_revenue || 0));
}

function matchingVehicleCategories(vehicle) {
  const needles = [
    vehicle.model,
    ...vehicle.product_types,
    ...vehicle.lanes,
  ].map((x) => String(x || "").toLowerCase()).filter(Boolean);
  return (state.categories || []).filter((cat) => {
    const haystack = [cat.category_name, cat.category_name_en, cat.search_keyword, cat.notes]
      .map((x) => String(x || "").toLowerCase()).join(" ");
    return needles.some((needle) => needle.length >= 4 && haystack.includes(needle));
  }).slice(0, 20);
}

function vehicleImageThumb(url) {
  const src = String(url || "").trim();
  if (!src) return "";
  return `<img class="vehicleThumb" data-hover-preview="1" src="${esc(src)}" alt="车型参考图" loading="lazy" />`;
}

function productThumb(url) {
  const src = String(url || "").trim();
  if (!src) return "";
  return `<img class="vehicleThumb productThumb" data-hover-preview="1" src="${esc(src)}" alt="产品图" loading="lazy" />`;
}

function productTypeChips(value) {
  const items = String(value || "")
    .split("|")
    .map((item) => item.trim())
    .filter(Boolean);
  if (!items.length) return "";
  return `<div class="typeChipList">${items.map((item) => `<button type="button" class="typeChip" data-action="product-category-filter" data-category="${esc(item)}">${esc(item)}</button>`).join("")}</div>`;
}

function sourceLink(url, label = "维基来源") {
  const href = String(url || "").trim();
  if (!href) return "";
  return `<a class="textLink" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`;
}

function vehicleCategoryLabel(vehicle) {
  return vehicle.vehicle_type || vehicle.tags_text || "Unknown";
}

function vehicleSearchText(vehicle) {
  return [
    vehicle.make,
    vehicle.brand,
    vehicle.model,
    vehicle.generation,
    vehicle.chassis_code,
    vehicleCategoryLabel(vehicle),
    fitmentYearRange(vehicle),
    vehicle.engine_code,
    vehicle.vehicle_label,
    vehicle.label,
    vehicle.search_text,
  ].join(" ").toLowerCase();
}

function renderVehicleColumnBrowser(host, vehicles, options = {}) {
  if (!host) return;
  const {
    mode = "library",
    category = "全部",
    make = "",
    search = "",
    linkedIds = new Set(),
    selectedIds = new Set(),
  } = options;
  const q = String(search || "").trim().toLowerCase();
  const filtered = vehicles.filter((vehicle) => !q || vehicleSearchText(vehicle).includes(q));
  const categories = ["全部", ...[...new Set(filtered.map(vehicleCategoryLabel).filter(Boolean))].sort()];
  const activeCategory = categories.includes(category) ? category : "全部";
  const categoryRows = activeCategory === "全部" ? filtered : filtered.filter((vehicle) => vehicleCategoryLabel(vehicle) === activeCategory);
  const makes = [...new Set(categoryRows.map((vehicle) => vehicle.make || vehicle.brand || "Unknown Make"))].sort();
  const activeMake = make && makes.includes(make) ? make : (makes[0] || "");
  const modelRows = categoryRows.filter((vehicle) => (vehicle.make || vehicle.brand || "Unknown Make") === activeMake);
  const categoryButtons = categories.map((item) => `<button type="button" class="vehicleColumnItem${item === activeCategory ? " active" : ""}" data-browser-mode="${esc(mode)}" data-browser-category="${esc(item)}">
    <strong>${esc(item)}</strong><span>${filtered.filter((vehicle) => item === "全部" || vehicleCategoryLabel(vehicle) === item).length} 车型</span>
  </button>`).join("");
  const makeButtons = makes.map((item) => `<button type="button" class="vehicleColumnItem${item === activeMake ? " active" : ""}" data-browser-mode="${esc(mode)}" data-browser-make="${esc(item)}">
    <strong>${esc(item)}</strong><span>${categoryRows.filter((vehicle) => (vehicle.make || vehicle.brand || "Unknown Make") === item).length} models</span>
  </button>`).join("");
  const modelButtons = modelRows.map((vehicle) => {
    const id = String(mode === "library" ? (vehicle.key || vehicle.vehicle_id || vehicle.id || "") : (vehicle.vehicle_id || vehicle.id || vehicle.key || ""));
    const label = vehicle.model || vehicle.vehicle_label || vehicle.label || "Unknown";
    const subLabel = mode === "library"
      ? [vehicle.variant_count ? `${vehicle.variant_count} 个具体版本` : "", fitmentYearRange(vehicle), vehicle.engine_code].filter(Boolean).join(" | ")
      : [vehicle.generation, vehicle.chassis_code, fitmentYearRange(vehicle), vehicle.engine_code].filter(Boolean).join(" 路 ");
    if (mode === "fitment") {
      const disabled = linkedIds.has(id);
      return `<div class="vehicleColumnItem vehicleModelPick${selectedIds.has(id) ? " active" : ""}${disabled ? " disabled" : ""}">
        <label><input type="checkbox" class="fitmentVehicleCheck" value="${esc(id)}" ${selectedIds.has(id) ? "checked" : ""} ${disabled ? "disabled" : ""} />
          <span><strong>${esc(label)}</strong><em>${esc([vehicle.generation, vehicle.chassis_code, fitmentYearRange(vehicle), vehicle.engine_code].filter(Boolean).join(" 路 "))}</em></span>
        </label>
        ${disabled ? '<span class="linkedBadge">已关联</span>' : ""}
        ${vehicle.id || vehicle.vehicle_id ? `<button type="button" class="textBtn" data-action="edit-vehicle" data-vehicle-id="${esc(vehicle.id || vehicle.vehicle_id)}">编辑</button>` : ""}
      </div>`;
    }
    return `<button type="button" class="vehicleColumnItem${id === selectedVehicleKey ? " active" : ""}" data-browser-mode="library" data-browser-vehicle-key="${esc(id)}">
      ${vehicleImageThumb(vehicle.image_url)}
      <strong>${esc(label)}</strong>
      <span>${esc(subLabel)}</span>
    </button>`;
  }).join("");
  host.innerHTML = `
    <div class="vehicleColumn">
      <div class="paneTitle">分类</div>
      <div class="stackList">${categoryButtons || '<div class="empty">暂无分类</div>'}</div>
    </div>
    <div class="vehicleColumn">
      <div class="paneTitle">车厂品牌</div>
      <div class="stackList">${makeButtons || '<div class="empty">暂无品牌</div>'}</div>
    </div>
    <div class="vehicleColumn wide">
      <div class="paneTitle">车型</div>
      <div class="stackList">${modelButtons || '<div class="empty">暂无车型</div>'}</div>
    </div>
  `;
}

function renderVehicleDetail(vehicle) {
  const host = document.getElementById("vehicleDetailView");
  if (!host) return;
  if (!vehicle) {
    host.innerHTML = '<div class="detailEmpty">选择一个车型后查看 ASIN、产品类型和品类机会。</div>';
    return;
  }
  const topRows = [...(vehicle.rows || [])].sort((a, b) => Number(b.monthly_revenue || 0) - Number(a.monthly_revenue || 0));
  const categories = matchingVehicleCategories(vehicle);
  const variants = vehicle.variants || [];
  const summaryText = vehicle.zh_summary || vehicle.wiki_extract || "";
  const latentAsins = String(vehicle.latent_asins || "").split("|").map((x) => x.trim()).filter(Boolean);
  const relatedPlatforms = (state.platform_library || []).filter((platform) =>
    (platform.linked_vehicles || []).some((link) => String(link.vehicle_id || "") === String(vehicle.vehicle_id || ""))
  );
  host.innerHTML = `
    ${returnButtonHtml()}
    <div class="vehicleDetailHeader">
      <div class="vehicleIdentity${vehicle.image_url ? " hasImage" : ""}">
        ${vehicleImageThumb(vehicle.image_url)}
        <h3>${esc(vehicle.make)} / ${esc(vehicle.model)}</h3>
        <p>${esc([vehicle.platform_family, vehicle.tags_text || "Unknown", vehicle.lanes_text || "暂无改装赛道"].filter(Boolean).join(" · "))}</p>
        ${vehicle.vehicle_id ? `<div class="vehicleHeaderActions"><button class="secondary vehicleEditBtn" type="button" data-action="edit-vehicle" data-vehicle-id="${esc(vehicle.vehicle_id)}">竞品参考</button><button class="miniRefreshBtn" type="button" data-action="refresh-vehicle-metadata" data-vehicle-id="${esc(vehicle.vehicle_id)}" title="手动刷新车型图片和简介">↻ 图片/简介</button></div>` : ""}
      </div>
      <div class="vehicleStats">
        <div><strong>${esc(vehicle.asin_count || 0)}</strong><span>ASIN</span></div>
        <div><strong>${esc(fmt(vehicle.monthly_sales))}</strong><span>去重参考月销量</span></div>
        <div><strong>${esc(fmt(Math.round(vehicle.monthly_revenue)))}</strong><span>去重参考销售额</span></div>
        <div><strong>${esc(fmt(vehicle.avg_score))}</strong><span>机会分</span></div>
      </div>
    </div>
    ${vehicle.shared_sales_asin_count ? `<div class="noteBox"><strong>共享销量已去重</strong><p>有 ${esc(vehicle.shared_sales_asin_count)} 个 ASIN 同时适配多个车型；这里按车型数量分摊用于机会排序。原始共享月销量 ${esc(fmt(vehicle.shared_monthly_sales))}，不要跨车型再次求和。</p></div>` : ""}
    ${latentAsins.length ? `<div class="noteBox"><strong>潜在变体车型机会 · ${esc(latentAsins.length)} 个 ASIN</strong><p>这些 matched 子体已有车型记录，但尚未进入公司管理中的 ASIN 范围，因此暂不计销量；以后入库会自动激活。</p><div class="latentAsinLinks">${latentAsins.map(amazonCodeLink).join("")}</div></div>` : ""}
    ${summaryText ? `<div class="vehicleWikiBox">
      <strong>车型说明</strong>
      <p>${esc(summaryText)}</p>
      <div class="sourceLine">${esc(vehicle.wiki_title || "")}${vehicle.source_url ? ` · ${sourceLink(vehicle.source_url)}` : ""}</div>
    </div>` : ""}
    ${variants.length ? `<h3>具体适配版本</h3>
    ${table(variants, [
      { key: "model", label: "车型版本" },
      { key: "year_start", label: "起始年份" },
      { key: "year_end", label: "结束年份" },
      { key: "engine_code", label: "发动机" },
      { key: "asin", label: "关联ASIN", render: (r) => amazonAsinLink({ asin: r.asin }) },
      { key: "_vehicle_edit", label: "操作", render: (r) => r.vehicle_id ? `<button data-action="edit-vehicle" data-vehicle-id="${esc(r.vehicle_id)}">编辑</button>` : "" },
    ])}` : ""}
    <h3>关联 ASIN / 产品证据</h3>
    ${table(topRows, [
      { key: "asin", label: "ASIN", render: amazonAsinLink },
      { key: "amazon_title", label: "Amazon标题", render: (r) => clippedText(r.amazon_title, 56) },
      { key: "brand", label: "品牌" },
      { key: "category_path", label: "产品类型/类目", render: (r) => clippedText(r.category_path, 38) },
      { key: "modification_lane", label: "改装赛道" },
      { key: "monthly_sales", label: "月销量" },
      { key: "monthly_revenue", label: "月销售额" },
      { key: "price", label: "价格" },
      { key: "_detail", label: "详情" },
    ])}
    <h3>关联平台 / Platform</h3>
    ${table(relatedPlatforms, [
      { key: "platform_type", label: "平台子分类" },
      { key: "platform_label", label: "平台名称", render: (r) => clippedText(r.platform_label, 48) },
      { key: "asin_count", label: "ASIN数" },
      { key: "monthly_sales", label: "月销量" },
      { key: "monthly_revenue", label: "月销售额" },
      { key: "_platform_select", label: "详情", render: (r) => `<button data-action="select-platform" data-platform-key="platform_${esc(r.platform_id)}">查看平台</button>` },
    ])}
    <h3>相关品类机会</h3>
    ${table(categories, [
      { key: "category_name", label: "品类名称" },
      { key: "category_name_en", label: "英文品类" },
      { key: "monthly_sales", label: "月销量" },
      { key: "monthly_revenue", label: "月销售额" },
      { key: "category_opportunity_score", label: "category_opportunity_score" },
      { key: "status", label: "状态" },
    ])}
  `;
  document.querySelectorAll('[data-action="edit-vehicle"]').forEach((btn) => {
    btn.addEventListener("click", () => openVehicleEdit(btn.dataset.vehicleId));
  });
  document.querySelectorAll('[data-action="select-platform"]').forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedPlatformKey = btn.dataset.platformKey || "";
      renderPlatformLibrary();
      document.getElementById("platformDetailView")?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  wireReturnButtons();
  wireDetailButtons();
}

function renderVehicleLibrary() {
  const summaryHost = document.getElementById("vehicleSummaryTable");
  if (!summaryHost) return;
  const vehicles = buildVehicleLibraryRows();
  const makes = [...new Set(vehicles.map((row) => row.make))].sort((a, b) => {
    if (a === "Unknown Make") return 1;
    if (b === "Unknown Make") return -1;
    return a.localeCompare(b);
  });
  if (!selectedVehicleMake || !makes.includes(selectedVehicleMake)) selectedVehicleMake = makes[0] || "";
  const models = vehicles.filter((row) => row.make === selectedVehicleMake);
  if (!selectedVehicleKey || !models.some((row) => row.key === selectedVehicleKey)) selectedVehicleKey = models[0]?.key || "";
  const selected = vehicles.find((row) => row.key === selectedVehicleKey);

  const selection = document.getElementById("vehicleLibrarySelection");
  if (selection) selection.textContent = selected ? `${selected.make} / ${selected.model}` : "尚未选择车型";

  renderVehicleDetail(selected);
  summaryHost.innerHTML = table(vehicles, [
    { key: "image_url", label: "车型图", render: (r) => vehicleImageThumb(r.image_url) },
    { key: "make", label: "车厂/厂商" },
    { key: "model", label: "车型/平台/适配范围" },
    { key: "tags_text", label: "类型分类" },
    { key: "asin_count", label: "ASIN数" },
    { key: "latent_asin_count", label: "潜在线索", render: (r) => r.latent_asin_count ? `<span class="statusBadge warn">${esc(r.latent_asin_count)} 个</span>` : "" },
    { key: "product_type_count", label: "产品类型数" },
    { key: "monthly_sales", label: "去重参考月销量" },
    { key: "monthly_revenue", label: "去重参考销售额" },
    { key: "avg_score", label: "机会分" },
    { key: "top_product_types", label: "Top产品类型", render: (r) => productTypeChips(r.top_product_types) },
    { key: "_vehicle_refresh", label: "刷新资料", render: (r) => r.vehicle_id ? `<button class="miniRefreshBtn" type="button" data-action="refresh-vehicle-metadata" data-vehicle-id="${esc(r.vehicle_id)}" title="手动刷新车型图片和简介">↻ 图片/简介</button>` : "" },
    { key: "_vehicle_open", label: "详情", render: (r) => `<button data-action="open-vehicle-row" data-vehicle-key="${esc(r.key)}">查看</button>` },
    { key: "_vehicle_edit", label: "编辑", render: (r) => r.vehicle_id ? `<button data-action="edit-vehicle" data-vehicle-id="${esc(r.vehicle_id)}">编辑</button>` : "" },
  ]);
  document.querySelectorAll('#vehicleSummaryTable [data-action="open-vehicle-row"]').forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedVehicleKey = btn.dataset.vehicleKey || "";
      const selectedRow = buildVehicleLibraryRows().find((row) => row.key === selectedVehicleKey);
      selectedVehicleMake = selectedRow?.make || selectedVehicleMake;
      renderVehicleLibrary();
      document.getElementById("vehicleDetailView")?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  document.querySelectorAll('#vehicleSummaryTable [data-action="edit-vehicle"]').forEach((btn) => {
    btn.addEventListener("click", () => openVehicleEdit(btn.dataset.vehicleId));
  });
}

function renderVehicleLibraryPicker() {
  const vehicles = buildVehicleLibraryRows();
  renderVehicleColumnBrowser(document.getElementById("vehicleLibraryPickerColumns"), vehicles, {
    mode: "library",
    category: vehicleBrowserCategory,
    make: vehicleBrowserMake,
    search: document.getElementById("vehicleLibraryPickerSearch")?.value || "",
  });
}

function platformYearRange(row) {
  return [row.year_start, row.year_end].filter((x) => x !== undefined && x !== null && x !== "").join("-");
}

function platformLinkYearRange(row) {
  return [row.vehicle_year_start, row.vehicle_year_end].filter((x) => x !== undefined && x !== null && x !== "").join("-");
}

function platformLabel(platform) {
  const parts = [platform.platform_name, platform.manufacturer, platform.platform_family, platform.platform_codes, platform.system_type]
    .filter(Boolean);
  return platform.platform_label || platform.label || parts.join(" ") || platform.platform_name || "Unknown";
}

function platformLibraryKey(platform) {
  return platform.library_key || (platform.platform_id || platform.id ? `platform_${platform.platform_id || platform.id}` : `generic::${platform.platform_type || ""}::${platform.platform_name || platform.platform_label || ""}`);
}

function platformSubText(platform) {
  return [platform.manufacturer, platform.platform_family, platform.platform_codes, platform.system_type, platformYearRange(platform)]
    .filter(Boolean)
    .join(" 路 ");
}

function renderPlatformVehicleQuickRows() {
  const host = document.getElementById("platformVehicleQuickRows");
  if (!host) return;
  if (!platformVehicleQuickRows.length) platformVehicleQuickRows = [{ year_range: "", brand: "Chevrolet", model: "" }];
  host.innerHTML = `
    <div class="platformVehicleQuickHeader">
      <span>年份</span>
      <span>品牌</span>
      <span>车型</span>
      <span></span>
    </div>
    ${platformVehicleQuickRows.map((row, index) => `
      <div class="platformVehicleQuickRow" data-platform-vehicle-row="${index}">
        <input data-platform-vehicle-field="year_range" value="${esc(row.year_range || "")}" placeholder="1974-1979" />
        <input data-platform-vehicle-field="brand" value="${esc(row.brand || "")}" placeholder="Chevrolet" />
        <input data-platform-vehicle-field="model" value="${esc(row.model || "")}" placeholder="Camaro / C10 / Corvette" />
        <button type="button" class="secondary" data-action="remove-platform-vehicle-row" data-row-index="${index}" ${platformVehicleQuickRows.length <= 1 ? "disabled" : ""}>删除</button>
      </div>
    `).join("")}
  `;
  host.querySelectorAll("[data-platform-vehicle-field]").forEach((input) => {
    input.addEventListener("input", () => {
      const rowEl = input.closest("[data-platform-vehicle-row]");
      const index = Number(rowEl?.dataset.platformVehicleRow || 0);
      const field = input.dataset.platformVehicleField;
      platformVehicleQuickRows[index][field] = input.value;
    });
  });
  host.querySelectorAll('[data-action="remove-platform-vehicle-row"]').forEach((btn) => {
    btn.addEventListener("click", () => {
      const index = Number(btn.dataset.rowIndex || -1);
      if (index >= 0 && platformVehicleQuickRows.length > 1) {
        platformVehicleQuickRows.splice(index, 1);
        renderPlatformVehicleQuickRows();
      }
    });
  });
}

function platformVehicleRowsPayload() {
  return platformVehicleQuickRows
    .map((row) => ({
      year_range: String(row.year_range || "").trim(),
      brand: String(row.brand || "").trim(),
      model: String(row.model || "").trim(),
    }))
    .filter((row) => row.year_range || row.brand || row.model);
}

function renderPlatformUrlRows() {
  const host = document.getElementById("platformUrlRows");
  if (!host) return;
  if (!platformUrlRows.length) platformUrlRows = [{ url: "", label: "", notes: "" }];
  host.innerHTML = `
    <div class="platformVehicleQuickHeader platformUrlHeader">
      <span>独立站地址</span>
      <span>名称</span>
      <span>备注</span>
      <span></span>
    </div>
    ${platformUrlRows.map((row, index) => `
      <div class="platformVehicleQuickRow platformUrlRow" data-platform-url-row="${index}">
        <input data-platform-url-field="url" value="${esc(row.url || "")}" placeholder="https://..." />
        <input data-platform-url-field="label" value="${esc(row.label || "")}" placeholder="品牌站 / 产品页" />
        <input data-platform-url-field="notes" value="${esc(row.notes || "")}" placeholder="平台相关产品独立站地址" />
        <button type="button" class="secondary" data-action="remove-platform-url-row" data-row-index="${index}" ${platformUrlRows.length <= 1 ? "disabled" : ""}>删除</button>
      </div>
    `).join("")}
  `;
  host.querySelectorAll("[data-platform-url-field]").forEach((input) => {
    input.addEventListener("input", () => {
      const rowEl = input.closest("[data-platform-url-row]");
      const index = Number(rowEl?.dataset.platformUrlRow || 0);
      const field = input.dataset.platformUrlField;
      platformUrlRows[index][field] = input.value;
    });
  });
  host.querySelectorAll('[data-action="remove-platform-url-row"]').forEach((btn) => {
    btn.addEventListener("click", () => {
      const index = Number(btn.dataset.rowIndex || -1);
      if (index >= 0 && platformUrlRows.length > 1) {
        platformUrlRows.splice(index, 1);
        renderPlatformUrlRows();
      }
    });
  });
}

function platformUrlRowsPayload() {
  return platformUrlRows
    .map((row) => ({
      url: String(row.url || "").trim(),
      label: String(row.label || "").trim(),
      notes: String(row.notes || "").trim(),
    }))
    .filter((row) => row.url);
}

function parsePlatformFitmentEvidence(text) {
  const rows = [];
  let sectionBrand = "";
  const knownBrands = ["Chevrolet", "GMC", "Oldsmobile", "Pontiac", "Buick", "Checker", "Ford", "Honda", "Toyota", "Dodge", "Jeep", "BMW"];
  const cleanCell = (value) => String(value || "")
    .replace(/\*\*/g, "")
    .replace(/<br\s*\/?>/gi, " ")
    .replace(/\s+/g, " ")
    .trim();
  const normalizeYear = (value) => cleanCell(value)
    .replace(/[，、]/g, ",")
    .replace(/\s*-\s*/g, "-")
    .replace(/\s*,\s*/g, ", ")
    .trim();
  const pushRow = (yearRange, brand, model) => {
    const row = {
      year_range: normalizeYear(yearRange),
      brand: cleanCell(brand),
      model: cleanCell(model),
    };
    row.model = row.model.replace(new RegExp(`^${row.brand}\\s+`, "i"), "").trim();
    if (!row.brand || !row.model || !/(?:19|20)\d{2}/.test(row.year_range)) return;
    rows.push(row);
  };
  const parseLeadingYearRow = (value, fallbackBrand = "") => {
    const normalized = cleanCell(value).replace(/[，、]/g, ",");
    const match = normalized.match(/^((?:(?:19|20)\d{2}(?:\s*-\s*(?:19|20)\d{2})?)(?:\s*,\s*(?:(?:19|20)\d{2})(?:\s*-\s*(?:19|20)\d{2})?)*)\s+(.+)$/);
    if (!match) return null;
    const rest = cleanCell(match[2]);
    const brand = knownBrands.find((item) => rest.toLowerCase().startsWith(`${item.toLowerCase()} `)) || fallbackBrand;
    const model = brand ? rest.replace(new RegExp(`^${brand}\\s+`, "i"), "") : rest;
    return {
      year_range: normalizeYear(match[1]),
      brand: cleanCell(brand),
      model: cleanCell(model),
    };
  };
  String(text || "").split(/\r?\n/).forEach((line) => {
    const trimmed = line.trim();
    if (!trimmed || trimmed === "---") return;
    const heading = trimmed.match(/^#{1,4}\s+(.+)$/);
    if (heading) {
      const name = cleanCell(heading[1]);
      if (knownBrands.some((brand) => brand.toLowerCase() === name.toLowerCase())) sectionBrand = name;
      return;
    }
    if (/^\|\s*-+/.test(trimmed) || /品牌\s*\|\s*车型\s*\|\s*年份/.test(trimmed)) return;
    if (trimmed.includes("|")) {
      const cells = trimmed.replace(/^\|/, "").replace(/\|$/, "").split("|").map(cleanCell);
      if (cells.length < 3) return;
      const yearIndex = cells.findIndex((cell) => /(?:19|20)\d{2}/.test(cell));
      const brandIndex = cells.findIndex((cell) => knownBrands.some((brand) => brand.toLowerCase() === cell.toLowerCase()));
      if (yearIndex < 0) return;
      const brand = brandIndex >= 0 ? cells[brandIndex] : sectionBrand;
      const model = cells.find((cell, index) => index !== yearIndex && index !== brandIndex && cell && !/^(品牌|车型|年份)$/.test(cell)) || "";
      pushRow(cells[yearIndex], brand, model);
      return;
    }
    const tabCells = trimmed.split(/\t+/).map(cleanCell).filter(Boolean);
    if (tabCells.length >= 3) {
      const yearIndex = tabCells.findIndex((cell) => /(?:19|20)\d{2}/.test(cell));
      const brandIndex = tabCells.findIndex((cell) => knownBrands.some((brand) => brand.toLowerCase() === cell.toLowerCase()));
      if (yearIndex >= 0) {
        const brand = brandIndex >= 0 ? tabCells[brandIndex] : sectionBrand;
        const model = tabCells.find((cell, index) => index !== yearIndex && index !== brandIndex) || "";
        pushRow(tabCells[yearIndex], brand, model);
      }
      return;
    }
    const parsed = parseLeadingYearRow(trimmed, sectionBrand);
    if (parsed) pushRow(parsed.year_range, parsed.brand, parsed.model);
  });
  return rows;
}

function parsePlatformVehicleText(value) {
  return parsePlatformFitmentEvidence(String(value || "")).find(Boolean) || { year_range: "", brand: "", model: String(value || "").trim() };
}

function platformById(platformId) {
  const id = String(platformId || "");
  return (state.platform_library || []).find((platform) => String(platform.platform_id || platform.id || "") === id)
    || (state.platforms || []).find((platform) => String(platform.id || "") === id);
}

function renderPlatformSelects(detail = null) {
  const platforms = detail?.platforms || state.platforms || [];
  const options = ['<option value="">请选择适配平台</option>']
    .concat(platforms.map((platform) => `<option value="${esc(platform.id)}">${esc(platformLabel(platform))}</option>`));
  const select = document.getElementById("asinPlatformSelect");
  if (select) select.innerHTML = options.join("");
  renderSelectedPlatformSummary(detail);
}

function renderSelectedPlatformSummary(detail = null) {
  const host = document.getElementById("selectedPlatformSummary");
  if (!host) return;
  const current = detail || state.current_product_detail || {};
  const count = (current.platform_fitments || []).length;
  host.textContent = count ? `\u5df2\u5173\u8054 ${count} \u4e2a\u5e73\u53f0` : "\u5c1a\u672a\u5173\u8054\u5e73\u53f0";
}

function extractAsinFromInput(value) {
  const text = String(value || "").trim().toUpperCase();
  if (!text) return "";
  const match = text.match(/\bB0[A-Z0-9]{8}\b/);
  return match ? match[0] : text.replace(/[^A-Z0-9]/g, "").slice(0, 10);
}

async function handlePlatformQuickAsinSubmit(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const input = form.elements.asin;
  const asin = extractAsinFromInput(input?.value);
  const platformId = String(form.dataset.platformId || "").trim();
  if (!asin || asin.length !== 10 || !platformId) {
    return alert("请粘贴有效 ASIN。");
  }
  try {
    await api(`/api/product/${encodeURIComponent(asin)}/platform-fitments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        asin,
        platform_id: platformId,
        fitment_source: "Platform quick link",
        fitment_confidence: "Manual",
        verified_status: "Checked",
        fitment_note: "车型平台详情页快速关联",
      }),
    });
    if (input) input.value = "";
    await loadDashboard();
    const refreshed = (state.platform_library || []).find((row) => String(row.platform_id || row.id) === platformId);
    renderPlatformDetail(refreshed || platformById(platformId));
  } catch (err) {
    alert(err.message || "关联失败");
  }
}

function renderPlatformDetail(platform) {
  const host = document.getElementById("platformDetailView");
  if (!host) return;
  if (!platform) {
    host.innerHTML = '<div class="detailEmpty">选择或新增一个平台后查看关联车型和 ASIN。</div>';
    return;
  }
  const products = productByAsin();
  const asinRows = String(platform.related_asins || "")
    .split("|")
    .map((asin) => asin.trim().toUpperCase())
    .filter(Boolean)
    .map((asin) => products.get(asin) || { asin });
  const vehicleRows = platform.linked_vehicles || [];
  const urlRows = platform.platform_urls || [];
  const platformId = platform.platform_id || platform.id;
  host.innerHTML = `
    ${returnButtonHtml()}
    <div class="platformDetailHeader">
      <div class="vehicleIdentity platformIdentity${platform.image_url ? " hasImage" : ""}">
        ${vehicleImageThumb(platform.image_url)}
        <div class="platformTitleRow">
          <form class="platformQuickAsin" data-action="quick-link-platform-asin" data-platform-id="${esc(platformId)}">
            <input name="asin" placeholder="快速关联 ASIN" autocomplete="off" />
            <button type="submit">关联</button>
          </form>
          <h3>${esc(platformLabel(platform))}</h3>
        </div>
        <p>${esc(platform.platform_type || "Engine Platform")} · ${esc(platformYearRange(platform) || "年份待补")}</p>
        <p class="hint compactHint platformIntro">${esc(platform.platform_description || platform.representative_vehicles || "暂无平台介绍")}</p>
        ${platform.notes ? `<p class="hint compactHint">内部备注：${esc(platform.notes)}</p>` : ""}
        ${platform.is_generic_fitment ? "" : `<button type="button" class="secondary vehicleEditBtn" data-action="edit-platform" data-platform-id="${esc(platformId)}">编辑平台</button>`}
      </div>
      <div class="vehicleStats">
        <div><strong>${esc(platform.asin_count || 0)}</strong><span>ASIN</span></div>
        <div><strong>${esc(platform.linked_vehicle_count || 0)}</strong><span>已录入车型</span></div>
        <div><strong>${esc(platform.unregistered_vehicle_count || 0)}</strong><span>未入库车型</span></div>
        <div><strong>${esc(fmt(Math.round(platform.monthly_revenue || 0)))}</strong><span>月销售额</span></div>
      </div>
    </div>
    <details class="platformDetailSection">
      <summary>独立站地址 <span>${esc(urlRows.length)}</span></summary>
      ${table(urlRows, [
        { key: "url", label: "网址", render: (r) => r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noreferrer">${esc(r.url)}</a>` : "" },
        { key: "label", label: "名称" },
        { key: "notes", label: "备注", render: (r) => clippedText(r.notes, 56) },
      ])}
    </details>
    <details class="platformDetailSection">
      <summary>适配车型 <span>${esc(vehicleRows.length)}</span></summary>
      ${table(vehicleRows, [
        { key: "vehicle_label", label: "车型/文本", render: (r) => r.is_registered_vehicle ? esc(r.vehicle_label) : `<span class="mutedRef">${esc(r.vehicle_label || r.raw_vehicle_text)}</span>` },
        { key: "is_registered_vehicle", label: "是否入库", render: (r) => r.is_registered_vehicle ? "已关联车型库" : '<span class="mutedRef">未入库，仅文本参考</span>' },
      ])}
    </details>
    <details class="platformDetailSection">
      <summary>关联 ASIN <span>${esc(asinRows.length)}</span></summary>
      ${table(asinRows, [
        { key: "asin", label: "ASIN", render: amazonAsinLink },
        { key: "amazon_title", label: "Amazon标题", render: (r) => clippedText(r.amazon_title, 52) },
        { key: "brand", label: "品牌" },
        { key: "category_summary", label: "关联品类", render: (r) => multiLineClip(r.category_summary, 2) },
        { key: "category_path", label: "产品类型", render: (r) => clippedText(r.category_path, 38) },
        { key: "monthly_sales", label: "月销量" },
        { key: "monthly_revenue", label: "月销售额" },
        { key: "_detail", label: "详情" },
      ])}
    </details>
  `;
  const quickForm = host.querySelector('[data-action="quick-link-platform-asin"]');
  if (quickForm) {
    quickForm.addEventListener("submit", handlePlatformQuickAsinSubmit);
  }
  wireReturnButtons();
  wireDetailButtons();
}

function renderPlatformLibrary() {
  renderPlatformVehicleQuickRows();
  const rows = state.platform_library || [];
  if (!selectedPlatformKey || !rows.some((row) => platformLibraryKey(row) === selectedPlatformKey)) {
    selectedPlatformKey = rows[0] ? platformLibraryKey(rows[0]) : "";
  }
  const selected = rows.find((row) => platformLibraryKey(row) === selectedPlatformKey);
  renderPlatformDetail(selected);
  const host = document.getElementById("platformSummaryTable");
  if (!host) return;
  const order = ["通用适配", "Engine Platform", "Chassis Platform", "Ignition System Platform", "Exhaust System Platform", "Suspension Platform", "Powersports Mods"];
  const grouped = new Map();
  rows.forEach((row) => {
    const type = row.platform_type || "Unknown";
    if (!grouped.has(type)) grouped.set(type, []);
    grouped.get(type).push(row);
  });
  const typeNames = [...new Set([...order, ...grouped.keys()])].filter((type) => grouped.has(type));
  host.innerHTML = typeNames.length ? typeNames.map((type) => `
    <div class="platformGroup">
      <div class="platformGroupHeader">
        <h3>${esc(type)}</h3>
        <span>${esc(grouped.get(type).length)} 个平台</span>
      </div>
      <div class="platformMenuList">
        ${grouped.get(type).map((r) => {
          const sub = platformSubText(r);
          return `<button type="button" class="platformNameBtn" data-action="select-platform" data-platform-key="${esc(platformLibraryKey(r))}">
            <strong>${esc(platformLabel(r))}</strong>
            ${sub ? `<span>${esc(sub)}</span>` : ""}
            <em>${esc(r.asin_count || 0)} ASIN · ${esc(r.linked_vehicle_count || 0)} 车型</em>
          </button>`;
        }).join("")}
      </div>
    </div>
  `).join("") : '<div class="detailEmpty">暂无平台。点击“新增平台”录入第一个发动机平台。</div>';
}

function openPlatformModal(platformId = "") {
  const form = document.getElementById("platformCreateForm");
  const platform = platformId ? platformById(platformId) : null;
  document.getElementById("platformCreateResult").textContent = "";
  document.getElementById("platformModalTitle").textContent = platform ? "编辑平台" : "新增平台";
  form.elements.id.value = platform?.platform_id || platform?.id || "";
  form.elements.platform_type.value = platform?.platform_type || "Engine Platform";
  form.elements.platform_name.value = platform?.platform_name || "";
  form.elements.manufacturer.value = platform?.manufacturer || "";
  form.elements.platform_family.value = platform?.platform_family || "";
  form.elements.platform_codes.value = platform?.platform_codes || "";
  form.elements.system_type.value = platform?.system_type || "";
  form.elements.year_range.value = platform ? platformYearRange(platform) : "";
  form.elements.platform_description.value = platform?.platform_description || "";
  form.elements.notes.value = platform?.notes || "";
  const links = platform?.linked_vehicles || [];
  platformVehicleQuickRows = links.length ? links.map((link) => ({
    ...parsePlatformVehicleText(link.raw_vehicle_text || ""),
    year_range: platformLinkYearRange(link) || parsePlatformVehicleText(link.raw_vehicle_text || "").year_range,
    brand: link.vehicle_brand || parsePlatformVehicleText(link.raw_vehicle_text || "").brand,
    model: link.vehicle_model || parsePlatformVehicleText(link.raw_vehicle_text || "").model,
  })) : [{ year_range: "", brand: "Chevrolet", model: "" }];
  const urls = platform?.platform_urls || [];
  platformUrlRows = urls.length ? urls.map((row) => ({
    url: row.url || "",
    label: row.label || "",
    notes: row.notes || "",
  })) : [{ url: "", label: "", notes: "" }];
  renderPlatformVehicleQuickRows();
  renderPlatformUrlRows();
  document.getElementById("platformCreateModal").classList.remove("hidden");
}

function selectPlatform(platformKey, options = {}) {
  selectedPlatformKey = platformKey || "";
  renderPlatformLibrary();
  if (options.scroll !== false) document.getElementById("platformDetailView")?.scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderAll() {
  renderOverviewDashboard();
  renderVehicleLibrary();
  renderPlatformLibrary();
  renderRanking(state.ranking || [], "opportunity");
  renderProductLibrary();
  renderBrandLibrary();
  renderCategoryLibrary();
  renderUploadTables();
  renderFiles();
  renderScoreStandards();
  renderScoreHistory();
}

function hoistModals() {
  ["vehiclePickerModal", "platformFitmentModal", "vehicleEditModal", "vehicleLibraryPickerModal", "platformCreateModal", "scoreStandardModal"].forEach((id) => {
    const modal = document.getElementById(id);
    if (modal && modal.parentElement !== document.body) document.body.appendChild(modal);
  });
}

function renderCategoryLibrary() {
  const host = document.getElementById("categoryLibraryTable");
  if (!host) return;
  const globalOrigin = state.seller_origin_summary?.global;
  host.innerHTML = (globalOrigin ? renderSellerOriginStats(globalOrigin) : "") + table(state.categories || [], [
    { key: "category_code", label: "编码", render: (r) => esc(r.category_code || "") },
    { key: "category_name", label: "品类名称", render: (r) => esc(r.category_name || "未命名") },
    { key: "category_name_en", label: "英文品类", render: (r) => esc(r.category_name_en || "") },
    { key: "marketplace", label: "Marketplace" },
    { key: "source_platform", label: "来源平台" },
    { key: "analysis_period", label: "分析周期" },
    { key: "display_monthly_sales", label: "月销量", render: (r) => esc(fmt(r.display_monthly_sales ?? r.monthly_sales)) },
    { key: "display_monthly_revenue", label: "月销售额", render: (r) => esc(fmt(r.display_monthly_revenue ?? r.monthly_revenue)) },
    { key: "display_sales_source", label: "销售来源", render: (r) => esc(r.display_sales_source || "主样本") },
    { key: "sample_cr3", label: "ASIN CR3（销售额）", render: (r) => fmtCr4Value(r.sample_cr3, r.effective_sample_count) },
    { key: "sample_cr4", label: "ASIN CR4（销售额）", render: (r) => fmtCr4Value(r.sample_cr4, r.effective_sample_count) },
    { key: "brand_cr3_sales", label: "品牌CR3（销量）", render: (r) => r.brand_cr3_sales == null ? "—" : `${fmt(r.brand_cr3_sales)}%` },
    { key: "seller_cr3_sales", label: "卖家CR3（销量）", render: (r) => r.seller_cr3_sales == null ? "—" : `${fmt(r.seller_cr3_sales)}%` },
    { key: "brand_listing_cr3", label: "品牌Listing CR3", render: (r) => r.brand_listing_cr3 == null ? "—" : `${fmt(r.brand_listing_cr3)}%` },
    { key: "seller_listing_cr3", label: "卖家Listing CR3", render: (r) => r.seller_listing_cr3 == null ? "—" : `${fmt(r.seller_listing_cr3)}%` },
    { key: "effective_sample_count", label: "有效样本" },
    { key: "avg_price", label: "平均价格" },
    { key: "product_count", label: "product_count" },
    { key: "brand_count", label: "brand_count" },
    { key: "seller_count", label: "seller_count" },
    { key: "opportunity_score", label: "市场机会评分" },
    { key: "market_star_rating", label: "人工市场评价", render: (r) => {
      const rating = Math.max(0, Math.min(5, Number(r.market_star_rating) || 0));
      return rating ? `<span class="marketRatingCompact" title="${esc(r.market_evaluation || "")}">${"★".repeat(rating)}${"☆".repeat(5 - rating)}</span>` : '<span class="hint">未评价</span>';
    } },
    { key: "related_asin_count", label: "关联ASIN" },
    { key: "product_library_overlap_count", label: "产品库重叠", render: (r) => `${fmt(r.product_library_overlap_count || 0)} / ${fmt(r.retained_sample_count || 0)}（库总数${fmt(r.product_library_total_count || 0)}）` },
    { key: "top5_notice", label: "Top5补样提醒", render: (r) => {
      const ok = Number(r.top5_missing_count || 0) <= 0;
      return `<span class="statusBadge ${ok ? "ok" : "warn"}">${esc(r.top5_notice || (ok ? "Top5已补齐" : "需补Top5"))}</span>`;
    } },
    { key: "suspect_sample_count", label: "疑似错类" },
    { key: "review_sample_count", label: "review_sample_count" },
    { key: "status", label: "状态" },
    { key: "updated_at", label: "更新时间" },
    { key: "_category_actions", label: "操作", render: (r) => `<div class="tableActionGroup">
      <button data-action="category-detail" data-category-id="${esc(r.id)}">详情</button>
      <button class="secondary" data-action="category-detail" data-category-id="${esc(r.id)}" data-category-tab="asin">看排行</button>
    </div>` },
  ]);
  document.querySelectorAll('[data-action="category-detail"]').forEach((btn) => {
    btn.addEventListener("click", () => openCategoryDetail(btn.dataset.categoryId, btn.dataset.categoryTab || "overview"));
  });
}

function categoryMetricCards(category) {
  const items = [
    ["月销量", category.display_monthly_sales ?? category.monthly_sales],
    ["月销售额", category.display_monthly_revenue ?? category.monthly_revenue],
    ["销售来源", category.display_sales_source || "主样本"],
    ["ASIN CR3（销售额）", fmtCr4Value(category.sample_cr3, category.effective_sample_count)],
    ["ASIN CR4（销售额）", fmtCr4Value(category.sample_cr4, category.effective_sample_count)],
    ["品牌CR3（销量）", category.brand_cr3_sales == null ? "—" : `${fmt(category.brand_cr3_sales)}%`],
    ["卖家CR3（销量）", category.seller_cr3_sales == null ? "—" : `${fmt(category.seller_cr3_sales)}%`],
    ["品牌Listing CR3（ASIN数）", category.brand_listing_cr3 == null ? "—" : `${fmt(category.brand_listing_cr3)}%`],
    ["卖家Listing CR3（ASIN数）", category.seller_listing_cr3 == null ? "—" : `${fmt(category.seller_listing_cr3)}%`],
    ["有效样本GMV", category.effective_sample_revenue],
    ["BSR样本", category.bsr_sample_count],
    ["Market样本", category.market_sample_count],
    ["匹配成功", category.market_matched_count],
    ["BSR缺Market", category.bsr_missing_market_count],
    ["Market-only", category.market_only_count],
    ["匹配率", category.market_match_rate == null ? "" : `${fmt(category.market_match_rate)}%`],
    ["平均价格", category.avg_price],
    ["样本数", category.product_count],
    ["品牌数", category.brand_count],
    ["卖家数", category.seller_count],
    ["增长率", category.growth_rate ? `${fmt(category.growth_rate)}%` : ""],
    ["产品库重叠", `${fmt(category.product_library_overlap_count || 0)} / ${fmt(category.retained_sample_count || 0)}（产品库总${fmt(category.product_library_total_count || 0)}）`],
  ];
  return `<div class="categoryMetrics">${items.map(([label, value]) => `<div><span>${esc(fmt(value))}</span><label>${esc(label)}</label></div>`).join("")}</div>`;
}

function renderSellerOriginStats(stats = {}) {
  const identified = Number(stats.identified_asins || 0);
  const total = Number(stats.total_asins || 0);
  const mainlandShare = stats.china_mainland_share_identified_pct;
  const greaterShare = stats.greater_china_share_identified_pct;
  const coverage = Number(stats.coverage_pct || 0);
  const sufficient = identified >= 30 && coverage >= 70;
  const shareDisplay = (value) => sufficient && value != null ? `${esc(fmt(value))}%` : "数据不足";
  const rows = stats.country_breakdown || [];
  return `
    <section class="noteBox sellerOriginCard">
      <h3>卖家国家 / 中国卖家占比</h3>
      <p class="hint">Amazon 公开卖家资料离线缓存；占比只以已识别国家的 ASIN 为分母，未知项不强行推断。</p>
      <div class="categoryMetrics">
        <div><span>${esc(fmt(identified))} / ${esc(fmt(total))}</span><label>国家识别覆盖</label></div>
        <div><span>${esc(fmt(coverage))}%</span><label>覆盖率（达到70%后输出占比）</label></div>
        <div><span>${shareDisplay(mainlandShare)}</span><label>中国大陆卖家</label></div>
        <div><span>${shareDisplay(greaterShare)}</span><label>大中华区 CN+HK</label></div>
        <div><span>${esc(fmt(stats.unknown_asins || 0))}</span><label>待识别 ASIN</label></div>
      </div>
      ${rows.length ? table(rows, [
        { key: "country_code", label: "国家代码" },
        { key: "country_name", label: "国家/地区" },
        { key: "asin_count", label: "ASIN数" },
        { key: "share_identified_pct", label: "已识别占比", render: (r) => r.share_identified_pct == null ? "—" : `${esc(fmt(r.share_identified_pct))}%` },
      ]) : '<p class="empty compactEmpty">尚未完成任何卖家国家识别；采集结果会自动出现在这里。</p>'}
    </section>
  `;
}

function renderChinaSellerAsins(rows = []) {
  if (!rows.length) return "";
  return `
    <section class="noteBox">
      <h3>已核实中国大陆卖家 ASIN</h3>
      <p class="hint">仅收录能够找到公开企业地址且国家代码为 CN 的卖家；同一卖家的多个 ASIN 分别保留。</p>
      ${table(rows, [
        { key: "asin", label: "ASIN", render: amazonAsinLink },
        { key: "seller_name", label: "Amazon卖家" },
        { key: "business_name", label: "企业名称" },
        { key: "business_address", label: "公开地址", render: (r) => multiLineClip(r.business_address, 3) },
        { key: "country_code", label: "国家", render: () => '<span class="statusBadge ok">CN 中国大陆</span>' },
        { key: "origin_source_url", label: "核验来源", render: (r) => r.origin_source_url ? `<a href="${esc(r.origin_source_url)}" target="_blank" rel="noopener noreferrer">打开来源 ↗</a>` : "" },
      ])}
    </section>
  `;
}

function renderMarketEvaluation(category) {
  const rating = Math.max(0, Math.min(5, Number(category.market_star_rating) || 0));
  const updated = category.market_evaluated_at ? `上次保存：${esc(category.market_evaluated_at)}` : "尚未保存人工评价";
  return `
    <section class="marketEvaluationCard">
      <div class="marketEvaluationHeader">
        <div>
          <h3>市场评价</h3>
          <p>用于粘贴市场分析后的人工结论。该评价独立保存，不覆盖系统机会分。</p>
        </div>
        <div class="marketStarControl">
          <span class="marketStarLabel">人工星级</span>
          <div class="marketStarButtons" role="radiogroup" aria-label="市场评价星级">
            ${[1, 2, 3, 4, 5].map((star) => `<button type="button" class="marketStarButton ${star <= rating ? "selected" : ""}" data-market-star="${star}" role="radio" aria-checked="${star === rating ? "true" : "false"}" aria-label="${star} 星">★</button>`).join("")}
          </div>
          <strong id="marketStarValue">${rating ? `${rating} / 5` : "未评分"}</strong>
        </div>
      </div>
      <form id="categoryMarketEvaluationForm" data-category-id="${esc(category.id)}" data-current-rating="${rating}">
        <input type="hidden" name="market_star_rating" value="${rating || ""}" />
        <textarea name="market_evaluation" maxlength="20000" placeholder="可直接粘贴：市场规模、增长判断、竞争格局、价格机会、进入风险、最终建议……">${esc(category.market_evaluation || "")}</textarea>
        <div class="marketEvaluationFooter">
          <span class="hint">${updated}</span>
          <span id="categoryMarketEvaluationResult" class="hint"></span>
          <button type="submit">保存市场评价</button>
        </div>
      </form>
    </section>
  `;
}

function setMarketEvaluationStars(form, rating) {
  const safeRating = Math.max(1, Math.min(5, Number(rating) || 1));
  const card = form.closest(".marketEvaluationCard") || form;
  form.dataset.currentRating = String(safeRating);
  form.elements.market_star_rating.value = String(safeRating);
  card.querySelectorAll("[data-market-star]").forEach((button) => {
    const star = Number(button.dataset.marketStar);
    button.classList.toggle("selected", star <= safeRating);
    button.setAttribute("aria-checked", star === safeRating ? "true" : "false");
  });
  const label = document.getElementById("marketStarValue");
  if (label) label.textContent = `${safeRating} / 5`;
}

function wireCategoryMarketEvaluation() {
  const form = document.getElementById("categoryMarketEvaluationForm");
  if (!form) return;
  const card = form.closest(".marketEvaluationCard") || form;
  card.querySelectorAll("[data-market-star]").forEach((button) => {
    button.addEventListener("click", () => setMarketEvaluationStars(form, button.dataset.marketStar));
  });
  form.addEventListener("submit", saveCategoryMarketEvaluation);
}

async function saveCategoryMarketEvaluation(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const categoryId = form.dataset.categoryId;
  const result = document.getElementById("categoryMarketEvaluationResult");
  const submitButton = form.querySelector('button[type="submit"]');
  const payload = Object.fromEntries(new FormData(form).entries());
  if (result) result.textContent = "正在保存...";
  if (submitButton) submitButton.disabled = true;
  try {
    const data = await api(`/api/categories/${encodeURIComponent(categoryId)}/market-evaluation`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (state.current_category?.category) Object.assign(state.current_category.category, data);
    if (result) result.textContent = data.market_star_rating ? `已保存 ${data.market_star_rating} 星及评价` : "评价已保存（未评星）";
    await loadCategories();
  } catch (err) {
    if (result) result.textContent = err.message;
  } finally {
    if (submitButton) submitButton.disabled = false;
  }
}

function renderDecisionLayer(decision) {
  if (!decision) return "";
  const difficulty = decision.entry_difficulty || {};
  const conclusion = decision.market_conclusion || {};
  const decisionCache = decision.cache || {};
  const difficultyRows = [
    { item: "Supply chain barrier", score: difficulty.supply_chain_barrier },
    { item: "品牌壁垒", score: difficulty.brand_barrier },
    { item: "内容运营壁垒", score: difficulty.content_operation_barrier },
    { item: "流量壁垒", score: difficulty.traffic_barrier },
  ];
  return `
    <section class="decisionLayer">
      <div class="decisionHeader">
        <div>
          <h3>机会判断</h3>
          <p><strong>当前机会分：${esc(fmt(decision.dynamic_opportunity_score))}</strong> · 数据变化时自动重算，普通打开直接读取缓存</p>
          <p class="hint">判断更新时间：${esc(decisionCache.updated_at || "尚未记录")} · 数据版本：${esc(decisionCache.input_hash || "")}</p>
          <p>${esc(conclusion.summary || "根据销量、价格带、竞争和供应链条件综合判断。")}</p>
        </div>
      </div>
      <div class="decisionGrid">
        <div class="decisionCard">
          <h4>市场结论</h4>
          <ul>
            <li>市场规模：${esc(conclusion.market_size || "")}</li>
            <li>建议动作：${esc(decision.next_action || "")}</li>
            <li>增长趋势：${esc(conclusion.growth_trend || "")}</li>
            <li>竞争程度：${esc(conclusion.competition_degree || "")}</li>
            <li>品牌销量 CR3：${conclusion.brand_cr3_sales == null ? "数据不足" : `${esc(fmt(conclusion.brand_cr3_sales))}%`}</li>
            <li>卖家销量 CR3：${conclusion.seller_cr3_sales == null ? "数据不足" : `${esc(fmt(conclusion.seller_cr3_sales))}%`}</li>
            <li>品牌 Listing CR3：${conclusion.brand_listing_cr3 == null ? "数据不足" : `${esc(fmt(conclusion.brand_listing_cr3))}%`}</li>
            <li>卖家 Listing CR3：${conclusion.seller_listing_cr3 == null ? "数据不足" : `${esc(fmt(conclusion.seller_listing_cr3))}%`}</li>
            <li>主流价格带（按当前有效样品销量）：${esc(conclusion.main_price_band || "未知")}</li>
          </ul>
          <p>${esc(conclusion.summary || "")}</p>
        </div>
        <div class="decisionCard">
          <h4>进入难度 Entry Difficulty</h4>
          <div class="difficultyScore"><span>${esc(fmt(difficulty.overall))}</span><label>/ 5 路 ${esc(difficulty.level || "")}</label></div>
          ${table(difficultyRows, [
            { key: "item", label: "维度" },
            { key: "score", label: "score" },
          ])}
          <p class="hint">${esc(difficulty.calculation_note || "")} ${difficulty.formula_inputs ? `有效样本 ${esc(difficulty.formula_inputs.effective_sample_count || 0)}；品牌销量CR3 ${esc(fmt(difficulty.formula_inputs.brand_cr3_sales))}%；卖家销量CR3 ${esc(fmt(difficulty.formula_inputs.seller_cr3_sales))}%；品牌Listing CR3 ${esc(fmt(difficulty.formula_inputs.brand_listing_cr3))}%；卖家Listing CR3 ${esc(fmt(difficulty.formula_inputs.seller_listing_cr3))}%；Top5 ASIN销量占比 ${esc(fmt(difficulty.formula_inputs.top5_asin_sales))}%` : ""}</p>
        </div>
        <div class="decisionCard">
          <h4>为什么我们能赢</h4>
          <ul>${(decision.why_we_can_win || []).map((item) => `<li>${esc(item)}</li>`).join("")}</ul>
        </div>
        <div class="decisionCard">
          <h4>关键风险</h4>
          ${(decision.key_risks || []).length ? `<ul>${decision.key_risks.map((item) => `<li>${esc(item)}</li>`).join("")}</ul>` : '<p>暂未识别到必须阻断评审的高优先级风险。</p>'}
        </div>
      </div>
    </section>
  `;
}

function renderCategoryUpdateHistory(data) {
  const snapshots = data.update_snapshots || [];
  const logs = data.sales_update_logs || [];
  if (!snapshots.length) return "";
  const latest = snapshots[0] || {};
  const logGroups = logs.reduce((acc, row) => {
    const key = row.row_status || "unknown";
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});
  const groupRows = Object.entries(logGroups).map(([row_status, count]) => ({ row_status, count }));
  return `
    <div class="noteBox">
      <strong>最近 ASIN 数据更新</strong>
      <p>Snapshot ${esc(latest.id)}：保留样品月销量 ${esc(fmt(data.category?.display_monthly_sales || 0))}，月销售额 ${esc(fmt(data.category?.display_monthly_revenue || 0))}；匹配并补齐现有 ASIN ${esc(latest.matched_existing_count || 0)} 个；已剔除跳过 ${esc(latest.updated_excluded_count || 0)} 个；新出现但跳过 ${esc(latest.unmatched_count || 0)} 个；重复/错误 ${esc((latest.duplicate_count || 0) + (latest.error_count || 0))} 个。Top5 / CR4 / 人工状态未自动改变。</p>
      ${table(snapshots, [
        { key: "id", label: "Snapshot" },
        { key: "source_range", label: "范围" },
        { key: "row_count", label: "文件行数" },
        { key: "matched_existing_count", label: "匹配现有" },
        { key: "updated_included_count", label: "常规样本" },
        { key: "updated_excluded_count", label: "已剔除跳过" },
        { key: "unmatched_count", label: "跳过新ASIN" },
        { key: "created_at", label: "时间" },
      ])}
      ${groupRows.length ? table(groupRows, [
        { key: "row_status", label: "最新日志类型" },
        { key: "count", label: "数量" },
      ]) : ""}
    </div>
  `;
}

function renderCategoryMarketSegments(data) {
  const category = data.category || {};
  const rows = data.market_segments || [];
  const supportsAutoClassification = `${category.category_name_en || ""} ${category.category_keywords || ""}`.toLowerCase().includes("exhaust header");
  if (!rows.length && !supportsAutoClassification) return "";
  const columns = [
    { key: "market_segment", label: "二级市场" },
    { key: "asin_count", label: "ASIN数" },
    { key: "monthly_sales", label: "月销量" },
    { key: "monthly_revenue", label: "月销售额" },
    { key: "avg_price", label: "样本均价" },
  ];
  const groupDefinitions = [
    {
      key: "车型/平台专用改装",
      title: "车型 / 平台专用改装",
      hint: "需要按车型、发动机平台或接口尺寸确认适配；优先查看已关联车型和平台标签。",
    },
    {
      key: "通用改装",
      title: "通用改装",
      hint: "通常按尺寸、接口、电压、压力或安装空间选型，不强制关联具体车型平台。",
    },
  ];
  const knownGroups = new Set(groupDefinitions.map((item) => item.key));
  const groupedSections = groupDefinitions.map((definition) => ({
    ...definition,
    rows: rows.filter((row) => row.market_segment_group === definition.key),
  }));
  const ungroupedRows = rows.filter((row) => !knownGroups.has(row.market_segment_group));
  if (ungroupedRows.length) groupedSections.push({
    key: "待整理",
    title: "待整理",
    hint: "历史分类尚未归入统一口径。",
    rows: ungroupedRows,
  });
  return `
    <section class="marketEvaluationCard categorySegmentCard">
      <div class="decisionHeader">
        <div>
          <h3>市场二级分类 / 平台归组</h3>
          <p class="hint">先区分车型/平台专用与通用改装，再查看各组内的产品形态和市场规模。</p>
        </div>
        ${supportsAutoClassification ? `<button type="button" data-action="auto-classify-category" data-category-id="${esc(category.id)}">自动拆分并匹配平台</button>` : ""}
      </div>
      <p id="categoryAutoClassifyResult" class="hint compactHint"></p>
      <div class="categorySegmentGroups">
        ${groupedSections.map((group) => `
          <section class="categorySegmentGroup categorySegmentGroup-${group.key === "通用改装" ? "universal" : "specific"}">
            <div class="categorySegmentGroupHeader">
              <div>
                <h4>${esc(group.title)}</h4>
                <p class="hint">${esc(group.hint)}</p>
              </div>
              <span class="categorySegmentGroupCount">${group.rows.reduce((sum, row) => sum + Number(row.asin_count || 0), 0)} 个 ASIN</span>
            </div>
            ${group.rows.length ? table(group.rows, columns) : '<p class="empty compactEmpty">当前没有该组样品</p>'}
          </section>
        `).join("")}
      </div>
    </section>
  `;
}

async function autoClassifyCategory(categoryId) {
  const result = document.getElementById("categoryAutoClassifyResult");
  const button = document.querySelector('[data-action="auto-classify-category"]');
  if (result) result.textContent = "正在批量识别二级市场并匹配平台...";
  if (button) button.disabled = true;
  try {
    const data = await api(`/api/categories/${encodeURIComponent(categoryId)}/auto-classify`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ apply_platform_links: true }),
    });
    await openCategoryDetail(categoryId, "overview");
    const refreshed = document.getElementById("categoryAutoClassifyResult");
    if (refreshed) refreshed.textContent = `已识别 ${data.classified || 0} 个ASIN，新增 ${data.platform_links_created || 0} 条平台关联。`;
    await loadDashboard();
  } catch (err) {
    if (result) result.textContent = err.message;
  } finally {
    if (button) button.disabled = false;
  }
}

function showCategorySubTab(name) {
  document.querySelectorAll(".categorySubTab").forEach((btn) => btn.classList.toggle("active", btn.dataset.categorySubtab === name));
  document.querySelectorAll(".categoryPane").forEach((pane) => pane.classList.add("hidden"));
  const paneId = {
    overview: "categoryOverviewPane",
    trend: "categoryTrendPane",
    competition: "categoryCompetitionPane",
    price: "categoryPricePane",
    asin: "categoryAsinPane",
  }[name];
  document.getElementById(paneId).classList.remove("hidden");
}

function renderCategoryDetail(data, activeSubtab = "overview") {
  state.current_category = data;
  const c = data.category || {};
  const cr3 = data.sample_cr3_metrics || {};
  const cr4 = data.sample_cr4_metrics || {};
  const concentrationRows = [
    { metric: "ASIN CR3", basis: "月销售额", value: cr3.sample_cr3 },
    { metric: "ASIN CR4", basis: "月销售额", value: cr4.sample_cr4 },
    { metric: "品牌 CR3", basis: "月销量", value: c.brand_cr3_sales },
    { metric: "卖家 CR3", basis: "月销量", value: c.seller_cr3_sales },
    { metric: "品牌 Listing CR3", basis: "有效 ASIN 数量", value: c.brand_listing_cr3 },
    { metric: "卖家 Listing CR3", basis: "有效 ASIN 数量", value: c.seller_listing_cr3 },
  ].map((row) => ({ ...row, value: row.value == null ? "—" : `${fmt(row.value)}%` }));
  const cr4Top4 = (cr4.sample_cr4_top4_asins || []).map((row) => ({
    asin: row.asin,
    monthly_revenue: row.monthly_revenue,
    revenue_share: fmtPercent2(row.revenue_share * 100),
  }));
  const productMatchAsins = new Set((data.product_matches || []).map((row) => String(row.asin || "").toUpperCase()));
  const unlinkedRelatedAsins = (data.related_asins || []).filter((row) => !productMatchAsins.has(String(row.asin || "").toUpperCase()));
  document.getElementById("categoryDetailTitle").textContent = `${c.category_name || "未命名品类"} 详情`;
  document.getElementById("categoryDetailSubtitle").textContent = `${c.category_code || ""} | ${c.category_name_en || ""} | ${c.marketplace || ""} | ${c.source_platform || ""} | ${c.analysis_period || ""} | ${c.status || ""}`;
  const metaForm = document.getElementById("categoryMetadataForm");
  if (metaForm) {
    metaForm.elements.category_code.value = c.category_code || "";
    metaForm.elements.category_name.value = c.category_name || "";
    metaForm.elements.category_name_en.value = c.category_name_en || "";
    metaForm.elements.category_keywords.value = c.category_keywords || "";
    document.getElementById("categoryMetadataResult").textContent = "";
  }
  document.getElementById("categoryOverviewPane").innerHTML = `
    ${renderCategoryUpdateHistory(data)}
    ${renderMarketEvaluation(c)}
    ${renderCategoryMarketSegments(data)}
    ${renderSellerOriginStats(data.seller_origin_stats)}
    ${renderChinaSellerAsins(data.china_seller_asins)}
    ${renderDecisionLayer(data.decision_layer)}
    ${categoryMetricCards(c)}
    <div class="chartGrid">
      ${chartCard("销量趋势", lineChart(data.trend || [], "period", [{ key: "monthly_sales", label: "月销量", color: "#2563eb" }]))}
      ${chartCard("销售额趋势", lineChart(data.trend || [], "period", [{ key: "monthly_revenue", label: "月销售额", color: "#16a34a" }]))}
      ${chartCard("Listing 集中度 Top ASIN", barChart(data.related_asins || [], "asin", "sales_proportion", { limit: 10, percent: true }))}
      ${chartCard("有效样品价格带销量", barChart(data.price_bands || [], "price_band", "sales", { limit: 12 }))}
    </div>
    <div class="noteBox">
      <strong>统一竞争口径</strong>
      <p>${esc(c.competition_metric_note || "统一使用有效保留样本；ASIN集中度按月销售额，品牌/卖家集中度按月销量。")}</p>
      ${table(concentrationRows, [
        { key: "metric", label: "指标" },
        { key: "basis", label: "计算依据" },
        { key: "value", label: "结果" },
      ])}
      <p>${esc(cr3.sample_cr3_note || "")}；${esc(cr4.sample_cr4_note || "")}；有效样本 ${esc(cr4.effective_sample_count || 0)} 个。</p>
      ${table(cr4Top4, [
        { key: "asin", label: "Top4 ASIN" },
        { key: "monthly_revenue", label: "月销售额" },
        { key: "revenue_share", label: "有效样本占比" },
      ])}
    </div>
    <div class="noteBox"><strong>机会判断备注</strong><p>${esc(c.opportunity_notes || "")}</p></div>
  `;
  document.getElementById("categoryTrendPane").innerHTML = `
    <div class="chartGrid">
      ${chartCard("销量趋势", lineChart(data.trend || [], "period", [{ key: "monthly_sales", label: "月销量", color: "#2563eb" }]))}
      ${chartCard("销售额趋势", lineChart(data.trend || [], "period", [{ key: "monthly_revenue", label: "月销售额", color: "#16a34a" }]))}
      ${chartCard("BSR 趋势", lineChart(data.trend || [], "period", [{ key: "avg_bsr", label: "Avg.BSR", color: "#f97316" }]))}
    </div>
    ${table(data.trend || [], [
      { key: "period", label: "周期" },
      { key: "monthly_sales", label: "月销量" },
      { key: "monthly_revenue", label: "月销售额" },
      { key: "avg_bsr", label: "BSR趋势" },
      { key: "avg_price", label: "价格趋势" },
    ])}
  `;
  document.getElementById("categoryCompetitionPane").innerHTML = `
    <div class="noteBox">
      <strong>品牌销售额市占率</strong>
      <p>计算公式：品牌月销售额合计 ÷ 当前品类有效保留样品月销售额合计。当前分母为 $${esc(fmt(c.effective_sample_revenue || 0))}，共 ${esc(fmt(c.effective_sample_count || 0))} 个有效样品；品牌按销售额市占率从高到低排列。</p>
    </div>
    <div class="chartGrid">
      ${chartCard("品牌销售额市占率 Top10", barChart(data.brands || [], "brand", "revenue_market_share", { limit: 10, percent: true }))}
      ${chartCard("卖家销售额占比 Top10", barChart(data.sellers || [], "seller_name", "revenue_market_share", { limit: 10, percent: true }))}
      ${chartCard("Top Brand 销售额", barChart(data.brands || [], "brand", "monthly_revenue", { limit: 10 }))}
      ${chartCard("Top Seller 销售额", barChart(data.sellers || [], "seller_name", "monthly_revenue", { limit: 10 }))}
    </div>
    <h3>品牌销售额市占率 / Brand Revenue Market Share</h3>
    ${table(data.brands || [], [
      { key: "ranking", label: "排名" },
      { key: "brand", label: "品牌" },
      { key: "products", label: "有效ASIN数" },
      { key: "monthly_sales", label: "月销量" },
      { key: "monthly_revenue", label: "品牌月销售额" },
      { key: "revenue_market_share", label: "销售额市占率", render: (r) => fmtRatioPercent2(r.revenue_market_share) },
      { key: "sales_proportion", label: "销量占比（参考）", render: (r) => fmtRatioPercent2(r.sales_proportion) },
      { key: "avg_price", label: "均价" },
    ])}
    <h3>Top Seller / Seller Concentration</h3>
    ${table(data.sellers || [], [
      { key: "ranking", label: "排名" },
      { key: "seller_name", label: "卖家" },
      { key: "products", label: "products" },
      { key: "monthly_sales", label: "月销量" },
      { key: "sales_proportion", label: "销量占比", render: (r) => fmtRatioPercent2(r.sales_proportion) },
      { key: "monthly_revenue", label: "月销售额" },
      { key: "revenue_proportion", label: "销售额占比", render: (r) => fmtRatioPercent2(r.revenue_proportion) },
    ])}
  `;
  document.getElementById("categoryPricePane").innerHTML = `
    <div class="chartGrid">
      ${chartCard("有效样品价格带销量", barChart(data.price_bands || [], "price_band", "sales", { limit: 12 }))}
      ${chartCard("有效样品价格带销售额", barChart(data.price_bands || [], "price_band", "monthly_revenue", { limit: 12 }))}
      ${chartCard("有效样品价格带商品数", barChart(data.price_bands || [], "price_band", "products", { limit: 12 }))}
      ${chartCard("有效样品价格带销售额占比", barChart(data.price_bands || [], "price_band", "revenue_proportion", { limit: 12, percent: true }))}
    </div>
    ${table(data.price_bands || [], [
      { key: "price_band", label: "价格区间" },
      { key: "sales", label: "sales" },
      { key: "monthly_revenue", label: "月销售额" },
      { key: "products", label: "商品数量" },
      { key: "sales_proportion", label: "销量占比", render: (r) => fmtRatioPercent2(r.sales_proportion) },
      { key: "revenue_proportion", label: "销售额占比", render: (r) => fmtRatioPercent2(r.revenue_proportion) },
    ])}
  `;
  const reportProductMatches = (data.product_matches || []).filter((row) => String(row.category_match_type || "").includes("报告") || row.ranking != null && row.ranking !== "");
  const candidateProductMatches = (data.product_matches || []).filter((row) => !reportProductMatches.includes(row));
  const productMatchColumns = [
      { key: "asin", label: "ASIN", render: amazonAsinLink },
      { key: "ranking", label: "榜单排名", render: (r) => r.ranking == null || r.ranking === "" ? "未排序" : esc(r.ranking) },
      { key: "sample_bucket", label: "样本层级", render: (r) => r.sample_bucket ? `<span class="statusBadge ${r.sample_bucket === "Top5候选" ? "ok" : "warn"}">${esc(r.sample_bucket)}</span>` : "" },
      { key: "amazon_title", label: "Amazon标题", render: (r) => multiLineClip(r.amazon_title, 4) },
      { key: "brand", label: "品牌" },
      { key: "display_monthly_sales", label: "月销量", render: (r) => esc(fmt(r.display_monthly_sales ?? r.monthly_sales)) },
      { key: "display_monthly_revenue", label: "月销售额", render: (r) => esc(fmt(r.display_monthly_revenue ?? r.monthly_revenue)) },
      { key: "asin_monthly_sales", label: "报告/候选月销量" },
      { key: "asin_monthly_revenue", label: "报告/候选月销售额" },
      { key: "display_price", label: "价格", render: (r) => esc(fmt(r.display_price ?? r.price)) },
      { key: "category_match_type", label: "关联方式" },
      { key: "category_match_keyword", label: "关键词" },
      { key: "_detail", label: "详情" },
      { key: "_actions", label: "趋势" },
  ];
  document.getElementById("categoryAsinPane").innerHTML = `
    <form class="categoryManualAsinForm" data-category-id="${esc(c.id)}">
      <input name="asin" placeholder="手动加入 ASIN 到当前品类" autocomplete="off" />
      <button type="submit">加入品类</button>
      <span class="hint compactHint">用于 Market 样本太小、你人工确认需要保留的 ASIN。</span>
    </form>
    <div class="chartGrid">
      ${chartCard("Listing 销量占比", barChart(data.related_asins || [], "asin", "sales_proportion", { limit: 12, percent: true }))}
      ${chartCard("Listing 销售额占比", barChart(data.related_asins || [], "asin", "revenue_proportion", { limit: 12, percent: true }))}
    </div>
    <h3>已在产品库中关联</h3>
    <details class="asinGroup" open>
      <summary><strong>报告样本</strong><span>${esc(reportProductMatches.length)} 个 ASIN</span></summary>
      ${table(reportProductMatches, productMatchColumns)}
    </details>
    <details class="asinGroup" open>
      <summary><strong>产品库候选</strong><span>${esc(candidateProductMatches.length)} 个 ASIN</span></summary>
      ${table(candidateProductMatches, productMatchColumns)}
    </details>
    <h3>报告内 ASIN 排行（Top5候选在前，其它沉底参考）</h3>
    ${table(data.related_asins || [], [
      { key: "sample_bucket", label: "样本层级", render: (r) => `<span class="statusBadge ${r.sample_bucket === "Top5候选" ? "ok" : "warn"}">${esc(r.sample_bucket || "沉底参考")}</span>` },
      { key: "bsr_rank", label: "BSR排名", render: (r) => {
        const isMarketOnly = String(r.sample_source || "").toLowerCase() === "market" || String(r.sample_status || "").includes("Market-only");
        return esc(r.bsr_rank ?? (isMarketOnly ? "" : (r.ranking ?? "")));
      } },
      { key: "market_rank", label: "Market排名" },
      { key: "sample_status", label: "匹配状态", render: (r) => {
        const status = String(r.sample_status || "");
        if (!status) return "";
        const cls = status.includes("缺失") ? "danger" : status.includes("Market-only") ? "warn" : "ok";
        return `<span class="statusBadge ${cls}">${esc(status)}</span>`;
      } },
      { key: "asin", label: "ASIN", render: amazonAsinLink },
      { key: "market_segment", label: "二级市场", render: (r) => clippedText(r.market_segment || "待分类", 30) },
      { key: "market_segment_group", label: "平台归组", render: (r) => clippedText(r.market_segment_group, 28) },
      { key: "sample_quality_status", label: "样本判断", render: sampleQualityBadge },
      { key: "sample_quality_reason", label: "判断原因", render: (r) => clippedText(r.sample_quality_reason, 52) },
      { key: "brand", label: "品牌" },
      { key: "product_title", label: "标题", render: (r) => multiLineClip(r.product_title, 4) },
      { key: "bullet_points", label: "Bullet摘要", render: (r) => multiLineClip(r.bullet_points, 3) },
      { key: "product_overview", label: "Overview", render: (r) => multiLineClip(r.product_overview, 2) },
      { key: "display_monthly_sales", label: "月销量", render: (r) => esc(fmt(r.display_monthly_sales ?? r.monthly_sales)) },
      { key: "display_monthly_revenue", label: "月销售额", render: (r) => esc(fmt(r.display_monthly_revenue ?? r.monthly_revenue)) },
      { key: "display_price", label: "价格", render: (r) => esc(fmt(r.display_price ?? r.price)) },
      { key: "seller", label: "卖家" },
      { key: "country_code", label: "卖家国家", render: (r) => r.country_code ? `<span class="statusBadge ${r.country_code === "CN" ? "ok" : "warn"}">${esc(r.country_code)} ${esc(r.country_name || "")}</span>` : '<span class="hint">待识别</span>' },
      { key: "relation_status", label: "relation_status" },
      { key: "_asin_actions", label: "_asin_actions", render: (r) => `<div class="tableActionGroup">
        <button class="secondary" data-action="category-asin" data-category-id="${esc(c.id)}" data-asin="${esc(r.asin)}" data-asin-action="ignore">忽略</button>
        <button class="secondary" data-action="category-asin" data-category-id="${esc(c.id)}" data-asin="${esc(r.asin)}" data-asin-action="competitor_reference">竞品参考</button>
        <button class="danger" data-action="category-asin" data-category-id="${esc(c.id)}" data-asin="${esc(r.asin)}" data-asin-action="remove_sample">剔除样本</button>
        <button class="secondary" data-action="category-detail-asin" data-asin="${esc(r.asin)}">查看详情</button>
      </div>` },
    ])}
  `;
  document.querySelectorAll('[data-action="category-asin"]').forEach((btn) => {
    btn.addEventListener("click", () => updateCategoryAsin(btn.dataset.categoryId, btn.dataset.asin, btn.dataset.asinAction));
  });
  document.querySelector(".categoryManualAsinForm")?.addEventListener("submit", manualAddCategoryAsin);
  wireCategoryMarketEvaluation();
  document.querySelector('[data-action="auto-classify-category"]')?.addEventListener("click", (event) => autoClassifyCategory(event.currentTarget.dataset.categoryId));
  document.querySelectorAll('[data-action="category-detail-asin"]').forEach((btn) => {
    btn.addEventListener("click", () => openProductDetail(btn.dataset.asin));
  });
  wireDetailButtons();
  wireAnalyzeButtons();
  showCategorySubTab(activeSubtab);
}

async function loadCategories() {
  const [data, sellerOriginSummary] = await Promise.all([
    api("/api/categories"),
    api("/api/seller-origins/summary").catch(() => null),
  ]);
  state.categories = data.items || [];
  state.seller_origin_summary = sellerOriginSummary;
  renderCategoryLibrary();
}

async function uploadCategoryReport() {
  const input = document.getElementById("categoryFileInput");
  if (!input.files.length) return alert("Please complete the required field.");
  const fd = new FormData();
  fd.append("file", input.files[0]);
  document.getElementById("categoryUploadResult").textContent = "正在导入品类市场报告...";
  try {
    const data = await api("/api/categories/upload", { method: "POST", body: fd });
    document.getElementById("categoryUploadResult").textContent = JSON.stringify(data, null, 2);
    input.value = "";
    await loadDashboard();
    showTab("categories");
  } catch (err) {
    document.getElementById("categoryUploadResult").textContent = err.message;
  }
}

async function createManualCategory(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  const result = document.getElementById("categoryCreateResult");
  if (result) result.textContent = "正在新建品类...";
  try {
    const data = await api("/api/categories", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    form.reset();
    if (result) result.textContent = `已新建 ${data.category_code || ""}，正在打开详情页...`;
    await loadDashboard();
    await openCategoryDetail(data.category_id, "asin");
  } catch (err) {
    if (result) result.textContent = err.message;
  }
}

async function openCategoryDetail(categoryId, activeSubtab = "overview") {
  const data = await api(`/api/categories/${encodeURIComponent(categoryId)}`);
  renderCategoryDetail(data, activeSubtab);
  showTab("categoryDetail");
}

async function saveCategoryMetadata(event) {
  event.preventDefault();
  const categoryId = state.current_category?.category?.id;
  if (!categoryId) return alert("Please complete the required field.");
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  const result = document.getElementById("categoryMetadataResult");
  if (result) result.textContent = "正在保存...";
  try {
    await api(`/api/categories/${encodeURIComponent(categoryId)}/metadata`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (result) result.textContent = "已保存";
    await loadDashboard();
    await openCategoryDetail(categoryId, document.querySelector(".categorySubTab.active")?.dataset.categorySubtab || "overview");
  } catch (err) {
    if (result) result.textContent = err.message;
  }
}

async function updateCurrentCategorySamples() {
  const categoryId = state.current_category?.category?.id;
  if (!categoryId) return alert("Please complete the required field.");
  const input = document.getElementById("categorySampleUpdateInput");
  const resultBox = document.getElementById("categorySampleUpdateResult");
  if (!input?.files?.length) return alert("请选择要更新到当前品类的 ASIN 数据 Excel。");
  const fd = new FormData();
  fd.append("file", input.files[0]);
  resultBox.textContent = "正在按 ASIN 匹配，补齐字段并更新数据...";
  try {
    const data = await api(`/api/categories/${encodeURIComponent(categoryId)}/samples/update`, {
      method: "POST",
      body: fd,
    });
    const r = data.result || {};
    resultBox.textContent = [
      `更新完成：文件行数 ${r.row_count || 0}`,
      `已匹配并补齐现有 ASIN：${r.matched_existing_count || 0}`,
      `其中 included/watch/pending 样本：${r.updated_included_count || 0}`,
      `其中 excluded/rejected 样本：${r.updated_excluded_count || 0}（已跳过，不更新数据、不参与评分）`,
      `文件中新出现但当前品类不存在，已跳过：${r.unmatched_count || 0}`,
      `重复/无效/错误：${(r.duplicate_count || 0) + (r.error_count || 0)}`,
      "本次更新没有改变 Top5 / CR4 / 人工状态。",
    ].join("\n");
    input.value = "";
    await loadDashboard();
    await openCategoryDetail(categoryId, document.querySelector(".categorySubTab.active")?.dataset.categorySubtab || "asin");
  } catch (err) {
    resultBox.textContent = err.message;
  }
}

function marketOverlaySummary(result) {
  const r = result || {};
  return [
    `BSR样本数：${r.bsr_sample_count || 0}`,
    `Market样本数：${r.market_sample_count || 0}`,
    `匹配成功：${r.matched_count || 0}`,
    `BSR缺Market：${r.bsr_missing_market_count || 0}`,
    `Market-only：${r.market_only_count || 0}`,
    `已剔除跳过：${r.skipped_excluded_count || 0}`,
    `重复ASIN：${r.duplicate_count || 0}`,
    `匹配率：${r.match_rate == null ? "暂无" : `${r.match_rate}%`}`,
  ].join("\n");
}

async function previewMarketOverlay() {
  const categoryId = state.current_category?.category?.id;
  if (!categoryId) return alert("Please complete the required field.");
  const input = document.getElementById("categoryMarketOverlayInput");
  const resultBox = document.getElementById("categoryMarketOverlayResult");
  if (!input?.files?.length) return alert("请选择 Market Analysis Excel。");
  const fd = new FormData();
  fd.append("file", input.files[0]);
  resultBox.textContent = "正在预览 Market Analysis 匹配结果...";
  try {
    const data = await api(`/api/categories/${encodeURIComponent(categoryId)}/market/preview`, {
      method: "POST",
      body: fd,
    });
    resultBox.textContent = [`预览完成：`, marketOverlaySummary(data.result)].join("\n");
  } catch (err) {
    resultBox.textContent = err.message;
  }
}

async function importMarketOverlay() {
  const categoryId = state.current_category?.category?.id;
  if (!categoryId) return alert("Please complete the required field.");
  const input = document.getElementById("categoryMarketOverlayInput");
  const resultBox = document.getElementById("categoryMarketOverlayResult");
  if (!input?.files?.length) return alert("请选择 Market Analysis Excel。");
  const fd = new FormData();
  fd.append("file", input.files[0]);
  resultBox.textContent = "正在按 ASIN 导入 Market Analysis 补充数据...";
  try {
    const data = await api(`/api/categories/${encodeURIComponent(categoryId)}/market/import`, {
      method: "POST",
      body: fd,
    });
    resultBox.textContent = [`导入完成：`, marketOverlaySummary(data.result)].join("\n");
    input.value = "";
    await loadDashboard();
    await openCategoryDetail(categoryId, document.querySelector(".categorySubTab.active")?.dataset.categorySubtab || "asin");
  } catch (err) {
    resultBox.textContent = err.message;
  }
}

async function updateAllAmazonInfo() {
  const result = document.getElementById("productLibraryUpdateResult");
  result.textContent = "Updating Amazon info for all ASINs...";
  try {
    const data = await api("/api/amazon-url/bulk", { method: "POST" });
    const warningItems = (data.items || []).filter((item) => item.warning);
    const lines = [
      `Done: total ${data.total} ASIN, updated ${data.updated}, warnings ${data.warnings}.`,
      ...warningItems.slice(0, 8).map((item) => `${item.asin}: ${item.warning}`),
    ];
    if (warningItems.length > 8) lines.push(`${warningItems.length - 8} warnings not shown.`);
    result.textContent = lines.join("\n");
    await loadDashboard();
  } catch (err) {
    result.textContent = err.message;
  }
}

async function updateCategoryAsin(categoryId, asin, action) {
  const activeSubtab = document.querySelector(".categorySubTab.active")?.dataset.categorySubtab || "asin";
  if (action === "remove_sample") {
    const ok = confirm(`Remove ${asin} from this category sample?`);
    if (!ok) return;
  }
  await api(`/api/categories/${encodeURIComponent(categoryId)}/asin/${encodeURIComponent(asin)}/action`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  });
  await loadDashboard();
  await openCategoryDetail(categoryId, activeSubtab);
}

async function manualAddCategoryAsin(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const categoryId = form.dataset.categoryId;
  const input = form.elements.asin;
  const asin = extractAsinFromInput(input?.value);
  if (!categoryId || !asin || asin.length !== 10) {
    return alert("请粘贴有效 ASIN。");
  }
  try {
    await api("/api/amazon-url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ asin }),
    });
  } catch (err) {
    console.warn("Amazon 基础信息暂未获取成功，继续加入品类", err);
  }
  await api(`/api/categories/${encodeURIComponent(categoryId)}/asin/${encodeURIComponent(asin)}/manual-add`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  if (input) input.value = "";
  await loadDashboard();
  await openCategoryDetail(categoryId, "asin");
}

function renderFiles() {
  document.getElementById("fileTable").innerHTML = table(state.files || [], [
    { key: "file_name", label: "截图" },
    { key: "file_type", label: "类型" },
    { key: "size_bytes", label: "大小" },
    { key: "imported_at", label: "导入时间" },
  ]);
}

function renderUploadTables() {
  document.getElementById("ocrTable").innerHTML = table(state.ocr || [], [
    { key: "file_name", label: "截图" },
    { key: "text_count", label: "识别行数" },
    { key: "avg_confidence", label: "avg_confidence" },
    { key: "asins", label: "识别ASIN" },
    { key: "prices", label: "prices" },
    { key: "bsr_values", label: "bsr_values" },
  ]);
}

function visibleProductLibraryRows() {
  return (state.product_library || []).filter((row) => row.is_product_library_visible === true || Number(row.is_product_library_visible) === 1);
}

function renderProductCategoryOptions() {
  const select = document.getElementById("productLibraryCategorySelect");
  if (!select) return;
  const previous = select.value;
  const categories = [...new Set(visibleProductLibraryRows()
    .map((row) => String(row.category_path || "").trim())
    .filter(Boolean))].sort((a, b) => a.localeCompare(b));
  select.innerHTML = `<option value="">全部 Amazon 品类</option>` + categories
    .map((category) => `<option value="${esc(category)}">${esc(category)}</option>`)
    .join("");
  if (categories.includes(previous)) select.value = previous;
}

function renderProductLibrary() {
  renderProductCategoryOptions();
  const selectedCategory = (document.getElementById("productLibraryCategorySelect")?.value || "").trim();
  const q = (document.getElementById("productLibraryTextFilter")?.value || "").trim().toUpperCase();
  const rows = visibleProductLibraryRows().filter((row) => {
    if (selectedCategory && String(row.category_path || "") !== selectedCategory) return false;
    if (!q) return true;
    return ["asin", "amazon_title", "brand", "modification_lane", "category_summary", "platform_summary"].some((key) =>
      String(row[key] || "").toUpperCase().includes(q)
    );
  });
  const summary = document.getElementById("productLibrarySummary");
  if (summary) {
    const visibleAsins = new Set(rows.map((row) => String(row.asin || "").trim().toUpperCase()).filter(Boolean)).size;
    summary.innerHTML = [
      `<span>已录入产品：<strong>${esc(state.counts?.visible_product_library_asins || 0)}</strong></span>`,
      `<span>当前筛选：<strong>${esc(visibleAsins)}</strong></span>`,
      `<span>样品池 ASIN：<strong>${esc(state.counts?.category_sample_asins || 0)}</strong></span>`,
      `<span>待补标题：<strong>${esc(state.counts?.incomplete_explicit_product_asins || 0)}</strong></span>`,
      `<span>已隐藏样品/适配线索：<strong>${esc(state.counts?.sample_or_fitment_only_asins || 0)}</strong></span>`,
    ].join("");
  }
  const productColumns = [
    { key: "asin", label: "ASIN", render: amazonAsinLink },
    { key: "custom_name", label: "custom_name" },
    { key: "amazon_title", label: "Amazon标题", render: (r) => multiLineClip(r.amazon_title, 3) },
    { key: "brand", label: "品牌" },
    { key: "category_path", label: "Amazon品类", render: (r) => multiLineClip(r.category_path, 2) },
    { key: "modification_lane", label: "改装赛道" },
    { key: "vehicle_fitment", label: "适配车型" },
    { key: "platform_summary", label: "关联平台", render: (r) => multiLineClip(r.platform_summary, 2) },
    { key: "monthly_sales", label: "月销量" },
    { key: "monthly_revenue", label: "月销售额" },
    { key: "small_bsr", label: "小类BSR" },
    { key: "price", label: "价格" },
    { key: "category_summary", label: "关联品类", render: (r) => multiLineClip(r.category_summary, 2) },
    { key: "_detail", label: "详情" },
  ];
  const categoryGroups = groupRows(rows, productCategoryGroupName);
  const platformGroups = groupRows(rows.filter((row) => productPlatformGroupName(row)), productPlatformGroupName);
  document.getElementById("productLibraryTable").innerHTML = rows.length ? [
    renderProductGroups("按品类分组", categoryGroups, productColumns, 5),
    renderProductGroups("按平台分组", platformGroups, productColumns, 5),
  ].join("") : '<div class="empty">暂无数据</div>';
  wireDetailButtons();
  const textEntryTable = document.getElementById("textEntryTable");
  if (textEntryTable) {
    const sampleAsins = new Set(visibleProductLibraryRows().map((row) => String(row.asin || "").toUpperCase()));
    const visibleTextEntries = (state.text_entries || []).filter((row) => sampleAsins.has(String(row.asin || "").toUpperCase()));
    textEntryTable.innerHTML = table(visibleTextEntries, [
      { key: "asin", label: "ASIN" },
      { key: "title", label: "标题" },
      { key: "brand", label: "品牌" },
      { key: "fitment_years", label: "适配年份" },
      { key: "fitment_models", label: "适配车型" },
      { key: "replace_part_numbers", label: "替换编号" },
      { key: "created_at", label: "时间" },
    ]);
  }
}

function renderBrandLibrary() {
  const grouped = new Map();
  (state.product_library || []).forEach((row) => {
    const brand = row.brand || "Unknown";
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
    { key: "monthly_sales", label: "月销量" },
    { key: "monthly_revenue", label: "月销售额" },
    { key: "avg_score", label: "机会分" },
  ]);
}

function rankingColumns(mode) {
  if (mode === "category_sales") {
    return [
      { key: "category", label: "品类/赛道" },
      { key: "asin_count", label: "ASIN数" },
      { key: "monthly_sales", label: "月销量" },
      { key: "monthly_revenue", label: "月销售额" },
      { key: "avg_score", label: "机会分" },
    ];
  }
  if (mode === "vehicle") {
    return [
      { key: "vehicle_fitment", label: "车型/适配范围" },
      { key: "asin_count", label: "ASIN?" },
      { key: "monthly_sales", label: "月销量" },
      { key: "vehicle_score", label: "车型机会系数" },
    ];
  }
  return [
    { key: "opportunity_score", label: "总分" },
    { key: "profit_score", label: "profit_score" },
    { key: "seller_competition_score", label: "seller_competition_score" },
    { key: "keyword_score", label: "关键词分" },
    { key: "asin", label: "ASIN" },
    { key: "custom_name", label: "custom_name" },
    { key: "title", label: "标题", render: (r) => clippedText(r.title, 64) },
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

function monthTick(value) {
  const match = String(value || "").match(/^(?:19|20)\d{2}[-/.年]\s*(1[0-2]|0?[1-9])(?:\D|$)/);
  return match ? match[1].padStart(2, "0") : "";
}

function quarterMonthTicks(values) {
  const quarterMonths = new Set(["03", "06", "09", "12"]);
  const quarterly = values.filter((item) => quarterMonths.has(monthTick(item.x || item)));
  return quarterly.length ? quarterly : values;
}

function axisTickLabel(value, options = {}) {
  if (!options.monthOnlyTicks) return value;
  const month = monthTick(value);
  return month ? `${month}月` : value;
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

  const gridVals = options.bsr ? [1, 10, 100, 1000, 10000, 100000].filter((v) => v >= yMin && v <= yMax) : [0.25, 0.5, 0.75, 1].map((ratio) => yMin + ratio * (yMax - yMin));
  const grid = gridVals.map((v) => {
    const y = yFor(v);
    const label = v >= 1000 ? `${fmt(v / 1000)}k` : fmt(Math.round(v));
    return `<line x1="${padL}" x2="${width - padR}" y1="${y}" y2="${y}" class="chartGridLine" />
      <text x="8" y="${y + 4}" class="axisLabel">${options.bsr ? "Top " : ""}${label}</text>`;
  }).join("");

  const paths = pointsBySeries.map((series) => {
    const coords = series.points.map((p, i) => ({ ...p, xPos: xFor(i, series.points.length), yPos: yFor(p.y) }));
    const poly = coords.map((p) => `${p.xPos},${p.yPos}`).join(" ");
    const circles = coords.map((p) => `<circle cx="${p.xPos}" cy="${p.yPos}" r="${options.bsr ? 3 : 4}" fill="${series.color}"><title>${esc(series.name)} | ${esc(p.row[xKey])}: ${esc(p.row[yKey])}</title></circle>`).join("");
    return `<polyline fill="none" stroke="${series.color}" stroke-width="${options.bsr ? 2.4 : 3}" points="${poly}" />${circles}`;
  }).join("");
  const firstSeries = pointsBySeries[0] || { points: [] };
  const labelStep = Math.max(Math.ceil(firstSeries.points.length / 8), 1);
  const labelPoints = options.monthOnlyTicks
    ? quarterMonthTicks(firstSeries.points)
    : firstSeries.points.filter((p, i) => {
      const month = String(p.x || "").slice(5, 7);
      const prevYear = i > 0 ? String(firstSeries.points[i - 1].x || "").slice(0, 4) : "";
      const year = String(p.x || "").slice(0, 4);
      return i % labelStep === 0 || i === firstSeries.points.length - 1 || year !== prevYear || ["03", "06", "09", "12"].includes(month);
    });
  const xLabels = labelPoints.map((p, i, arr) => {
      const originalIndex = firstSeries.points.indexOf(p);
      return `<text x="${xFor(originalIndex, firstSeries.points.length)}" y="${height - 12}" text-anchor="${i === 0 ? "start" : i === arr.length - 1 ? "end" : "middle"}" class="axisLabel">${esc(axisTickLabel(p.x, options))}</text>`;
    }).join("");
  const legend = pointsBySeries.map((s) => `<span class="legendSwatch" style="background:${s.color}"></span>${esc(s.name)}`).join(" ");
  const caption = options.bsr
    ? `BSR\u6392\u540d\u8d8a\u5c0f\u8d8a\u597d\uff1b\u56fe\u4e2d\u8d8a\u9760\u4e0a\u4ee3\u8868\u6392\u540d\u8d8a\u9760\u524d\u3002\u8303\u56f4 ${fmt(Math.round(min))} - ${fmt(Math.round(max))}`
    : `${esc(options.caption || "月度时间线")}：范围 ${fmt(min)} - ${fmt(max)}，共 ${maxLen} 个月`;
  return `<div class="chartLegend">${legend}</div><div class="chartCaption">${caption}</div><svg class="spark ${options.bsr ? 'bsrSpark' : ''}" viewBox="0 0 ${width} ${height}">
    ${grid}
    ${paths}
    ${xLabels}
  </svg>`;
}

function buildBarSvg(seriesList, xKey, yKey, options = {}) {
  const series = seriesList.filter((s) => (s.rows || []).some((row) => Number(row[yKey]) > 0));
  if (!series.length) return '<div class="empty">No revenue data</div>';
  const width = 820, height = 250, padL = 62, padR = 18, padT = 22, padB = 42;
  const allValues = series.flatMap((s) => (s.rows || []).map((row) => Number(row[yKey] || 0))).filter((v) => Number.isFinite(v) && v >= 0);
  const max = Math.max(...allValues, 1);
  const periods = [...new Set(series.flatMap((s) => (s.rows || []).map((row) => row[xKey]).filter(Boolean)))].sort();
  const xStep = (width - padL - padR) / Math.max(periods.length, 1);
  const barW = Math.max(4, Math.min(18, (xStep * 0.72) / Math.max(series.length, 1)));
  const yFor = (value) => height - padB - (Number(value || 0) / max) * (height - padT - padB);
  const grid = [0.25, 0.5, 0.75, 1].map((ratio) => {
    const y = height - padB - ratio * (height - padT - padB);
    const value = max * ratio;
    const prefix = options.currency === false ? "" : "$";
    const label = value >= 1000000
      ? `${prefix}${fmt(Math.round(value / 10000) / 100)}M`
      : value >= 1000
        ? `${prefix}${fmt(Math.round(value / 1000))}k`
        : `${prefix}${fmt(Math.round(value))}`;
    return `<line x1="${padL}" x2="${width - padR}" y1="${y}" y2="${y}" class="chartGridLine" />
      <text x="${padL - 8}" y="${y + 4}" text-anchor="end" class="axisLabel">${esc(label)}</text>`;
  }).join("");
  const yearList = [...new Set(periods.map((period) => String(period).slice(0, 4)).filter(Boolean))];
  const yearColors = new Map(yearList.map((year, index) => [year, colors[index % colors.length]]));
  const bars = series.map((s, si) => {
    const color = colors[si % colors.length];
    const byPeriod = new Map((s.rows || []).map((row) => [row[xKey], row]));
    return periods.map((period, pi) => {
      const row = byPeriod.get(period) || {};
      const value = Number(row[yKey] || 0);
      const x = padL + pi * xStep + (xStep - barW * series.length) / 2 + si * barW;
      const y = yFor(value);
      const h = height - padB - y;
      const barColor = options.colorByYear && series.length === 1 ? (yearColors.get(String(period).slice(0, 4)) || color) : color;
      return `<rect x="${x}" y="${y}" width="${barW}" height="${Math.max(0, h)}" fill="${barColor}" rx="2"><title>${esc(s.name)} | ${esc(period)}: ${fmt(value)}</title></rect>`;
    }).join("");
  }).join("");
  const labelPeriods = options.monthOnlyTicks
    ? quarterMonthTicks(periods)
    : periods.filter((_p, i) => i % Math.ceil(Math.max(periods.length / 8, 1)) === 0);
  const labels = labelPeriods.map((period) => {
    const i = periods.indexOf(period);
    return `<text x="${padL + i * xStep + xStep / 2}" y="${height - 13}" text-anchor="middle" class="axisLabel">${esc(axisTickLabel(period, options))}</text>`;
  }).join("");
  const legend = options.colorByYear && series.length === 1
    ? yearList.map((year) => `<span class="legendSwatch" style="background:${yearColors.get(year)}"></span>${esc(year)}`).join(" ")
    : series.map((s, i) => `<span class="legendSwatch" style="background:${colors[i % colors.length]}"></span>${esc(s.name)}`).join(" ");
  return `<div class="chartLegend">${legend}</div><div class="chartCaption">${esc(options.caption || "每个月只显示一根柱；悬停可看具体数值。")}</div><svg class="spark revenueSpark" viewBox="0 0 ${width} ${height}">${grid}${bars}${labels}</svg>`;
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
      bsr_score: fmt(score.bsr_score),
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

const fitmentTypeLabels = {
  vehicle_specific: "具体车型适配",
  engine_platform: "发动机平台适配",
  universal: "通用适配",
  brand_or_product_term: "品牌/产品词",
  unknown: "待人工确认",
};

function renderFitmentSuggestion(detail) {
  const host = document.getElementById("fitmentSuggestionBox");
  if (!host) return;
  const suggestion = detail.fitment_suggestion || {};
  const type = suggestion.fitment_type || "unknown";
  const engines = suggestion.candidate_engines || [];
  const reasons = suggestion.reasons || [];
  const confidence = Number(suggestion.confidence || 0);
  const confirmedFitments = detail.fitments || [];
  const compact = (value) => String(value || "").toLowerCase().replace(/[^a-z0-9]+/g, "");
  const isNoise = (row) => {
    const model = compact(row.model || row.extracted_model);
    return !model || ["note", "notes", "only", "fitment", "compatible"].includes(model) || /^\d{1,3}$/.test(model);
  };
  const isCovered = (row) => confirmedFitments.some((fitment) => {
    const brand = compact(row.brand || row.standard_make || row.extracted_make);
    const model = compact(row.model || row.standard_model || row.extracted_model);
    const fitmentBrand = compact(fitment.vehicle_brand || fitment.brand);
    const fitmentModel = compact(fitment.vehicle_model || fitment.model);
    const start = Number(row.year_start || row.extracted_year_start || 0);
    const end = Number(row.year_end || row.extracted_year_end || start || 0);
    const fitmentStart = Number(fitment.year_start || fitment.vehicle_year_start || 0);
    const fitmentEnd = Number(fitment.year_end || fitment.vehicle_year_end || fitmentStart || 0);
    const yearsOverlap = !start || !fitmentStart || (start <= fitmentEnd && end >= fitmentStart);
    return brand === fitmentBrand && model === fitmentModel && yearsOverlap;
  });
  const vehicles = (suggestion.candidate_vehicles || []).filter((row) => !isNoise(row));
  const pendingVehicles = vehicles.filter((row) => !isCovered(row));
  const evidenceMap = new Map();
  (detail.fitment_evidence || []).filter((row) => !isNoise(row)).forEach((row) => {
    const key = [compact(row.standard_make || row.extracted_make), compact(row.standard_model || row.extracted_model), row.extracted_year_start || "", row.extracted_year_end || "", compact(row.engine_platform || row.extracted_engine)].join("|");
    if (evidenceMap.has(key)) {
      evidenceMap.get(key).source_count += 1;
    } else {
      evidenceMap.set(key, { ...row, source_count: 1 });
    }
  });
  const evidenceRows = [...evidenceMap.values()].map((row) => ({ ...row, covered: isCovered(row) }));
  const pendingEvidence = evidenceRows.filter((row) => !row.covered && !["confirmed", "rejected"].includes(row.status));
  const pendingKeys = new Set([
    ...pendingVehicles.map((row) => [compact(row.brand), compact(row.model), row.year_start || "", row.year_end || ""].join("|")),
    ...pendingEvidence.map((row) => [compact(row.standard_make || row.extracted_make), compact(row.standard_model || row.extracted_model), row.extracted_year_start || "", row.extracted_year_end || ""].join("|")),
  ]);
  const pendingCount = pendingKeys.size;
  const hasPending = pendingCount > 0;
  const summaryText = hasPending
    ? `${pendingCount} 个未处理候选，展开后确认`
    : confirmedFitments.length
      ? `已关联 ${confirmedFitments.length} 条；重复证据已合并，无需处理`
      : "暂无需要处理的适配候选";
  const statusLabel = (row) => row.covered ? "已有关联" : ({ matched_reference: "车型库已匹配", unmatched_external_fitment: "外部候选", confirmed: "已确认", rejected: "已排除" }[row.status] || "待确认");
  host.innerHTML = `
    <details class="platformDetailSection" ${hasPending ? "open" : ""}>
      <summary>${esc(summaryText)} <span>${esc(evidenceRows.length)} 项合并证据</span></summary>
      <div class="platformDetailBody">
        <div class="suggestionSummary">
          <div><span>建议类型</span><strong>${esc(fitmentTypeLabels[type] || type)}</strong></div>
          <div><span>置信度</span><strong>${esc(confidence)}%</strong></div>
          <div><span>当前结论</span><strong>${hasPending ? "需要确认新候选" : confirmedFitments.length ? "以已关联车型为准" : "没有可靠候选"}</strong></div>
        </div>
        <div class="suggestionGrid">
          <div>
            <h3>尚未处理的车型候选</h3>
            ${pendingVehicles.length ? table(pendingVehicles, [
              { key: "brand", label: "品牌" },
              { key: "model", label: "车型" },
              { key: "year_start", label: "起始年份" },
              { key: "year_end", label: "结束年份" },
              { key: "parc_vio_usa", label: "USA保有量", render: (r) => fmt(r.parc_vio_usa || 0) },
              { key: "_confirm", label: "操作", render: (r) => `<button type="button" data-action="confirm-fitment-suggestion" data-brand="${esc(r.brand || "")}" data-model="${esc(r.model || "")}" data-year-start="${esc(r.year_start || "")}" data-year-end="${esc(r.year_end || "")}">确认关联</button>` },
            ]) : '<div class="empty">没有新的车型候选；已确认关系不会在这里重复出现。</div>'}
          </div>
          <div>
            <h3>发动机 / 平台候选</h3>
            ${suggestion.engine_platform ? `<div class="noteBox"><strong>${esc(suggestion.engine_platform)}</strong><p>${esc([suggestion.displacement, suggestion.year_scope, suggestion.engine_note].filter(Boolean).join(" | "))}</p></div>` : ""}
            ${engines.length ? `<div class="chipList">${engines.map((item) => `<span>${esc(item)}</span>`).join("")}</div>` : '<div class="empty">暂无独立发动机候选</div>'}
            ${type === "universal" ? '<button type="button" class="secondary" data-action="confirm-universal-suggestion">确认通用适配备注</button>' : ""}
          </div>
        </div>
        <h3>合并后的证据</h3>
        ${evidenceRows.length ? table(evidenceRows, [
          { key: "_status", label: "状态", render: (r) => `<span class="statusBadge ${r.covered ? "ok" : "warn"}">${esc(statusLabel(r))}</span>` },
          { key: "extracted_make", label: "品牌" },
          { key: "extracted_model", label: "车型" },
          { key: "matched_years", label: "年份" },
          { key: "source_count", label: "合并来源", render: (r) => `${esc(r.source_count)} 个` },
          { key: "confidence", label: "置信度" },
          { key: "reason", label: "判断", render: (r) => clippedText(r.reason, 72) },
          { key: "_evidence_actions", label: "操作", render: (r) => r.covered ? '<span class="statusBadge ok">无需处理</span>' : `
            <div class="buttonRow compactButtons">
              <button type="button" data-action="confirm-evidence-vehicle" data-evidence-id="${esc(r.id)}">确认车型</button>
              <button type="button" class="secondary" data-action="confirm-evidence-engine" data-evidence-id="${esc(r.id)}">确认发动机</button>
              <button type="button" class="danger" data-action="reject-evidence" data-evidence-id="${esc(r.id)}">误匹配</button>
            </div>` },
        ]) : '<div class="empty">暂无有效证据</div>'}
        <div class="noteBox">
          <strong>判断摘要</strong>
          <p>${esc(reasons.join("；") || "暂无原因")}</p>
          ${suggestion.evidence_text ? `<p class="compactHint">${clippedText(suggestion.evidence_text, 220)}</p>` : ""}
        </div>
      </div>
    </details>
  `;
  host.querySelectorAll('[data-action="confirm-fitment-suggestion"]').forEach((btn) => {
    btn.addEventListener("click", () => confirmFitmentSuggestion(btn.dataset));
  });
  host.querySelector('[data-action="confirm-universal-suggestion"]')?.addEventListener("click", confirmUniversalSuggestion);
  host.querySelectorAll('[data-action="confirm-evidence-vehicle"]').forEach((btn) => {
    btn.addEventListener("click", () => updateFitmentEvidence(btn.dataset.evidenceId, "confirm_vehicle_fitment"));
  });
  host.querySelectorAll('[data-action="confirm-evidence-engine"]').forEach((btn) => {
    btn.addEventListener("click", () => updateFitmentEvidence(btn.dataset.evidenceId, "confirm_engine_platform"));
  });
  host.querySelectorAll('[data-action="reject-evidence"]').forEach((btn) => {
    btn.addEventListener("click", () => updateFitmentEvidence(btn.dataset.evidenceId, "reject"));
  });
}

function fillProductEditForm(detail) {
  const form = document.getElementById("productEditForm");
  const data = { ...(detail.library || {}), ...(detail.edit || {}) };
  form.reset();
  editFields.forEach((field) => {
    const el = form.elements[field];
    if (el) el.value = data[field] || "";
  });
  form.elements.asin.value = detail.asin;
  if (form.elements.asin_display) form.elements.asin_display.value = detail.asin;
  document.getElementById("detailTitle").textContent = `${detail.asin} 详情`;
  document.getElementById("detailSubtitle").textContent = data.amazon_title || data.custom_name || "Unknown";
  const amazonUrl = data.amazon_url || `https://www.amazon.com/dp/${detail.asin}`;
  const imageUrl = data.image_url || "";
  form.elements.amazon_url.value = amazonUrl;
  document.getElementById("detailAmazonLink").href = amazonUrl;
  document.getElementById("detailAmazonLink").textContent = amazonUrl;
  const img = document.getElementById("detailImage");
  img.src = imageUrl;
  img.classList.toggle("emptyImage", !imageUrl);
}

function fitmentYearRange(row) {
  const start = row.vehicle_year_start ?? row.year_start ?? "";
  const end = row.vehicle_year_end ?? row.year_end ?? "";
  return [start, end].filter((x) => x !== "").join("-");
}

function fitmentVehicleLabel(vehicle) {
  return vehicle.label || [vehicle.brand, vehicle.model, vehicle.generation, vehicle.chassis_code, fitmentYearRange(vehicle), vehicle.engine_code]
    .filter(Boolean)
    .join(" ");
}

function selectedFitmentVehicleIds() {
  return [...pendingFitmentVehicleIds];
}

function allVehiclesById() {
  const map = new Map();
  (state.vehicles || []).forEach((vehicle) => map.set(String(vehicle.id), vehicle));
  (state.current_product_detail?.vehicles || []).forEach((vehicle) => map.set(String(vehicle.id), vehicle));
  (state.vehicle_library || []).forEach((vehicle) => {
    if (vehicle.vehicle_id) map.set(String(vehicle.vehicle_id), {
      id: vehicle.vehicle_id,
      brand: vehicle.brand,
      model: vehicle.model,
      generation: vehicle.generation,
      chassis_code: vehicle.chassis_code,
      year_start: vehicle.year_start,
      year_end: vehicle.year_end,
      engine_code: vehicle.engine_code,
      image_url: vehicle.image_url,
      label: vehicle.vehicle_label,
    });
  });
  return map;
}

function openVehicleEdit(vehicleId) {
  const vehicle = allVehiclesById().get(String(vehicleId));
  if (!vehicle) return alert("Please complete the required field.");
  const form = document.getElementById("vehicleEditForm");
  form.elements.id.value = vehicle.id || vehicleId;
  form.elements.brand.value = vehicle.brand || "";
  form.elements.model.value = vehicle.model || "";
  form.elements.generation.value = vehicle.generation || "";
  form.elements.chassis_code.value = vehicle.chassis_code || "";
  form.elements.year_range.value = fitmentYearRange(vehicle);
  form.elements.engine_code.value = vehicle.engine_code || "";
  form.elements.vehicle_type.value = vehicle.vehicle_type || "";
  form.elements.image_url.value = vehicle.image_url || "";
  form.elements.notes.value = vehicle.notes || "";
  document.getElementById("vehicleEditModal").classList.remove("hidden");
}

function modalVehiclePayload() {
  return {
    brand: (document.getElementById("modalVehicleBrand")?.value || "").trim(),
    model: (document.getElementById("modalVehicleModel")?.value || "").trim(),
    generation: (document.getElementById("modalVehicleGeneration")?.value || "").trim(),
    chassis_code: (document.getElementById("modalVehicleChassis")?.value || "").trim(),
    year_range: (document.getElementById("modalVehicleYearRange")?.value || "").trim(),
    engine_code: (document.getElementById("modalVehicleEngine")?.value || "").trim(),
    image_url: (document.getElementById("modalVehicleImageUrl")?.value || "").trim(),
  };
}

function syncModalVehicleToForm() {
  const form = document.getElementById("fitmentForm");
  if (!form) return;
  const payload = modalVehiclePayload();
  ["brand", "model", "generation", "chassis_code", "year_range", "engine_code", "image_url"].forEach((key) => {
    if (form.elements[key]) form.elements[key].value = payload[key] || "";
  });
}

function clearModalVehicleForm() {
  ["modalVehicleBrand", "modalVehicleModel", "modalVehicleGeneration", "modalVehicleChassis", "modalVehicleYearRange", "modalVehicleEngine", "modalVehicleImageUrl"].forEach((id) => {
    const input = document.getElementById(id);
    if (input) input.value = "";
  });
  syncModalVehicleToForm();
}

function renderSelectedVehicleSummary() {
  const host = document.getElementById("selectedVehicleSummary");
  if (!host) return;
  const detail = state.current_product_detail || {};
  const count = (detail.fitments || []).length;
  host.textContent = count ? `\u5df2\u5173\u8054 ${count} \u4e2a\u8f66\u578b` : "\u5c1a\u672a\u5173\u8054\u8f66\u578b";
}

function renderFitmentOptions(detail) {
  const vehicles = detail.vehicles || [];
  const linkedIds = new Set((detail.fitments || []).map((row) => String(row.vehicle_id || "")).filter(Boolean));
  const categorySelect = document.getElementById("fitmentCategorySelect");
  const makeSelect = document.getElementById("fitmentMakeSelect");
  const modelSelect = document.getElementById("fitmentModelSelect");
  if (categorySelect && makeSelect && modelSelect) {
    const categories = ["全部", ...[...new Set(vehicles.map(vehicleCategoryLabel).filter(Boolean))].sort()];
    if (!categories.includes(fitmentBrowserCategory)) fitmentBrowserCategory = "全部";
    const categoryRows = fitmentBrowserCategory === "全部" ? vehicles : vehicles.filter((vehicle) => vehicleCategoryLabel(vehicle) === fitmentBrowserCategory);
    const makes = [...new Set(categoryRows.map((vehicle) => vehicle.brand || "Unknown Make"))].sort();
    if (!makes.includes(fitmentBrowserMake)) fitmentBrowserMake = makes[0] || "";
    const modelRows = categoryRows.filter((vehicle) => (vehicle.brand || "Unknown Make") === fitmentBrowserMake);
    if (!modelRows.some((vehicle) => String(vehicle.id) === fitmentCascadeVehicleId)) fitmentCascadeVehicleId = modelRows.find((vehicle) => !linkedIds.has(String(vehicle.id)))?.id || modelRows[0]?.id || "";
    categorySelect.innerHTML = categories.map((x) => `<option value="${esc(x)}">${esc(x)}</option>`).join("");
    categorySelect.value = fitmentBrowserCategory;
    makeSelect.innerHTML = makes.length ? makes.map((x) => `<option value="${esc(x)}">${esc(x)}</option>`).join("") : '<option value="">暂无品牌</option>';
    makeSelect.value = fitmentBrowserMake;
    modelSelect.innerHTML = modelRows.length ? modelRows.map((vehicle) => `<option value="${esc(vehicle.id)}" ${linkedIds.has(String(vehicle.id)) ? "disabled" : ""}>${esc(fitmentVehicleLabel(vehicle))}${linkedIds.has(String(vehicle.id)) ? " (linked)" : ""}</option>`).join("") : '<option value="">No model</option>';
    modelSelect.value = fitmentCascadeVehicleId;
    pendingFitmentVehicleIds = fitmentCascadeVehicleId && !linkedIds.has(String(fitmentCascadeVehicleId)) ? new Set([String(fitmentCascadeVehicleId)]) : new Set();
    const selectedVehicle = vehicles.find((vehicle) => String(vehicle.id) === String(fitmentCascadeVehicleId));
    const summary = document.getElementById("fitmentCascadeSummary");
    if (summary) summary.textContent = selectedVehicle ? `Will link: ${fitmentVehicleLabel(selectedVehicle)}` : "请选择车型";
  }
  renderSelectedVehicleSummary();
  const brands = [...new Set(vehicles.map((v) => v.brand).filter(Boolean))].sort();
  const models = [...new Set(vehicles.map((v) => v.model).filter(Boolean))].sort();
  const generations = [...new Set(vehicles.map((v) => v.generation || v.chassis_code).filter(Boolean))].sort();
  const brandOptions = document.getElementById("fitmentBrandOptions");
  const modelOptions = document.getElementById("fitmentModelOptions");
  const generationOptions = document.getElementById("fitmentGenerationOptions");
  if (brandOptions) brandOptions.innerHTML = brands.map((x) => `<option value="${esc(x)}"></option>`).join("");
  if (modelOptions) modelOptions.innerHTML = models.map((x) => `<option value="${esc(x)}"></option>`).join("");
  if (generationOptions) generationOptions.innerHTML = generations.map((x) => `<option value="${esc(x)}"></option>`).join("");
}

function renderFitments(detail) {
  renderFitmentOptions(detail);
  const form = document.getElementById("fitmentForm");
  if (form) {
    form.elements.asin.value = detail.asin;
    form.reset();
    form.elements.asin.value = detail.asin;
  }
  const fitmentTable = document.getElementById("fitmentTable");
  if (fitmentTable) fitmentTable.innerHTML = table(detail.fitments || [], [
    { key: "vehicle_image_url", label: "vehicle_image_url", render: (r) => vehicleImageThumb(r.vehicle_image_url) },
    { key: "vehicle_brand", label: "品牌" },
    { key: "vehicle_model", label: "车型", render: (r) => r.vehicle_id ? linkButton(r.vehicle_model || fitmentVehicleLabel(r), "open-linked-vehicle", { "data-vehicle-id": r.vehicle_id }) : esc(r.vehicle_model || "") },
    { key: "vehicle_generation", label: "代际" },
    { key: "vehicle_chassis_code", label: "底盘" },
    { key: "year_range", label: "年份" },
    { key: "vehicle_engine_code", label: "vehicle_engine_code" },
    { key: "trim", label: "Trim" },
    { key: "fitment_confidence", label: "fitment_confidence" },
    { key: "fitment_source", label: "来源" },
    { key: "verified_status", label: "verified_status" },
    { key: "fitment_note", label: "备注", render: (r) => clippedText(r.fitment_note, 56) },
    { key: "_fitment_delete", label: "操作", render: (r) => `<button class="danger" data-action="delete-fitment" data-fitment-id="${esc(r.id)}">删除</button>` },
  ]);
  document.querySelectorAll('[data-action="delete-fitment"]').forEach((btn) => {
    btn.addEventListener("click", () => deleteFitment(btn.dataset.fitmentId));
  });
  document.querySelectorAll('[data-action="open-linked-vehicle"]').forEach((btn) => {
    btn.addEventListener("click", () => openVehicleLibraryFromProduct(btn.dataset.vehicleId));
  });
}

async function confirmFitmentSuggestion(dataset) {
  const asin = String(state.current_product_detail?.asin || "").trim().toUpperCase();
  if (!asin) return alert("Please complete the required field.");
  const payload = {
    brand: dataset.brand || "",
    model: dataset.model || "",
    year_start: dataset.yearStart || "",
    year_end: dataset.yearEnd || "",
    fitment_confidence: "Medium",
    fitment_source: "System Suggestion",
    verified_status: "Needs Review",
    fitment_note: "由系统规则建议，用户确认后写入；仍需人工核对 Amazon 详情页。",
  };
  try {
    await api(`/api/product/${encodeURIComponent(asin)}/fitments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    await loadDashboard();
    await openProductDetail(asin);
  } catch (err) {
    document.getElementById("productEditResult").textContent = err.message;
  }
}

async function updateFitmentEvidence(evidenceId, action) {
  const asin = String(state.current_product_detail?.asin || "").trim().toUpperCase();
  if (!evidenceId || !asin) return alert("Please complete the required field.");
  try {
    await api(`/api/fitment-evidence/${encodeURIComponent(evidenceId)}/action`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    });
    await loadDashboard();
    await openProductDetail(asin);
  } catch (err) {
    document.getElementById("productEditResult").textContent = err.message;
  }
}

async function confirmUniversalSuggestion() {
  const asin = String(state.current_product_detail?.asin || "").trim().toUpperCase();
  if (!asin) return alert("Please complete the required field.");
  const current = state.current_product_detail?.edit || {};
  const note = "系统建议为通用适配：不写入车型库，仅作为 ASIN 备注保留。";
  try {
    await api(`/api/product/${encodeURIComponent(asin)}/edit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...current, asin, notes: [current.notes, note].filter(Boolean).join("\n") }),
    });
    await loadDashboard();
    await openProductDetail(asin);
  } catch (err) {
    document.getElementById("productEditResult").textContent = err.message;
  }
}

function renderPlatformFitments(detail) {
  renderPlatformSelects(detail);
  const form = document.getElementById("platformFitmentForm");
  if (form) {
    form.reset();
    form.elements.asin.value = detail.asin || "";
  }
  document.getElementById("platformFitmentCreatePane")?.classList.add("hidden");
  document.getElementById("platformFitmentSelectPane")?.classList.remove("hidden");
  renderSelectedPlatformSummary(detail);
  const vehicleRows = (detail.fitments || []).map((row) => ({
    ...row,
    fitment_kind: "具体车型",
    fitment_name: row.vehicle_label || fitmentVehicleLabel(row),
    fitment_range: row.year_range || fitmentYearRange(row),
    fitment_engine: row.vehicle_engine_code || row.engine_code || "",
    _source_row: row,
  }));
  const platformRows = (detail.platform_fitments || []).map((row) => ({
    ...row,
    fitment_kind: row.is_registered_platform ? "平台" : "平台线索",
    fitment_name: row.platform_label || row.platform_name || "",
    fitment_range: row.year_range || "",
    fitment_engine: row.platform_codes || row.system_type || "",
    _source_row: row,
  }));
  const rows = [...vehicleRows, ...platformRows];
  document.getElementById("platformFitmentTable").innerHTML = table(rows, [
    { key: "fitment_kind", label: "类型" },
    { key: "fitment_name", label: "适配对象", render: (r) => {
      if (r.fitment_kind === "具体车型" && r.vehicle_id) return linkButton(r.fitment_name, "open-linked-vehicle", { "data-vehicle-id": r.vehicle_id });
      if (r.platform_id && r.is_registered_platform) return linkButton(r.fitment_name, "open-linked-platform", { "data-platform-id": r.platform_id });
      return `<span class="mutedRef">${esc(r.fitment_name)}</span>`;
    } },
    { key: "fitment_range", label: "年份" },
    { key: "fitment_engine", label: "发动机/平台" },
    { key: "fitment_confidence", label: "置信度" },
    { key: "fitment_source", label: "来源" },
    { key: "verified_status", label: "状态" },
    { key: "fitment_note", label: "备注", render: (r) => clippedText(r.fitment_note, 48) },
    { key: "_fitment_delete", label: "操作", render: (r) => r.fitment_kind === "具体车型"
      ? `<button class="danger" data-action="delete-fitment" data-fitment-id="${esc(r.id)}">删除</button>`
      : `<button class="danger" data-action="delete-platform-fitment" data-platform-fitment-id="${esc(r.id)}">删除</button>` },
  ]);
  const variationRows = detail.variation_vehicle_candidates || [];
  const variationSection = document.getElementById("variationCandidateSection");
  const variationCount = document.getElementById("variationCandidateCount");
  const variationTable = document.getElementById("variationCandidateTable");
  variationSection?.classList.toggle("hidden", variationRows.length === 0);
  if (variationCount) variationCount.textContent = `${variationRows.length} 条`;
  if (variationTable) variationTable.innerHTML = table(variationRows, [
    { key: "view_role", label: "关系", render: (r) => r.view_role === "source_family" ? "来源→matched子体" : "matched子体←来源" },
    { key: "source_asin", label: "来源ASIN", render: (r) => amazonCodeLink(r.source_asin) },
    { key: "matched_asin", label: "matched子体", render: (r) => amazonCodeLink(r.matched_asin) },
    { key: "vehicle_image_url", label: "车型图", render: (r) => vehicleImageThumb(r.vehicle_image_url) },
    { key: "vehicle_label", label: "车型机会", render: (r) => r.vehicle_id ? linkButton(r.vehicle_label, "open-linked-vehicle", { "data-vehicle-id": r.vehicle_id }) : esc(r.vehicle_label) },
    { key: "activation_status", label: "状态", render: (r) => r.activation_status === "active_direct" ? '<span class="statusBadge ok">已入库/直接适配</span>' : '<span class="statusBadge warn">潜在线索/不计销量</span>' },
    { key: "fitment_source", label: "来源" },
    { key: "fitment_note", label: "备注", render: (r) => clippedText(r.fitment_note, 48) },
  ]);
  document.querySelectorAll('#platformFitmentTable [data-action="delete-fitment"]').forEach((btn) => {
    btn.addEventListener("click", () => deleteFitment(btn.dataset.fitmentId));
  });
  document.querySelectorAll('[data-action="delete-platform-fitment"]').forEach((btn) => {
    btn.addEventListener("click", () => deletePlatformFitment(btn.dataset.platformFitmentId));
  });
  document.querySelectorAll('#platformFitmentTable [data-action="open-linked-vehicle"]').forEach((btn) => {
    btn.addEventListener("click", () => openVehicleLibraryFromProduct(btn.dataset.vehicleId));
  });
  document.querySelectorAll('[data-action="open-linked-platform"]').forEach((btn) => {
    btn.addEventListener("click", () => openPlatformLibraryFromProduct(btn.dataset.platformId));
  });
  document.querySelectorAll('#variationCandidateTable [data-action="open-linked-vehicle"]').forEach((btn) => {
    btn.addEventListener("click", () => openVehicleLibraryFromProduct(btn.dataset.vehicleId));
  });
}

function openHistoryDetailModal(title, hint, rows, columns) {
  const modal = document.getElementById("historyDetailModal");
  const titleEl = document.getElementById("historyDetailModalTitle");
  const hintEl = document.getElementById("historyDetailModalHint");
  const bodyEl = document.getElementById("historyDetailModalBody");
  if (!modal || !titleEl || !hintEl || !bodyEl) return;
  titleEl.textContent = title;
  hintEl.textContent = hint || "";
  bodyEl.innerHTML = table(rows || [], columns || []);
  modal.classList.remove("hidden");
}

function normalizeMonthKey(value) {
  const text = String(value || "").trim();
  const match = text.match(/^(20\d{2}|19\d{2})[-/.年]\s*(1[0-2]|0?[1-9])(?:\D|$)/);
  if (!match || !match[2]) return "";
  return `${match[1]}-${String(match[2]).padStart(2, "0")}`;
}

function monthlySalesTrendRows(rows) {
  const byMonth = new Map();
  (rows || []).forEach((row) => {
    const month = normalizeMonthKey(row.period);
    if (!month) return;
    const units = Number(row.units || 0);
    const revenue = Number(row.revenue || 0);
    const current = byMonth.get(month) || { period: month, units: 0, revenue: 0, source_count: 0 };
    current.units = Math.max(Number(current.units || 0), Number.isFinite(units) ? units : 0);
    current.revenue = Math.max(Number(current.revenue || 0), Number.isFinite(revenue) ? revenue : 0);
    current.source_count += 1;
    byMonth.set(month, current);
  });
  return [...byMonth.values()].sort((a, b) => a.period.localeCompare(b.period));
}

function renderAsinV1MissingData(detail) {
  const host = document.getElementById("asinV1MissingData");
  if (!host) return;
  const data = detail.v1_data_completeness || {};
  const summary = data.summary || {};
  const missing = data.missing_items || [];
  const ready = Number(summary.ready_count || 0);
  const total = Number(summary.required_count || 0);
  const missingCount = Number(summary.missing_count || missing.length || 0);
  const completion = Number(summary.completion_rate || 0);
  const badgeClass = missingCount ? "warn" : "ok";
  const missingHtml = missing.length
    ? missing.map((item) => `
        <div class="missingItem">
          <div>
            <strong>${esc(item.field_label || item.score_key)}</strong>
            <span>${esc(item.dimension || "")} · ${esc(item.scope || "")} · ${esc(scoreDisplay(item.score_key, item.score_key))}</span>
          </div>
          <p>${esc(item.why || "")}</p>
          <small>需要补充：${esc((item.field_keys || []).join(" / "))}</small>
          <small>建议：${esc(item.how_to_fill || "")}</small>
        </div>
      `).join("")
    : '<div class="empty">当前 ASIN 的 V1.0 必备数据已基本齐全；品类池层面的中位数、Top5、CR4 仍以关联细分品类样本池为准。</div>';
  const dimensionsHtml = (data.dimensions || []).map((dim) => `
    <div class="missingDimension">
      <strong>${esc(dim.dimension)}</strong>
      <span>${esc(dim.ready || 0)} 已有 / ${esc(dim.missing || 0)} 缺失</span>
    </div>
  `).join("");
  host.innerHTML = `
    <div class="missingHeader">
      <div>
        <h3>V1.0 单个 ASIN 数据完整度</h3>
        <p class="hint compactHint">${esc(data.note || "按 Amazon Opportunity Score V1.0 检查该 ASIN 评分所需数据。")}</p>
      </div>
      <span class="statusBadge ${badgeClass}">${esc(ready)}/${esc(total)} 已具备 · 缺 ${esc(missingCount)} 项</span>
    </div>
    <div class="completionBar"><span style="width:${Math.max(0, Math.min(100, completion))}%"></span></div>
    <div class="missingDimensionGrid">${dimensionsHtml}</div>
    <div class="missingList">${missingHtml}</div>
  `;
}

function renderProductDetail(detail) {
  state.current_product_detail = detail;
  pendingFitmentVehicleIds = new Set();
  clearModalVehicleForm();
  fillProductEditForm(detail);
  renderFitments(detail);
  renderPlatformFitments(detail);
  renderAsinV1MissingData(detail);
  renderFitmentSuggestion(detail);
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
    { key: "seller_name", label: "卖家" },
    { key: "seller_location", label: "卖家所在地" },
    { key: "seller_country", label: "卖家国家", render: (r) => {
      const flags = { CN: "🇨🇳", US: "🇺🇸", HK: "🇭🇰", TW: "🇹🇼", CA: "🇨🇦", MX: "🇲🇽" };
      const code = String(r.seller_country_code || "").toUpperCase();
      return esc(r.seller_country ? `${flags[code] || ""} ${r.seller_country}`.trim() : "未知");
    } },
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
  document.getElementById("detailManual").innerHTML = table(detail.manual || [], [
    { key: "product_name", label: "product_name" },
    { key: "modification_lane", label: "改装赛道" },
    { key: "vehicle_fitment", label: "适配车型" },
    { key: "self_score", label: "self_score" },
    { key: "notes", label: "备注" },
    { key: "created_at", label: "时间" },
  ]);
  document.getElementById("detailCategories").innerHTML = table(detail.categories || [], [
    { key: "category_name", label: "品类名称" },
    { key: "category_name_en", label: "英文品类" },
    { key: "category_opportunity_score", label: "category_opportunity_score" },
    { key: "category_status", label: "category_status" },
    { key: "match_type", label: "关联方式", render: (r) => {
      const raw = String(r.match_type || "");
      if (raw.includes("ASIN") || raw.includes("鎶")) return "报告ASIN";
      if (raw.includes("关键词") || raw.includes("浜")) return "产品库关键词";
      return esc(raw);
    } },
    { key: "match_keyword", label: "match_keyword" },
    { key: "ranking", label: "报告排名" },
    { key: "product_small_bsr", label: "Amazon小类BSR" },
    { key: "product_large_bsr", label: "Amazon大类BSR" },
    { key: "product_category_path", label: "产品库类目", render: (r) => clippedText(r.product_category_path, 36) },
    { key: "sales_proportion", label: "sales_proportion" },
    { key: "revenue_proportion", label: "销售额占比" },
    { key: "_category_link", label: "跳转", render: (r) => `<button data-action="category-detail" data-category-id="${esc(r.category_id)}">查看品类</button>` },
  ]);
  document.querySelectorAll('#detailCategories [data-action="category-detail"]').forEach((btn) => {
    btn.addEventListener("click", () => openCategoryDetail(btn.dataset.categoryId));
  });
  document.getElementById("detailCoreData").innerHTML = table(detail.core_data || [], [
    { key: "source_type", label: "证据来源", render: (r) => esc(evidenceSourceName(r.source_type)) },
    { key: "monthly_sales", label: "月销量" },
    { key: "monthly_revenue", label: "月销售额" },
    { key: "price", label: "价格" },
    { key: "traffic_keywords", label: "traffic_keywords" },
    { key: "created_at", label: "时间" },
  ]);
  const salesTrendSource = (detail.sales_trend && detail.sales_trend.length) ? detail.sales_trend : (detail.sales || []);
  const bsrTrendSource = (detail.bsr_trend && detail.bsr_trend.length) ? detail.bsr_trend : (detail.bsr || []);
  const salesTrendRows = monthlySalesTrendRows(salesTrendSource);
  const bsrTrendRows = bsrTrendSource.map((row) => ({
    ...row,
    bsr_display: row.bsr_display || row.bsr_subcategory || row.bsr_automotive,
  })).slice().sort((a, b) => String(a.observed_at || "").localeCompare(String(b.observed_at || "")));
  const salesSeries = [{ name: detail.asin, rows: salesTrendRows }];
  const bsrSeries = [{ name: detail.asin, rows: bsrTrendRows }];
  const hasSalesHistory = salesTrendRows.some((row) => Number(row.units || 0) > 0 || Number(row.revenue || 0) > 0);
  document.getElementById("detailSales").innerHTML = `
    <div class="chartGrid">
      ${chartCard("销量波动", buildSeriesSvg(salesSeries, "period", "units", { label: "销量", monthOnlyTicks: true }))}
      ${chartCard("销售额波动", buildBarSvg(salesSeries, "period", "revenue", { colorByYear: true, monthOnlyTicks: true, caption: "按月份聚合；同月多次导入只显示一个月度值，颜色区分年份。" }))}
    </div>
    <div class="historyActions">
      <button type="button" class="secondary" data-action="open-sales-history">查看销量周期明细</button>
      <span class="hint compactHint">${esc((detail.sales || []).length)} 条记录</span>
    </div>
  `;
  const forecast = detail.forecast || { rows: [] };
  if (hasSalesHistory) {
    document.getElementById("detailForecastSummary").innerHTML = table([forecast], [
      { key: "history_months", label: "历史月数" },
      { key: "price", label: "预测价格" },
      { key: "unit_profit", label: "预测单件利润" },
      { key: "total_forecast_units", label: "未来12个月销量" },
      { key: "total_forecast_gmv", label: "未来12个月GMV" },
      { key: "total_forecast_profit", label: "未来12个月利润" },
    ]);
    document.getElementById("detailForecastChart").innerHTML = buildForecastSvg(forecast.rows || []);
  } else {
    document.getElementById("detailForecastSummary").innerHTML = '<div class="empty">暂无销量历史，无法形成有效预测。</div>';
    document.getElementById("detailForecastChart").innerHTML = '<div class="empty">请先导入销量历史，再查看未来预测。</div>';
  }
  document.getElementById("detailBsr").innerHTML = `
    <div class="chartGrid">
      ${chartCard("BSR波动", buildSeriesSvg(bsrSeries, "observed_at", "bsr_display", { bsr: true, label: "BSR" }))}
    </div>
    <div class="historyActions">
      <button type="button" class="secondary" data-action="open-bsr-history">查看 BSR 明细</button>
      <span class="hint compactHint">${esc((detail.bsr || []).length)} 条记录</span>
    </div>
  `;
  document.querySelector('[data-action="open-sales-history"]')?.addEventListener("click", () => openHistoryDetailModal(
    "销量周期明细",
    "导入的单个 ASIN 销量/销售额历史记录。",
    detail.sales || [],
    [
      { key: "period", label: "周期" },
      { key: "units", label: "销量" },
      { key: "revenue", label: "销售额" },
      { key: "granularity", label: "粒度" },
      { key: "source_file", label: "来源文件" },
    ],
  ));
  document.querySelector('[data-action="open-bsr-history"]')?.addEventListener("click", () => openHistoryDetailModal(
    "BSR 历史明细",
    "导入的单个 ASIN BSR 历史记录。",
    detail.bsr || [],
    [
      { key: "observed_at", label: "观察时间" },
      { key: "bsr_automotive", label: "大类BSR" },
      { key: "bsr_subcategory", label: "小类BSR" },
      { key: "source_file", label: "来源文件" },
    ],
  ));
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
    { key: "custom_name", label: "custom_name" },
    { key: "amazon_title", label: "Amazon标题" },
    { key: "brand", label: "品牌" },
    { key: "modification_lane", label: "改装赛道" },
    { key: "vehicle_fitment", label: "车型" },
    { key: "_actions", label: "操作" },
  ]);
  document.getElementById("analysisSelectionSummary").textContent = rows.length ? `Found ${rows.length} candidates.` : "No candidates found.";
  wireAnalyzeButtons();
}

async function analyzeSelected() {
  const selected = [...document.querySelectorAll(".analysisPick:checked")].map((el) => el.value);
  if (selected.length) return analyzeAsins(selected);
  const q = document.getElementById("analysisQuery").value.trim().toUpperCase();
  const direct = [...q.matchAll(/B0[A-Z0-9]{8}|[A-Z0-9]{10}/g)].map((m) => m[0]);
  if (direct.length) return analyzeAsins(direct);
  alert("Please complete the required field.");
}

async function analyzeAsins(asins) {
  const unique = [...new Set(asins.map((x) => x.trim().toUpperCase()).filter(Boolean))];
  if (!unique.length) return;
  const data = await api(`/api/compare?asins=${encodeURIComponent(unique.join(","))}`);
  renderAnalysisItems(data.items || []);
}

function renderAnalysisItems(items) {
  const rows = items.map((item) => {
    const category = (item.categories || [])[0] || {};
    return {
      ...(item.score || {}),
      ...(item.library || {}),
      asin: item.asin,
      category_name: category.category_name || "",
      category_name_en: category.category_name_en || "",
      category_match_type: category.match_type || "",
      category_rank: category.ranking || "",
      category_sales_proportion: category.sales_proportion || "",
      category_revenue_proportion: category.revenue_proportion || "",
      category_opportunity_score: category.category_opportunity_score || "",
    };
  });
  document.getElementById("analysisSummary").innerHTML = table(rows, [
    { key: "asin", label: "ASIN" },
    { key: "category_name", label: "品类名称" },
    { key: "category_name_en", label: "英文品类" },
    { key: "category_rank", label: "品类排名" },
    { key: "category_sales_proportion", label: "category_sales_proportion" },
    { key: "category_revenue_proportion", label: "品类销售额占比" },
    { key: "category_match_type", label: "关联方式" },
    { key: "opportunity_score", label: "\u603b\u5206" },
    { key: "title", label: "标题" },
    { key: "monthly_sales", label: "月销量" },
    { key: "monthly_revenue", label: "月销售额" },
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
  const weights = { fitment: 0, lane: 0, manual: 0 };
  document.querySelectorAll(".scoreWeightInput").forEach((input) => {
    weights[input.dataset.key] = Number(input.value || 0);
  });
  return weights;
}

async function refreshScorePreview() {
  const version = document.getElementById("scoreRankingVersion")?.value || state.selected_score_version || "V1.0";
  const data = await api(`/api/score/ranking?version=${encodeURIComponent(version)}`);
  state.selected_score_version = data.version || version;
  state.score_ranking = data.items || [];
  renderScoreStandards();
  renderScorePreview();
}

function renderScoreControls() {
  const weights = state.score_weights || {};
  const host = document.getElementById("scoreWeights");
  if (!host) return;
  host.innerHTML = amazonScoreKeys.map((key) => {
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
  const rows = state.score_ranking || [];
  const version = state.selected_score_version || "V1.0";
  const hint = document.getElementById("scoreRankingHint");
  if (hint) {
    hint.textContent = version === "V0.1 Legacy"
      ? "当前显示旧版 ASIN 相对归一化排行，仅作为历史参考。"
      : version === "Hill"
        ? "当前显示 Hill 评分体系；切换版本会按当前品类样本即时重新计算，不覆盖 V1.0。"
        : "当前显示 V1.0 品类机会排行；部分阈值会在样本量增加后继续校准。";
  }
  if (version === "V0.1 Legacy") {
    host.innerHTML = table(rows.slice(0, 50), [
      { key: "opportunity_score", label: "总分" },
      { key: "asin", label: "ASIN" },
      { key: "custom_name", label: "产品" },
      { key: "brand", label: "品牌" },
      { key: "demand_score", label: "市场需求" },
      { key: "revenue_score", label: "销售额" },
      { key: "bsr_score", label: "BSR" },
      { key: "profit_score", label: "价格/利润" },
      { key: "review_barrier_score", label: "评论壁垒" },
      { key: "seller_competition_score", label: "卖家竞争" },
      { key: "keyword_score", label: "关键词需求" },
    ]);
    return;
  }
  if (version === "Hill") {
    host.innerHTML = table(rows.slice(0, 50), [
      { key: "opportunity_score", label: "总分" },
      { key: "amazon_opportunity_grade", label: "评级" },
      { key: "category_name", label: "细分品类", render: (r) => clippedText(r.category_name || r.category_name_en || "", 34) },
      { key: "hill_market_capacity_score", label: "市场容量" },
      { key: "market_capacity_wan_usd", label: "容量万$" },
      { key: "hill_review_count_score", label: "评论数" },
      { key: "median_reviews", label: "评论中位数" },
      { key: "hill_fba_share_score", label: "FBA占比" },
      { key: "fba_share", label: "FBA%" },
      { key: "hill_china_brand_share_score", label: "中国品牌占比" },
      { key: "hill_cr3_score", label: "CR3" },
      { key: "cr3_share", label: "CR3%" },
      { key: "hill_rating_range_score", label: "星级范围" },
      { key: "median_rating", label: "星级中位数" },
      { key: "valid_sample_count", label: "有效样本" },
      { key: "score_note", label: "说明", render: (r) => clippedText(r.score_note, 46) },
    ]);
    return;
  }
  host.innerHTML = table(rows.slice(0, 50), [
    { key: "opportunity_score", label: "总分" },
    { key: "amazon_opportunity_grade", label: "评级" },
    { key: "category_name", label: "细分品类", render: (r) => clippedText(r.category_name || r.category_name_en || "", 34) },
    { key: "demand_strength_score", label: "市场需求" },
    { key: "revenue_potential_score", label: "销售额空间" },
    { key: "category_entry_opportunity_score", label: "品类进入机会" },
    { key: "competition_entry_score", label: "竞争进入难度" },
    { key: "avg_monthly_sales_per_valid_asin", label: "有效ASIN均月销" },
    { key: "avg_revenue_per_valid_asin", label: "有效ASIN均月销额" },
    { key: "median_revenue_per_valid_asin", label: "月销额中位数" },
    { key: "asin_cr4_revenue_share", label: "ASIN CR4", render: (r) => fmtPercent2(r.asin_cr4_revenue_share) },
    { key: "growth_rate", label: "增长率" },
    { key: "valid_sample_count", label: "有效样本" },
    { key: "raw_sample_count", label: "原始样本" },
    { key: "score_note", label: "说明", render: (r) => clippedText(r.score_note, 46) },
  ]);
}

function scoreStandardByVersion(version) {
  return (state.score_standards || []).find((row) => row.version === version) || null;
}

function standardRuleTable(rules = []) {
  return table(rules, [
    { key: "condition", label: "条件", render: (r) => scoreDisplay(r.condition) },
    { key: "score", label: "分数" },
  ]);
}

function renderStandardNode(node, depth = 0) {
  const children = node.subdimensions || [];
  const rules = node.rules || [];
  return `<div class="standardNode depth${depth}">
    <div class="standardNodeTitle">
      <strong>${esc(scoreDisplay(node.key, node.name || ""))}</strong>
      ${node.points != null ? `<span>${esc(node.points)}分</span>` : ""}
    </div>
    ${node.question ? `<p class="hint compactHint">${esc(scoreDisplay(node.question))}</p>` : ""}
    ${node.formula ? `<p class="hint compactHint">公式：${esc(scoreDisplay(node.formula))}</p>` : ""}
    ${node.formula_note ? `<p class="hint compactHint">${esc(formulaDisplay(node.formula_note))}</p>` : ""}
    ${node.calibration_note ? `<p class="hint compactHint">当前规则标称2分，但已给出的规则只分配0-1分；后续实施前需要确认是否补充2分档。</p>` : ""}
    ${rules.length ? standardRuleTable(rules) : ""}
    ${children.map((child) => renderStandardNode(child, depth + 1)).join("")}
  </div>`;
}

function openScoreStandardModal(version) {
  const row = scoreStandardByVersion(version);
  if (!row) return;
  const standard = row.standard || {};
  document.getElementById("scoreStandardModalTitle").textContent = `${row.title || "评分标准"} · ${row.version || ""}`;
  document.getElementById("scoreStandardModalHint").textContent = row.version === "V1.0" ? scoreZh.V1_0_PURPOSE : (standard.purpose || row.notes || "");
  const dims = standard.dimensions || [];
  document.getElementById("scoreStandardModalBody").innerHTML = `
    <div class="scoreStandardMeta">
      <div><strong>${esc(row.status || "")}</strong><span>状态</span></div>
      <div><strong>${esc(fmt(row.total_points || standard.total_points || ""))}</strong><span>总分</span></div>
      <div><strong>${esc(row.updated_at || "")}</strong><span>更新时间</span></div>
    </div>
    ${standard.purpose ? `<p>${esc(row.version === "V1.0" ? scoreZh.V1_0_PURPOSE : standard.purpose)}</p>` : ""}
    ${standard.separate_system_note ? `<p class="hint">${esc(scoreZh.V1_0_STRATEGY_NOTE)}</p>` : ""}
    ${standard.note ? `<p class="hint">${esc(formulaDisplay(standard.note))}</p>` : ""}
    ${dims.map((dim) => renderStandardNode(dim)).join("")}
  `;
  document.getElementById("scoreStandardModal").classList.remove("hidden");
}

function renderScoreStandards() {
  const selectedVersion = state.selected_score_version || "V1.0";
  const active = scoreStandardByVersion(selectedVersion) || scoreStandardByVersion("V1.0") || (state.score_standards || [])[0] || {};
  const standard = active.standard || {};
  const select = document.getElementById("scoreRankingVersion");
  if (select) {
    const current = state.selected_score_version || "V1.0";
    select.innerHTML = (state.score_standards || []).map((row) => (
      `<option value="${esc(row.version)}"${row.version === current ? " selected" : ""}>${esc(row.version)} · ${esc(row.title || "")}</option>`
    )).join("");
  }
  const summaryHost = document.getElementById("amazonScoreStandardSummary");
  if (summaryHost) {
    const dims = standard.dimensions || [];
    summaryHost.innerHTML = `
      <div class="scoreStandardHeader">
        <div>
          <h3>${esc(active.title || "Amazon Opportunity Score V1.0")}</h3>
          <p class="hint compactHint">${esc(active.version === "V1.0" ? scoreZh.V1_0_PURPOSE : (standard.purpose || active.notes || ""))}</p>
        </div>
        <button type="button" data-action="open-score-standard" data-score-version="${esc(active.version || "V1.0")}">查看评分标准</button>
      </div>
      <div class="scoreDimensionGrid">${dims.map((dim) => `
        <div class="scoreDimensionTile">
          <strong>${esc(dim.points)}分</strong>
          <span>${esc(scoreDisplay(dim.key, dim.name))}</span>
          <small>${esc(dim.key)}</small>
        </div>
      `).join("")}</div>
    `;
  }
  const versionHost = document.getElementById("scoreStandardVersionTable");
  if (versionHost) {
    versionHost.innerHTML = table(state.score_standards || [], [
      { key: "version", label: "版本" },
      { key: "title", label: "名称" },
      { key: "status", label: "状态", render: (r) => scoreDisplay(r.status) },
      { key: "total_points", label: "总分" },
      { key: "updated_at", label: "更新时间" },
      { key: "notes", label: "说明", render: (r) => clippedText(r.notes, 42) },
      { key: "_standard", label: "标准", render: (r) => `<button type="button" data-action="open-score-standard" data-score-version="${esc(r.version)}">查看</button>` },
    ]);
  }
  const sampleHost = document.getElementById("scoreSampleTable");
  if (sampleHost) {
    sampleHost.innerHTML = table(state.score_samples || [], [
      { key: "score_version", label: "版本" },
      { key: "created_at", label: "时间" },
      { key: "sample_type", label: "类型" },
      { key: "sample_ref", label: "编号" },
      { key: "sample_name", label: "名称", render: (r) => clippedText(r.sample_name, 34) },
      { key: "demand_strength_score", label: "市场需求" },
      { key: "revenue_potential_score", label: "销售额空间" },
      { key: "category_entry_opportunity_score", label: "进入机会" },
      { key: "competition_entry_score", label: "竞争难度" },
      { key: "total_score", label: "总分" },
      { key: "scoring_notes", label: "备注", render: (r) => clippedText(r.scoring_notes, 40) },
    ]);
  }
  if (!(state.score_ranking || []).length) refreshScorePreview();
}

function renderScoreHistory() {
  document.getElementById("scoreHistoryTable").innerHTML = table(state.score_history || [], [
    { key: "score_version", label: "版本" },
    { key: "score_date", label: "时间" },
    { key: "rank_no", label: "排名" },
    { key: "asin", label: "ASIN" },
    { key: "opportunity_score", label: "总分" },
    { key: "profit_score", label: "profit_score" },
    { key: "seller_competition_score", label: "seller_competition_score" },
    { key: "keyword_score", label: "关键词分" },
    { key: "notes", label: "备注" },
  ]);
}

async function deleteAsin(targetAsin = "") {
  const asin = String(targetAsin || document.getElementById("deleteAsinInput")?.value || "").trim().toUpperCase();
  if (!asin) return alert("Please complete the required field.");
  if (!confirm(`Delete all related data for ${asin}?`)) return;
  const data = await api(`/api/asin/${encodeURIComponent(asin)}`, { method: "DELETE" });
  alert(`Deleted ${asin}: ${JSON.stringify(data.deleted)}`);
  await loadDashboard();
  showTab("manual");
}

hoistModals();
document.querySelectorAll(".tab").forEach((button) => button.addEventListener("click", () => showTab(button.dataset.tab)));
document.addEventListener("click", (event) => {
  const asinRefreshBtn = event.target.closest('[data-action="refresh-asin-metadata"]');
  if (asinRefreshBtn) {
    event.preventDefault();
    event.stopPropagation();
    refreshAsinMetadata(asinRefreshBtn);
    return;
  }
  const vehicleRefreshBtn = event.target.closest('[data-action="refresh-vehicle-metadata"]');
  if (vehicleRefreshBtn) {
    event.preventDefault();
    event.stopPropagation();
    refreshVehicleMetadata(vehicleRefreshBtn);
    return;
  }
  const platformSelectBtn = event.target.closest('[data-action="select-platform"]');
  if (platformSelectBtn) {
    event.preventDefault();
    selectPlatform(platformSelectBtn.dataset.platformKey || "");
    return;
  }
  const platformEditBtn = event.target.closest('[data-action="edit-platform"]');
  if (platformEditBtn) {
    event.preventDefault();
    openPlatformModal(platformEditBtn.dataset.platformId || "");
    return;
  }
  const editBtn = event.target.closest('[data-action="edit-vehicle"]');
  if (editBtn) {
    event.preventDefault();
    openVehicleEdit(editBtn.dataset.vehicleId);
    return;
  }
  const productTypeBtn = event.target.closest('[data-action="product-category-filter"]');
  if (productTypeBtn) {
    event.preventDefault();
    const category = productTypeBtn.dataset.category || "";
    showTab("manual");
    renderProductCategoryOptions();
    const select = document.getElementById("productLibraryCategorySelect");
    if (select) select.value = category;
    renderProductLibrary();
    return;
  }
  const scoreStandardBtn = event.target.closest('[data-action="open-score-standard"]');
  if (scoreStandardBtn) {
    event.preventDefault();
    openScoreStandardModal(scoreStandardBtn.dataset.scoreVersion || "V1.0");
    return;
  }
  const browserCategory = event.target.closest("[data-browser-category]");
  if (browserCategory) {
    const mode = browserCategory.dataset.browserMode;
    if (mode === "fitment") {
      fitmentBrowserCategory = browserCategory.dataset.browserCategory || "全部";
      fitmentBrowserMake = "";
      renderFitmentOptions(state.current_product_detail || {});
    } else {
      vehicleBrowserCategory = browserCategory.dataset.browserCategory || "全部";
      vehicleBrowserMake = "";
      renderVehicleLibraryPicker();
    }
    return;
  }
  const browserMake = event.target.closest("[data-browser-make]");
  if (browserMake) {
    const mode = browserMake.dataset.browserMode;
    if (mode === "fitment") {
      fitmentBrowserMake = browserMake.dataset.browserMake || "";
      renderFitmentOptions(state.current_product_detail || {});
    } else {
      vehicleBrowserMake = browserMake.dataset.browserMake || "";
      renderVehicleLibraryPicker();
    }
    return;
  }
  const browserVehicle = event.target.closest("[data-browser-vehicle-key]");
  if (browserVehicle) {
    selectedVehicleKey = browserVehicle.dataset.browserVehicleKey || "";
    const selected = buildVehicleLibraryRows().find((row) => row.key === selectedVehicleKey);
    selectedVehicleMake = selected?.make || selectedVehicleMake;
    document.getElementById("vehicleLibraryPickerModal").classList.add("hidden");
    renderVehicleLibrary();
  }
});
document.getElementById("btnToggleSidebar").addEventListener("click", () => {
  document.body.classList.toggle("sidebarCollapsed");
  document.body.classList.remove("sidebarPeek");
  const collapsed = document.body.classList.contains("sidebarCollapsed");
  document.getElementById("btnToggleSidebar").textContent = collapsed ? ">" : "<";
  document.getElementById("btnToggleSidebar").title = collapsed ? "Show sidebar" : "Hide sidebar";
});
document.getElementById("sidebarHoverZone").addEventListener("mouseenter", () => {
  if (document.body.classList.contains("sidebarCollapsed")) document.body.classList.add("sidebarPeek");
});
document.querySelector(".sidebar").addEventListener("mouseleave", () => {
  if (document.body.classList.contains("sidebarCollapsed")) document.body.classList.remove("sidebarPeek");
});
document.getElementById("btnRefresh").addEventListener("click", loadDashboard);
document.getElementById("btnRefreshCategories").addEventListener("click", loadCategories);
document.getElementById("btnUploadCategory").addEventListener("click", uploadCategoryReport);
document.getElementById("categoryCreateForm")?.addEventListener("submit", createManualCategory);
document.getElementById("btnBackToCategories").addEventListener("click", () => showTab("categories"));
document.getElementById("categoryMetadataForm")?.addEventListener("submit", saveCategoryMetadata);
document.getElementById("btnUpdateCategorySamples")?.addEventListener("click", updateCurrentCategorySamples);
document.getElementById("btnPreviewMarketOverlay")?.addEventListener("click", previewMarketOverlay);
document.getElementById("btnImportMarketOverlay")?.addEventListener("click", importMarketOverlay);
document.querySelectorAll(".categorySubTab").forEach((button) => button.addEventListener("click", () => showCategorySubTab(button.dataset.categorySubtab)));
document.getElementById("productLibraryCategorySelect").addEventListener("change", renderProductLibrary);
document.getElementById("productLibraryTextFilter").addEventListener("input", renderProductLibrary);
document.getElementById("btnUpdateAllAmazon").addEventListener("click", updateAllAmazonInfo);
document.getElementById("btnClearProductLibraryFilter").addEventListener("click", () => {
  document.getElementById("productLibraryCategorySelect").value = "";
  document.getElementById("productLibraryTextFilter").value = "";
  renderProductLibrary();
});
document.getElementById("btnAnalysisSearch").addEventListener("click", searchAnalysis);
document.getElementById("btnAnalyzeSelected").addEventListener("click", analyzeSelected);
document.getElementById("analysisQuery").addEventListener("keydown", (event) => { if (event.key === "Enter") searchAnalysis(); });
document.getElementById("btnDeleteCurrentAsin").addEventListener("click", () => {
  const asin = String(state.current_product_detail?.asin || document.querySelector('#productEditForm [name="asin"]')?.value || "").trim().toUpperCase();
  deleteAsin(asin);
});

document.getElementById("btnUpload").addEventListener("click", async () => {
  const input = document.getElementById("fileInput");
  if (!input.files.length) return alert("Please complete the required field.");
  const fd = new FormData();
  [...input.files].forEach((file) => fd.append("files", file));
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
  document.getElementById("uploadResult").textContent = "正在全量重建历史数据，文件较多时会比较慢...";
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

document.getElementById("btnExportDatabase")?.addEventListener("click", async () => {
  const resultEl = document.getElementById("databaseBackupResult");
  resultEl.textContent = "正在生成 SQLite 数据库快照...";
  try {
    const res = await fetch("/api/database/export");
    if (!res.ok) throw new Error(await res.text());
    const blob = await res.blob();
    const filename = filenameFromDisposition(res.headers.get("content-disposition"), `AutoMarketIntel_DB_${todayStamp()}.sqlite`);
    const saved = await saveBlobWithPicker(blob, filename);
    resultEl.textContent = saved.picked
      ? `已保存数据库备份：${filename}`
      : `浏览器不支持选择文件夹，已按默认下载方式保存：${filename}`;
  } catch (err) {
    if (err?.name === "AbortError") {
      resultEl.textContent = "已取消保存。";
    } else {
      resultEl.textContent = err.message;
    }
  }
});

document.getElementById("btnCheckDatabaseBackup")?.addEventListener("click", async () => {
  const input = document.getElementById("databaseBackupInput");
  const resultEl = document.getElementById("databaseBackupResult");
  if (!input.files.length) return alert("请先选择一个 .sqlite/.db 备份文件。");
  const fd = new FormData();
  fd.append("file", input.files[0]);
  resultEl.textContent = "正在校验数据库备份...";
  try {
    const data = await api("/api/database/import-check", { method: "POST", body: fd });
    resultEl.textContent = JSON.stringify(data, null, 2);
  } catch (err) {
    resultEl.textContent = err.message;
  }
});

document.getElementById("btnImportDatabaseBackup")?.addEventListener("click", async () => {
  const input = document.getElementById("databaseBackupInput");
  const resultEl = document.getElementById("databaseBackupResult");
  if (!input.files.length) return alert("请先选择一个 .sqlite/.db 备份文件。");
  const first = confirm("导入数据库会用备份文件替换当前 SQLite 数据库。系统会先自动保存当前数据库快照。是否继续？");
  if (!first) return;
  const typed = prompt('二次确认：请输入 RESTORE_DATABASE 才会执行恢复。');
  if (typed !== "RESTORE_DATABASE") {
    resultEl.textContent = "已取消：二次确认不匹配。";
    return;
  }
  const fd = new FormData();
  fd.append("file", input.files[0]);
  fd.append("confirm", "RESTORE_DATABASE");
  resultEl.textContent = "正在导入并恢复数据库...";
  try {
    const data = await api("/api/database/import", { method: "POST", body: fd });
    resultEl.textContent = JSON.stringify(data, null, 2);
    await loadDashboard();
  } catch (err) {
    resultEl.textContent = err.message;
  }
});

document.getElementById("btnLoadScoreRanking")?.addEventListener("click", refreshScorePreview);
document.getElementById("scoreRankingVersion")?.addEventListener("change", refreshScorePreview);

document.getElementById("btnSaveScore")?.addEventListener("click", async () => {
  const payload = {
    version: document.getElementById("scoreVersion").value.trim(),
    notes: document.getElementById("scoreNotes").value.trim(),
    weights: collectScoreWeights(),
  };
  const data = await api("/api/score/save", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  document.getElementById("scoreResult").textContent = JSON.stringify(data, null, 2);
  await loadDashboard();
});

document.getElementById("btnCloseScoreStandardModal")?.addEventListener("click", () => {
  document.getElementById("scoreStandardModal")?.classList.add("hidden");
});

document.getElementById("scoreSampleForm")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  try {
    const data = await api("/api/score/samples", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    document.getElementById("scoreResult").textContent = `样品评分已保存，总分 ${fmt(data.total_score)}。`;
    form.reset();
    form.querySelector('[name="score_version"]').value = "V1.0";
    await loadDashboard();
  } catch (err) {
    document.getElementById("scoreResult").textContent = err.message;
  }
});


document.getElementById("btnBackToLibrary").addEventListener("click", () => showTab("manual"));
document.getElementById("btnFetchAmazon").addEventListener("click", async () => {
  const asin = document.querySelector('#productEditForm [name="asin"]').value.trim().toUpperCase();
  if (!asin) return alert("Please complete the required field.");
  document.getElementById("productEditResult").textContent = "正在获取 Amazon US 基础信息...";
  try {
    const data = await api("/api/amazon-url", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ asin }) });
    document.getElementById("productEditResult").textContent = data.warning || "Unknown";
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
  if (!asin) return alert("Please complete the required field.");
  try {
    const data = await api(`/api/product/${encodeURIComponent(asin)}/edit`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    document.getElementById("productEditResult").textContent = "Saved.";
    await loadDashboard();
    await openProductDetail(asin);
  } catch (err) {
    document.getElementById("productEditResult").textContent = err.message;
  }
});

document.getElementById("btnOpenVehiclePicker")?.addEventListener("click", () => {
  document.getElementById("fitmentCreatePane").classList.add("hidden");
  document.getElementById("fitmentSelectPane").classList.remove("hidden");
  document.getElementById("vehiclePickerModal").classList.remove("hidden");
  renderFitmentOptions(state.current_product_detail || {});
});

document.getElementById("btnCloseVehiclePicker").addEventListener("click", () => {
  document.getElementById("vehiclePickerModal").classList.add("hidden");
});

document.getElementById("btnOpenPlatformFitmentPicker").addEventListener("click", () => {
  document.getElementById("platformFitmentCreatePane").classList.add("hidden");
  document.getElementById("platformFitmentSelectPane").classList.remove("hidden");
  document.getElementById("platformFitmentModal").classList.remove("hidden");
  renderPlatformSelects(state.current_product_detail || {});
});

document.getElementById("btnAddUniversalPlatformFitment").addEventListener("click", async () => {
  const asin = String(state.current_product_detail?.asin || document.querySelector('#productEditForm [name="asin"]')?.value || "").trim().toUpperCase();
  if (!asin) return alert("Please complete the required field.");
  try {
    await api(`/api/product/${encodeURIComponent(asin)}/platform-fitments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        generic_fitment: true,
        platform_type: "通用适配",
        platform_name: "通用适配",
        fitment_confidence: "Medium",
        fitment_source: "Manual",
        verified_status: "Checked",
        fitment_note: "通用适配，不限定具体车型或平台。",
      }),
    });
    await loadDashboard();
    await openProductDetail(asin);
  } catch (err) {
    document.getElementById("productEditResult").textContent = err.message;
  }
});

document.getElementById("btnClosePlatformFitmentPicker").addEventListener("click", () => {
  document.getElementById("platformFitmentModal").classList.add("hidden");
});

document.getElementById("btnCloseHistoryDetailModal")?.addEventListener("click", () => {
  document.getElementById("historyDetailModal")?.classList.add("hidden");
});

document.getElementById("btnOpenVehicleLibraryPicker").addEventListener("click", () => {
  document.getElementById("vehicleLibraryPickerModal").classList.remove("hidden");
  renderVehicleLibraryPicker();
});

document.getElementById("btnCloseVehicleLibraryPicker").addEventListener("click", () => {
  document.getElementById("vehicleLibraryPickerModal").classList.add("hidden");
});

document.getElementById("vehicleLibraryPickerSearch").addEventListener("input", renderVehicleLibraryPicker);

document.getElementById("btnCloseVehicleEdit").addEventListener("click", () => {
  document.getElementById("vehicleEditModal").classList.add("hidden");
});

document.getElementById("vehicleEditForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  const vehicleId = payload.id;
  if (!vehicleId) return;
  try {
    await api(`/api/vehicles/${encodeURIComponent(vehicleId)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    document.getElementById("vehicleEditModal").classList.add("hidden");
    await loadDashboard();
    const asin = String(state.current_product_detail?.asin || "").trim().toUpperCase();
    if (asin && !document.getElementById("tab-productDetail").classList.contains("hidden")) {
      await openProductDetail(asin);
    } else {
      renderVehicleLibrary();
    }
    if (!document.getElementById("vehiclePickerModal").classList.contains("hidden")) {
      renderFitmentOptions(state.current_product_detail || {});
    }
  } catch (err) {
    alert(err.message);
  }
});

document.getElementById("btnOpenPlatformCreateModal").addEventListener("click", () => {
  openPlatformModal();
});

document.getElementById("btnClosePlatformCreateModal").addEventListener("click", () => {
  document.getElementById("platformCreateModal").classList.add("hidden");
});

document.getElementById("btnAddPlatformVehicleRow").addEventListener("click", () => {
  const previous = platformVehicleQuickRows[platformVehicleQuickRows.length - 1] || {};
  platformVehicleQuickRows.push({ year_range: previous.year_range || "", brand: previous.brand || "Chevrolet", model: "" });
  renderPlatformVehicleQuickRows();
});

document.getElementById("btnAddPlatformUrlRow")?.addEventListener("click", () => {
  platformUrlRows.push({ url: "", label: "", notes: "" });
  renderPlatformUrlRows();
});

document.getElementById("btnParsePlatformFitmentEvidence").addEventListener("click", () => {
  const input = document.getElementById("platformFitmentEvidenceText");
  const rows = parsePlatformFitmentEvidence(input?.value || "");
  if (!rows.length) return alert("Please complete the required field.");
  platformVehicleQuickRows = rows;
  renderPlatformVehicleQuickRows();
  document.getElementById("platformCreateResult").textContent = `Parsed ${rows.length} fitment rows.`;
  document.getElementById("platformVehicleQuickRows")?.scrollIntoView({ behavior: "smooth", block: "start" });
});

document.getElementById("platformCreateForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  payload.vehicle_rows = platformVehicleRowsPayload();
  payload.platform_urls = platformUrlRowsPayload();
  payload.representative_vehicles = payload.vehicle_rows.map((row) => [row.year_range, row.brand, row.model].filter(Boolean).join(" ")).join(" | ");
  if (!String(payload.platform_name || "").trim()) return alert("Please complete the required field.");
  const platformId = String(payload.id || "").trim();
  delete payload.id;
  try {
    const data = await api(platformId ? `/api/platforms/${encodeURIComponent(platformId)}` : "/api/platforms", {
      method: platformId ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    document.getElementById("platformCreateResult").textContent = "Saved.";
    form.reset();
    platformVehicleQuickRows = [{ year_range: "", brand: "Chevrolet", model: "" }];
    platformUrlRows = [{ url: "", label: "", notes: "" }];
    renderPlatformVehicleQuickRows();
    renderPlatformUrlRows();
    document.getElementById("platformCreateModal").classList.add("hidden");
    await loadDashboard();
    if (data.platform?.id) selectedPlatformKey = `platform_${data.platform.id}`;
    showTab("platforms");
    renderPlatformLibrary();
    document.getElementById("platformDetailView")?.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    document.getElementById("platformCreateResult").textContent = err.message;
  }
});

document.getElementById("fitmentCategorySelect").addEventListener("change", (event) => {
  fitmentBrowserCategory = event.currentTarget.value || "全部";
  fitmentBrowserMake = "";
  fitmentCascadeVehicleId = "";
  renderFitmentOptions(state.current_product_detail || {});
});

document.getElementById("fitmentMakeSelect").addEventListener("change", (event) => {
  fitmentBrowserMake = event.currentTarget.value || "";
  fitmentCascadeVehicleId = "";
  renderFitmentOptions(state.current_product_detail || {});
});

document.getElementById("fitmentModelSelect").addEventListener("change", (event) => {
  fitmentCascadeVehicleId = event.currentTarget.value || "";
  renderFitmentOptions(state.current_product_detail || {});
});

document.getElementById("btnShowCreateVehiclePane").addEventListener("click", () => {
  pendingFitmentVehicleIds = new Set();
  document.getElementById("fitmentSelectPane").classList.add("hidden");
  document.getElementById("fitmentCreatePane").classList.remove("hidden");
  renderSelectedVehicleSummary();
});

document.getElementById("btnBackToVehicleSelectPane").addEventListener("click", () => {
  clearModalVehicleForm();
  document.getElementById("fitmentCreatePane").classList.add("hidden");
  document.getElementById("fitmentSelectPane").classList.remove("hidden");
  renderFitmentOptions(state.current_product_detail || {});
});

document.getElementById("btnShowCreatePlatformFitmentPane").addEventListener("click", () => {
  document.getElementById("platformFitmentSelectPane").classList.add("hidden");
  document.getElementById("platformFitmentCreatePane").classList.remove("hidden");
  const select = document.getElementById("asinPlatformSelect");
  if (select) select.value = "";
  renderSelectedPlatformSummary(state.current_product_detail || {});
});

document.getElementById("btnBackToPlatformFitmentSelectPane").addEventListener("click", () => {
  document.getElementById("platformFitmentCreatePane").classList.add("hidden");
  document.getElementById("platformFitmentSelectPane").classList.remove("hidden");
  renderSelectedPlatformSummary(state.current_product_detail || {});
});

document.getElementById("asinPlatformSelect").addEventListener("change", () => {
  renderSelectedPlatformSummary(state.current_product_detail || {});
});

["modalVehicleBrand", "modalVehicleModel", "modalVehicleGeneration", "modalVehicleChassis", "modalVehicleYearRange", "modalVehicleEngine", "modalVehicleImageUrl"].forEach((id) => {
  document.getElementById(id).addEventListener("input", () => {
    syncModalVehicleToForm();
    renderSelectedVehicleSummary();
  });
});

document.getElementById("fitmentForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const asin = (form.elements.asin.value || "").trim().toUpperCase();
  if (!asin) return alert("Please complete the required field.");
  const payload = Object.fromEntries(new FormData(form).entries());
  syncModalVehicleToForm();
  Object.assign(payload, modalVehiclePayload());
  payload.vehicle_ids = selectedFitmentVehicleIds();
  if (!payload.vehicle_ids.length && (!(payload.brand || "").trim() || !(payload.model || "").trim())) {
    return alert("Please complete the required field.");
  }
  try {
    await api(`/api/product/${encodeURIComponent(asin)}/fitments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    pendingFitmentVehicleIds = new Set();
    clearModalVehicleForm();
    await loadDashboard();
    await openProductDetail(asin);
    document.getElementById("vehiclePickerModal").classList.add("hidden");
  } catch (err) {
    document.getElementById("productEditResult").textContent = err.message;
  }
});

document.getElementById("platformFitmentForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  const asin = String(payload.asin || "").trim().toUpperCase();
  if (!asin) return alert("Please complete the required field.");
  if (!String(payload.platform_id || "").trim() && !String(payload.platform_name || "").trim()) {
    return alert("Please complete the required field.");
  }
  try {
    await api(`/api/product/${encodeURIComponent(asin)}/platform-fitments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    await loadDashboard();
    await openProductDetail(asin);
    document.getElementById("platformFitmentModal").classList.add("hidden");
  } catch (err) {
    document.getElementById("productEditResult").textContent = err.message;
  }
});

async function deleteFitment(fitmentId) {
  const detail = state.current_product_detail || {};
  const asin = String(detail.asin || "").trim().toUpperCase();
  if (!asin || !fitmentId) return;
  if (!confirm("Delete this fitment?")) return;
  try {
    await api(`/api/product/${encodeURIComponent(asin)}/fitments/${encodeURIComponent(fitmentId)}`, { method: "DELETE" });
    await loadDashboard();
    await openProductDetail(asin);
  } catch (err) {
    document.getElementById("productEditResult").textContent = err.message;
  }
}

async function deletePlatformFitment(fitmentId) {
  const detail = state.current_product_detail || {};
  const asin = String(detail.asin || "").trim().toUpperCase();
  if (!asin || !fitmentId) return;
  if (!confirm("Delete this fitment?")) return;
  try {
    await api(`/api/product/${encodeURIComponent(asin)}/platform-fitments/${encodeURIComponent(fitmentId)}`, { method: "DELETE" });
    await loadDashboard();
    await openProductDetail(asin);
  } catch (err) {
    document.getElementById("productEditResult").textContent = err.message;
  }
}

document.getElementById("amazonUrlForm")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  document.getElementById("amazonUrlResult").textContent = "正在获取 Amazon US 基础信息...";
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
    document.getElementById("manualResult").textContent = result.message || "Unknown";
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
  if (!String(payload.asin || "").trim() && state.current_product_detail?.asin) {
    payload.asin = state.current_product_detail.asin;
  }
  payload.asin = String(payload.asin || "").trim().toUpperCase();
  payload.category_code = String(payload.category_code || "").trim().toLowerCase();
  payload.raw_text = String(payload.raw_text || "").trim();
  if (!payload.asin && !payload.raw_text) {
    document.getElementById("textEntryResult").textContent = "请输入 ASIN，或粘贴包含 ASIN 的产品文本；需要关联品类时再填 cat 编码。";
    return;
  }
  document.getElementById("textEntryResult").textContent = "正在保存 ASIN 信息...";
  try {
    const outputs = [];
    if (payload.asin) {
      outputs.push("正在获取 Amazon US 基础信息...");
      try {
        const amazonData = await api("/api/amazon-url", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ asin: payload.asin }),
        });
        outputs.push(`Amazon 基础信息已保存: ${amazonData.asin || payload.asin}`);
      } catch (err) {
        outputs.push(`Amazon 基础信息暂未获取成功: ${err.message}`);
      }
    }
    if (payload.raw_text || payload.category_code) {
      outputs.push("正在解析粘贴文本并生成适配建议...");
      const data = await api("/api/text-entry", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      const suggestion = data.parsed?.fitment_suggestion || {};
      const auto = data.parsed?.auto_fitments || {};
      outputs.push(`文本已保存到 ASIN: ${data.parsed?.asin || payload.asin || ""}`);
      if (data.parsed?.category_link) {
        const link = data.parsed.category_link;
        outputs.push(`已关联品类: ${link.category_code || payload.category_code} ${link.category_name || ""}`);
      } else if (payload.category_code) {
        outputs.push(`品类编码 ${payload.category_code} 已处理。`);
      }
      outputs.push(`系统建议适配类型: ${fitmentTypeLabels[suggestion.fitment_type] || suggestion.fitment_type || "待人工确认"}`);
      outputs.push(`候选车型: ${(suggestion.candidate_vehicles || []).length} 条；候选发动机: ${(suggestion.candidate_engines || []).length} 条；自动关联: ${auto.created || 0} 条。`);
      outputs.push("");
      outputs.push(JSON.stringify(data.parsed, null, 2));
    }
    document.getElementById("textEntryResult").textContent = outputs.join("\n");
    form.reset();
    await loadDashboard();
  } catch (err) {
    document.getElementById("textEntryResult").textContent = err.message;
  }
});

document.getElementById("authForm")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = document.getElementById("authPassword");
  const result = document.getElementById("authResult");
  const password = String(input?.value || "");
  if (result) result.textContent = "正在验证...";
  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password }),
    });
    if (!res.ok) {
      let detail = await res.text();
      try { detail = JSON.parse(detail).detail || detail; } catch {}
      throw new Error(detail || "密码不正确");
    }
    hideAuthOverlay();
    await loadDashboard();
  } catch (err) {
    if (result) result.textContent = err.message;
    input?.focus();
  }
});

document.getElementById("btnLogout")?.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  document.getElementById("status").textContent = "已退出，请输入访问密码";
  showAuthOverlay();
});

wireImageHoverPreview();

initializeAuthenticatedApp().catch((err) => {
  document.getElementById("status").textContent = `加载失败：${err.message}`;
});
