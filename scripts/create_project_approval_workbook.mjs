import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const inputPath = process.argv[2];
const outputPath = process.argv[3];
const previewDir = process.argv[4];
if (!inputPath || !outputPath || !previewDir) {
  throw new Error("usage: create_project_approval_workbook.mjs INPUT_JSON OUTPUT_XLSX PREVIEW_DIR");
}

const data = JSON.parse(await fs.readFile(inputPath, "utf8"));
await fs.mkdir(path.dirname(outputPath), { recursive: true });
await fs.mkdir(previewDir, { recursive: true });

const wb = Workbook.create();
const overview = wb.worksheets.add("评审总览");
const competitors = wb.worksheets.add("竞对价格带");
const brandSheet = wb.worksheets.add("品牌竞对");
const bandSheet = wb.worksheets.add("价格带汇总");
const modelSheet = wb.worksheets.add("GMV与利润");
const trendSheet = wb.worksheets.add("销量趋势");
const actionSheet = wb.worksheets.add("行动清单");
const notesSheet = wb.worksheets.add("数据口径");

const colors = {
  navy: "#12233F",
  blue: "#2563EB",
  cyan: "#0EA5E9",
  lightBlue: "#DBEAFE",
  yellow: "#FFF3A3",
  paleYellow: "#FFFBE6",
  green: "#16A34A",
  lightGreen: "#DCFCE7",
  orange: "#F59E0B",
  lightOrange: "#FEF3C7",
  red: "#DC2626",
  lightRed: "#FEE2E2",
  magenta: "#D946EF",
  gray: "#64748B",
  lightGray: "#F1F5F9",
  border: "#CBD5E1",
  white: "#FFFFFF",
};

function title(sheet, range, text, subtitle = "") {
  sheet.getRange(range).merge();
  const topLeft = range.split(":")[0];
  sheet.getRange(topLeft).values = [[text]];
  sheet.getRange(range).format = {
    fill: colors.navy,
    font: { bold: true, color: colors.white, size: 18 },
    verticalAlignment: "center",
    horizontalAlignment: "left",
  };
  sheet.getRange(range).format.rowHeight = 34;
  if (subtitle) {
    const row = Number(topLeft.match(/\d+/)[0]) + 1;
    const startCol = topLeft.match(/[A-Z]+/)[0];
    const endCol = range.split(":")[1].match(/[A-Z]+/)[0];
    const subRange = `${startCol}${row}:${endCol}${row}`;
    sheet.getRange(subRange).merge();
    sheet.getRange(`${startCol}${row}`).values = [[subtitle]];
    sheet.getRange(subRange).format = {
      fill: "#E8EEF7",
      font: { color: "#334155", size: 10 },
      wrapText: true,
      verticalAlignment: "center",
    };
    sheet.getRange(subRange).format.rowHeight = 30;
  }
}

function header(range) {
  range.format = {
    fill: colors.navy,
    font: { bold: true, color: colors.white },
    horizontalAlignment: "center",
    verticalAlignment: "center",
    wrapText: true,
    borders: { preset: "all", style: "thin", color: colors.border },
  };
}

function body(range) {
  range.format = {
    verticalAlignment: "center",
    borders: {
      insideHorizontal: { style: "thin", color: "#E2E8F0" },
      bottom: { style: "thin", color: "#E2E8F0" },
    },
  };
}

function safe(value, fallback = "") {
  return value === null || value === undefined ? fallback : value;
}

function percentile(sorted, p) {
  if (!sorted.length) return 0;
  const index = (sorted.length - 1) * p;
  const low = Math.floor(index);
  const high = Math.ceil(index);
  if (low === high) return sorted[low];
  return sorted[low] + (sorted[high] - sorted[low]) * (index - low);
}

function tier(value, low, high, labels = ["低", "中", "高"]) {
  if (value <= low) return labels[0];
  if (value <= high) return labels[1];
  return labels[2];
}

function escapeFileName(name) {
  return name.replace(/[\\/:*?"<>|]/g, "_");
}

// 评审总览
overview.showGridLines = false;
title(
  overview,
  "A1:O1",
  "北美性能改装产品线｜立项补救与六品类决策包",
  "结论先行：现阶段应申请“预研 + 小批验证”门，而不是直接承诺规模化上市；数据截至 2026-07-31。"
);

overview.getRange("A4:C4").merge();
overview.getRange("A4").values = [["你目前已完成"]];
overview.getRange("A5:C7").merge();
overview.getRange("A5").values = [[
  "市场洞察、GM/LS/LT/SBC机会链、六个候选方向、Amazon样本库与车型/平台适配基础。"
]];
overview.getRange("D4:G4").merge();
overview.getRange("D4").values = [["立项会未通过的核心缺口"]];
overview.getRange("D5:G7").merge();
overview.getRange("D5").values = [[
  "没有收敛到SKU级产品定义；竞对覆盖、中位价、供应商询价、贡献利润、首批SKU与验证计划尚未闭环。"
]];
overview.getRange("H4:K4").merge();
overview.getRange("H4").values = [["8月7日前最小可交付"]];
overview.getRange("H5:K7").merge();
overview.getRange("H5").values = [[
  "选定1个主项目 + 1个备选；完成竞对销售额70%覆盖；发出询价包；用目标成本红线先做利润门；形成跨部门责任人与截止日。"
]];
overview.getRange("L4:O4").merge();
overview.getRange("L4").values = [["建议立项顺序"]];
overview.getRange("L5:O7").merge();
overview.getRange("L5").values = [[
  "1）高压点火线：最快形成小批验证；2）AFM/DFM：市场大但需兼容与退货验证；3）油冷/AN/燃油管作为组合配套；4）排气头段待适配、合规和大件物流验证。"
]];
for (const [r, fill] of [["A4:C7", colors.lightGreen], ["D4:G7", colors.lightRed], ["H4:K7", colors.lightOrange], ["L4:O7", colors.lightBlue]]) {
  overview.getRange(r).format = {
    fill,
    font: { color: "#172033", bold: r.endsWith("4") },
    wrapText: true,
    verticalAlignment: "center",
    borders: { preset: "outside", style: "thin", color: colors.border },
  };
}
overview.getRange("A4:O4").format.font = { bold: true, color: "#172033" };
overview.getRange("A5:O7").format.rowHeight = 23;

const overviewHeaders = [
  "方向", "角色", "有效样本", "品类月销量", "品类月销售额USD", "立项目标范围月销售额",
  "范围占比", "成交均价", "Listing中位价", "主流价格带", "头部品牌",
  "头部品牌销售额占比", "品牌CR3(销售额)", "ASIN CR4(销售额)", "当前建议"
];
overview.getRange("A9:O9").values = [overviewHeaders];
header(overview.getRange("A9:O9"));
const overviewRows = data.categories.map((c) => {
  let recommendation = "";
  if (c.direction === "高压点火线") recommendation = "主项目：测试批";
  else if (c.direction === "AFM/DFM禁用器") recommendation = "备选/并行预研";
  else if (["AN管接头", "燃油管"].includes(c.direction)) recommendation = "组合配套，不单独立项";
  else if (c.direction === "排气头段") recommendation = "后置：适配/合规/物流";
  else recommendation = "配套利润品，先做套装定义";
  return [
    c.direction, c.role, c.effective_sample_count, c.monthly_sales, c.monthly_revenue,
    c.project_scope_monthly_revenue, c.project_scope_revenue_share, c.weighted_avg_price,
    c.median_listing_price, c.main_price_band, c.top_brand, c.top_brand_revenue_share,
    c.brand_cr3_revenue, c.asin_cr4_revenue, recommendation,
  ];
});
overview.getRange(`A10:O${9 + overviewRows.length}`).values = overviewRows;
body(overview.getRange(`A10:O${9 + overviewRows.length}`));
overview.getRange(`D10:D${9 + overviewRows.length}`).format.numberFormat = "#,##0";
overview.getRange(`E10:F${9 + overviewRows.length}`).format.numberFormat = "$#,##0";
overview.getRange(`G10:G${9 + overviewRows.length}`).format.numberFormat = "0.0%";
overview.getRange(`H10:I${9 + overviewRows.length}`).format.numberFormat = "$0.00";
overview.getRange(`L10:N${9 + overviewRows.length}`).format.numberFormat = "0.00%";
overview.getRange(`C10:C${9 + overviewRows.length}`).format.numberFormat = "0";
overview.getRange(`O10:O${9 + overviewRows.length}`).format.fill = colors.paleYellow;
overview.getRange(`A10:A${9 + overviewRows.length}`).format.font = { bold: true, color: colors.navy };

overview.getRange("A18:H18").merge();
overview.getRange("A18").values = [["为什么V2.4的GMV会被认为“比较模糊”"]];
overview.getRange("A19:H23").merge();
overview.getRange("A19").values = [[
  "① 50%“有效市场系数”是人为折扣，不是可验证的渠道渗透率；② 高压点火线和排气头段使用了全品类GMV，但其中含船机、农机、其他品牌车型、Mini Bike等非本项目范围；③ 油冷、AN接头、燃油管按“EVIL ENERGY销售额×20%”测算，这不是品类市占率，必须改名为“对标品牌规模比例”；④ 没有SKU数量、售价、目标月销、采购价、FBA/头尾程、推广和退款费率，无法证明贡献利润。"
]];
overview.getRange("I18:O18").merge();
overview.getRange("I18").values = [["转正前更现实的验收口径"]];
overview.getRange("I19:O23").merge();
overview.getRange("I19").values = [[
  "你无法单方面在7天内完成采购、打样、测评和上市，但可以完成一个合格产品经理应负责的“闭环发起”：目标客户与产品定义、Top竞对覆盖、目标售价与成本红线、RFQ询价包、风险清单、首批SKU/样品方案、责任人和里程碑。请尽快让直属负责人书面确认：转正看“正式立项通过”，还是看“阶段门交付物达到可决策”。"
]];
for (const r of ["A18:H18", "I18:O18"]) {
  overview.getRange(r).format = { fill: colors.navy, font: { bold: true, color: colors.white } };
}
for (const r of ["A19:H23", "I19:O23"]) {
  overview.getRange(r).format = {
    fill: colors.lightGray,
    wrapText: true,
    verticalAlignment: "top",
    borders: { preset: "outside", style: "thin", color: colors.border },
  };
}
overview.getRange("A19:O23").format.rowHeight = 24;
overview.freezePanes.freezeRows(9);
overview.getRange("A1:O23").format.font.name = "Microsoft YaHei";
const overviewWidths = [18, 14, 10, 14, 16, 18, 10, 12, 13, 12, 18, 16, 16, 16, 24];
overviewWidths.forEach((w, i) => overview.getRangeByIndexes(0, i, 30, 1).format.columnWidth = w);

// 竞对价格带
competitors.showGridLines = false;
title(
  competitors,
  "A1:AB1",
  "六品类竞对、价格带与70%销售额覆盖表",
  "橙色“70%覆盖集”是SOP要求优先完成的竞对调研范围；可按品类、立项范围、二级市场筛选。"
);
const compHeaders = [
  "品类", "立项范围", "收入排名", "70%覆盖集", "ASIN", "Amazon链接", "品牌", "卖家", "标题",
  "二级市场", "月销量", "月销售额USD", "销售额占比", "累计覆盖", "销量指数", "销售额指数",
  "综合竞争指数", "成交均价", "标价", "价格档", "销量档", "评分", "评论量", "适配对象",
  "平台标签", "图片URL", "样本状态", "数据来源"
];
competitors.getRange("A3:AB3").values = [compHeaders];
header(competitors.getRange("A3:AB3"));

const byCategory = new Map();
for (const row of data.samples) {
  if (!byCategory.has(row.direction)) byCategory.set(row.direction, []);
  byCategory.get(row.direction).push(row);
}
const compRows = [];
for (const row of data.samples) {
  const peers = byCategory.get(row.direction);
  const prices = peers.map((x) => x.price || 0).filter((x) => x > 0).sort((a, b) => a - b);
  const salesValues = peers.map((x) => x.monthly_sales || 0).sort((a, b) => a - b);
  const maxSales = Math.max(...salesValues, 1);
  const maxRevenue = Math.max(...peers.map((x) => x.monthly_revenue || 0), 1);
  const salesIndex = (row.monthly_sales || 0) / maxSales;
  const revenueIndex = (row.monthly_revenue || 0) / maxRevenue;
  const ratingIndex = (row.rating || 0) / 5;
  const composite = salesIndex * 0.4 + revenueIndex * 0.4 + ratingIndex * 0.2;
  compRows.push([
    row.direction,
    row.in_project_scope ? "是" : "否",
    row.rank_by_revenue,
    row.coverage_70 ? "70%覆盖集" : "补充参考",
    row.asin,
    row.amazon_url,
    safe(row.brand),
    safe(row.seller),
    safe(row.title),
    safe(row.market_segment),
    row.monthly_sales,
    row.monthly_revenue,
    row.revenue_share,
    row.cumulative_revenue_share,
    salesIndex,
    revenueIndex,
    composite,
    row.weighted_avg_price,
    row.price,
    tier(row.price || 0, percentile(prices, 0.33), percentile(prices, 0.67), ["低价", "中价", "高价"]),
    tier(row.monthly_sales || 0, percentile(salesValues, 0.33), percentile(salesValues, 0.67), ["低销量", "中销量", "高销量"]),
    row.rating,
    row.reviews,
    safe(row.vehicle_fitments),
    safe(row.platform_fitments),
    safe(row.image_url),
    safe(row.sample_status),
    safe(row.source_file),
  ]);
}
const compEnd = 3 + compRows.length;
competitors.getRange(`A4:AB${compEnd}`).values = compRows;
body(competitors.getRange(`A4:AB${compEnd}`));
competitors.getRange(`K4:L${compEnd}`).format.numberFormat = "#,##0.0";
competitors.getRange(`M4:Q${compEnd}`).format.numberFormat = "0.0%";
competitors.getRange(`R4:S${compEnd}`).format.numberFormat = "$0.00";
competitors.getRange(`V4:V${compEnd}`).format.numberFormat = "0.0";
competitors.getRange(`W4:W${compEnd}`).format.numberFormat = "#,##0";
competitors.getRange(`D4:D${compEnd}`).conditionalFormats.add("containsText", {
  text: "70%覆盖集", format: { fill: colors.lightOrange, font: { bold: true, color: "#92400E" } }
});
competitors.getRange(`B4:B${compEnd}`).conditionalFormats.add("containsText", {
  text: "否", format: { fill: colors.lightGray, font: { color: colors.gray } }
});
competitors.getRange(`K4:K${compEnd}`).conditionalFormats.add("dataBar", { color: colors.magenta, gradient: true });
competitors.getRange(`L4:L${compEnd}`).conditionalFormats.add("dataBar", { color: "#3B82F6", gradient: true });
competitors.getRange(`O4:Q${compEnd}`).conditionalFormats.add("dataBar", { color: colors.cyan, gradient: true });
competitors.getRange(`R4:S${compEnd}`).conditionalFormats.add("dataBar", { color: "#60A5FA", gradient: true });
competitors.getRange(`T4:T${compEnd}`).conditionalFormats.add("containsText", {
  text: "中价", format: { fill: colors.lightGreen, font: { color: "#166534" } }
});
competitors.getRange(`U4:U${compEnd}`).conditionalFormats.add("containsText", {
  text: "高销量", format: { fill: colors.lightGreen, font: { bold: true, color: "#166534" } }
});
competitors.getRange(`A3:AB${compEnd}`).format.font = { name: "Microsoft YaHei", size: 9 };
competitors.getRange(`I4:J${compEnd}`).format.wrapText = true;
competitors.getRange(`X4:Y${compEnd}`).format.wrapText = true;
competitors.getRange(`I4:I${compEnd}`).format.rowHeight = 38;
const compWidths = [16, 10, 9, 12, 13, 34, 18, 20, 45, 25, 11, 14, 12, 12, 11, 12, 13, 12, 10, 10, 10, 8, 10, 28, 22, 30, 20, 32];
compWidths.forEach((w, i) => competitors.getRangeByIndexes(0, i, compEnd + 2, 1).format.columnWidth = w);
competitors.tables.add(`A3:AB${compEnd}`, true, "CompetitorPriceTable").style = "TableStyleMedium2";
competitors.freezePanes.freezeRows(3);
competitors.freezePanes.freezeColumns(5);

// 品牌竞对
brandSheet.showGridLines = false;
title(brandSheet, "A1:J1", "品牌竞争格局", "市占率统一按有效保留样本的月销售额计算；重点区分“品牌份额”与“Listing数量份额”。");
brandSheet.getRange("A3:J3").values = [[
  "品类", "排名", "品牌", "ASIN数", "月销量", "月销售额USD", "销量占比", "销售额市占率", "成交均价", "判断"
]];
header(brandSheet.getRange("A3:J3"));
const brandRows = data.brands.map((r) => [
  r.direction, r.rank, r.brand, r.products, r.monthly_sales, r.monthly_revenue,
  r.sales_share, r.revenue_share, r.avg_price,
  r.rank === 1 ? "头部对标" : (r.revenue_share >= 0.05 ? "重点竞对" : "长尾参考"),
]);
const brandEnd = 3 + brandRows.length;
brandSheet.getRange(`A4:J${brandEnd}`).values = brandRows;
body(brandSheet.getRange(`A4:J${brandEnd}`));
brandSheet.getRange(`E4:F${brandEnd}`).format.numberFormat = "#,##0.0";
brandSheet.getRange(`G4:H${brandEnd}`).format.numberFormat = "0.00%";
brandSheet.getRange(`I4:I${brandEnd}`).format.numberFormat = "$0.00";
brandSheet.getRange(`F4:F${brandEnd}`).conditionalFormats.add("dataBar", { color: "#3B82F6", gradient: true });
brandSheet.getRange(`H4:H${brandEnd}`).conditionalFormats.add("dataBar", { color: colors.orange, gradient: true });
brandSheet.getRange(`J4:J${brandEnd}`).conditionalFormats.add("containsText", {
  text: "头部对标", format: { fill: colors.lightOrange, font: { bold: true, color: "#92400E" } }
});
[16, 8, 22, 10, 12, 16, 12, 14, 12, 14].forEach((w, i) => brandSheet.getRangeByIndexes(0, i, brandEnd + 2, 1).format.columnWidth = w);
brandSheet.tables.add(`A3:J${brandEnd}`, true, "BrandCompetitorTable").style = "TableStyleMedium2";
brandSheet.freezePanes.freezeRows(3);

// 价格带汇总
bandSheet.showGridLines = false;
title(bandSheet, "A1:H1", "价格带结构", "主流价格带按销售额最高的固定价格区间识别；成交均价与Listing中位价同时保留，避免被极端高价/低价样本误导。");
bandSheet.getRange("A3:H3").values = [[
  "品类", "价格带USD", "ASIN数", "月销量", "月销售额USD", "销量占比", "销售额占比", "用途"
]];
header(bandSheet.getRange("A3:H3"));
const bandRows = data.price_bands.map((r) => {
  const cat = data.categories.find((c) => c.category_id === r.category_id);
  return [
    r.direction, r.price_band, r.products, r.sales, r.monthly_revenue,
    r.sales_proportion, r.revenue_proportion,
    r.price_band === cat.main_price_band ? "主流价格带" : "补充价格带",
  ];
});
const bandEnd = 3 + bandRows.length;
bandSheet.getRange(`A4:H${bandEnd}`).values = bandRows;
body(bandSheet.getRange(`A4:H${bandEnd}`));
bandSheet.getRange(`D4:E${bandEnd}`).format.numberFormat = "#,##0.0";
bandSheet.getRange(`F4:G${bandEnd}`).format.numberFormat = "0.0%";
bandSheet.getRange(`E4:E${bandEnd}`).conditionalFormats.add("dataBar", { color: "#3B82F6", gradient: true });
bandSheet.getRange(`G4:G${bandEnd}`).conditionalFormats.add("dataBar", { color: colors.green, gradient: true });
bandSheet.getRange(`H4:H${bandEnd}`).conditionalFormats.add("containsText", {
  text: "主流价格带", format: { fill: colors.lightGreen, font: { bold: true, color: "#166534" } }
});
[16, 12, 10, 14, 16, 12, 13, 16].forEach((w, i) => bandSheet.getRangeByIndexes(0, i, bandEnd + 2, 1).format.columnWidth = w);
bandSheet.tables.add(`A3:H${bandEnd}`, true, "PriceBandTable").style = "TableStyleMedium2";
bandSheet.freezePanes.freezeRows(3);

// GMV与利润模型
modelSheet.showGridLines = false;
title(modelSheet, "A1:S1", "GMV情景、目标成本与利润门", "黄色单元格为待运营/采购确认的输入。50%有效市场系数只是V2.4假设，不是事实；请在评审会上确认。");
modelSheet.getRange("A4:B4").values = [["公共假设", "输入值"]];
header(modelSheet.getRange("A4:B4"));
const assumptions = [
  ["有效市场系数", 0.50],
  ["规划汇率 USD/CNY", 6.70],
  ["Amazon佣金率", 0.12],
  ["推广费率", 0.15],
  ["退款/售后率", 0.05],
  ["仓储及其他费率", 0.03],
  ["目标毛利率红线", 0.15],
  ["其他渠道/Amazon倍数", 0.50],
];
modelSheet.getRange("A5:B12").values = assumptions;
modelSheet.getRange("B5:B12").format.fill = colors.yellow;
modelSheet.getRange("B5:B5").format.numberFormat = "0%";
modelSheet.getRange("B7:B11").format.numberFormat = "0%";
modelSheet.getRange("B6:B6").format.numberFormat = "0.00";
modelSheet.getRange("B12:B12").format.numberFormat = "0%";
body(modelSheet.getRange("A5:B12"));

modelSheet.getRange("D4:S4").values = [[
  "方向", "目标口径", "V2.4月度基数", "修正后月度基数", "目标比例", "V2.4 Amazon年GMV(CNY)",
  "修正后Amazon年GMV(CNY)", "全渠道基准GMV(CNY)", "目标售价USD", "预计月销件数",
  "采购报价USD", "FBA费USD", "头程USD", "目标成本上限USD", "报价后毛利率", "利润门状态"
]];
header(modelSheet.getRange("D4:S4"));
const modelStart = 5;
const modelRows = data.categories.map((c) => [
  c.direction, c.target_basis, c.v24_target_base_monthly_revenue, c.target_base_monthly_revenue,
  c.target_ratio, null, null, null, c.median_listing_price, null, null, null, null, null, null, null,
]);
const modelEnd = modelStart + modelRows.length - 1;
modelSheet.getRange(`D${modelStart}:S${modelEnd}`).values = modelRows;
for (let r = modelStart; r <= modelEnd; r += 1) {
  modelSheet.getRange(`I${r}`).formulas = [[`=ROUND(F${r}*H${r}*$B$5*12*$B$6,0)`]];
  modelSheet.getRange(`J${r}`).formulas = [[`=ROUND(G${r}*H${r}*$B$5*12*$B$6,0)`]];
  modelSheet.getRange(`K${r}`).formulas = [[`=ROUND(J${r}*(1+$B$12),0)`]];
  modelSheet.getRange(`M${r}`).formulas = [[`=ROUND(G${r}*H${r}*$B$5/L${r},0)`]];
  modelSheet.getRange(`Q${r}`).formulas = [[`=ROUND(L${r}*(1-$B$7-$B$8-$B$9-$B$10-$B$11)-O${r}-P${r},2)`]];
  modelSheet.getRange(`R${r}`).formulas = [[`=IF(N${r}="","",((L${r}-N${r}-O${r}-P${r})-L${r}*($B$7+$B$8+$B$9+$B$10))/L${r})`]];
  modelSheet.getRange(`S${r}`).formulas = [[`=IF(N${r}="","待采购报价",IF(R${r}>=$B$11,"通过","不通过"))`]];
}
body(modelSheet.getRange(`D${modelStart}:S${modelEnd}`));
modelSheet.getRange(`F${modelStart}:G${modelEnd}`).format.numberFormat = "$#,##0";
modelSheet.getRange(`H${modelStart}:H${modelEnd}`).format.numberFormat = "0%";
modelSheet.getRange(`I${modelStart}:K${modelEnd}`).format.numberFormat = "¥#,##0";
modelSheet.getRange(`L${modelStart}:L${modelEnd}`).format.numberFormat = "$0.00";
modelSheet.getRange(`M${modelStart}:M${modelEnd}`).format.numberFormat = "#,##0";
modelSheet.getRange(`N${modelStart}:Q${modelEnd}`).format.numberFormat = "$0.00";
modelSheet.getRange(`R${modelStart}:R${modelEnd}`).format.numberFormat = "0.0%";
modelSheet.getRange(`N${modelStart}:P${modelEnd}`).format.fill = colors.yellow;
modelSheet.getRange(`S${modelStart}:S${modelEnd}`).conditionalFormats.add("containsText", {
  text: "待采购报价", format: { fill: colors.lightOrange, font: { bold: true, color: "#92400E" } }
});
modelSheet.getRange(`S${modelStart}:S${modelEnd}`).conditionalFormats.add("containsText", {
  text: "通过", format: { fill: colors.lightGreen, font: { bold: true, color: "#166534" } }
});
modelSheet.getRange(`S${modelStart}:S${modelEnd}`).conditionalFormats.add("containsText", {
  text: "不通过", format: { fill: colors.lightRed, font: { bold: true, color: "#991B1B" } }
});

modelSheet.getRange("D14:I14").merge();
modelSheet.getRange("D14").values = [["GMV口径修正说明"]];
modelSheet.getRange("D15:I19").merge();
modelSheet.getRange("D15").values = [[
  "高压点火线仅纳入GM LS/LT/SBC及其他GM线组；排气头段仅纳入LS Swap、GM SBC、原厂LS与GM LT。油冷、AN接头、燃油管仍按EVIL ENERGY品牌销售额的一定比例估算，因此“目标比例”不是品类市占率。正式立项前应进一步落到具体SKU、售价和销量。"
]];
modelSheet.getRange("J14:S14").merge();
modelSheet.getRange("J14").values = [["利润门怎么用"]];
modelSheet.getRange("J15:S19").merge();
modelSheet.getRange("J15").values = [[
  "采购报价未回来时，先把黄色费率和FBA/头程输入确认，系统会倒推出“目标成本上限”。这就是发给采购的红线。报价回来后填入采购报价，毛利率会自动计算。公司SOP的一般毛利红线为15%；批次整体15%，个别SKU下探需负责人确认。"
]];
for (const r of ["D14:I14", "J14:S14"]) modelSheet.getRange(r).format = { fill: colors.navy, font: { bold: true, color: colors.white } };
for (const r of ["D15:I19", "J15:S19"]) modelSheet.getRange(r).format = {
  fill: colors.lightGray, wrapText: true, verticalAlignment: "top",
  borders: { preset: "outside", style: "thin", color: colors.border },
};
modelSheet.getRange("D15:S19").format.rowHeight = 25;
const modelWidths = [18, 14, 2, 16, 25, 16, 16, 12, 18, 18, 18, 14, 14, 14, 14, 14, 14, 14, 14];
modelWidths.forEach((w, i) => modelSheet.getRangeByIndexes(0, i, 24, 1).format.columnWidth = w);
modelSheet.freezePanes.freezeRows(4);

// 销量趋势
trendSheet.showGridLines = false;
title(trendSheet, "A1:H1", "销量趋势证据", "系统当前只有AFM、AN管接头、排气头段具备25个月趋势；另外三个方向不能用“趋势稳定/增长”作强结论。");
trendSheet.getRange("A3:H3").values = [[
  "品类", "月份", "月销量", "月销售额USD", "均价", "来源工作表", "导入时间", "数据状态"
]];
header(trendSheet.getRange("A3:H3"));
const trendRows = data.trends.map((r) => [
  r.direction, r.period, r.monthly_sales, r.monthly_revenue, r.avg_price, r.source_sheet, r.imported_at, "有趋势数据"
]);
const trendEnd = 3 + trendRows.length;
trendSheet.getRange(`A4:H${trendEnd}`).values = trendRows;
body(trendSheet.getRange(`A4:H${trendEnd}`));
trendSheet.getRange(`C4:D${trendEnd}`).format.numberFormat = "#,##0";
trendSheet.getRange(`E4:E${trendEnd}`).format.numberFormat = "$0.00";
[16, 12, 14, 16, 12, 18, 22, 15].forEach((w, i) => trendSheet.getRangeByIndexes(0, i, trendEnd + 3, 1).format.columnWidth = w);
trendSheet.tables.add(`A3:H${trendEnd}`, true, "TrendDataTable").style = "TableStyleMedium2";
trendSheet.freezePanes.freezeRows(3);

const trendCoverage = data.categories.map((c) => {
  const count = data.trends.filter((t) => t.category_id === c.category_id).length;
  return [c.direction, count, count >= 12 ? "可用于趋势判断" : "缺失/不足，需补数据"];
});
trendSheet.getRange("J3:L3").values = [["方向", "月份数", "结论"]];
header(trendSheet.getRange("J3:L3"));
trendSheet.getRange(`J4:L${3 + trendCoverage.length}`).values = trendCoverage;
body(trendSheet.getRange(`J4:L${3 + trendCoverage.length}`));
trendSheet.getRange(`L4:L${3 + trendCoverage.length}`).conditionalFormats.add("containsText", {
  text: "缺失", format: { fill: colors.lightRed, font: { bold: true, color: "#991B1B" } }
});
[18, 10, 24].forEach((w, i) => trendSheet.getRangeByIndexes(0, 9 + i, 12, 1).format.columnWidth = w);

// Dashboard chart using overview summary
overview.getRange("Q9:S9").values = [["方向", "品类月销售额", "立项目标范围"]];
overview.getRange("Q10:S10").formulas = [["=A10", "=E10", "=F10"]];
overview.getRange(`Q10:S${9 + overviewRows.length}`).fillDown();
overview.getRange(`R10:S${9 + overviewRows.length}`).format.numberFormat = "$#,##0";
const revenueChart = overview.charts.add("bar", overview.getRange(`Q9:S${9 + overviewRows.length}`));
revenueChart.title = "六品类规模 vs 立项目标范围（月销售额USD）";
revenueChart.hasLegend = true;
revenueChart.xAxis = { axisType: "textAxis" };
revenueChart.yAxis = { numberFormatCode: "$#,##0" };
revenueChart.setPosition("Q1", "Z16");
overview.getRange("Q1:Z16").format.columnWidth = 12;

// 行动清单
actionSheet.showGridLines = false;
title(actionSheet, "A1:I1", "8月7日前立项补救行动清单", "目标不是在一周内完成量产，而是把阶段门材料补到“可决策、可追责、可继续”的程度。");
actionSheet.getRange("A3:I3").values = [[
  "阶段门", "动作", "责任人", "协同部门", "截止日", "状态", "交付证据", "通过标准", "风险/备注"
]];
header(actionSheet.getRange("A3:I3"));
const actionRows = [
  ["市场洞察", "冻结六方向当前样本和价格/竞对口径", "产品经理", "数据", new Date("2026-07-31"), "已完成", "本工作簿", "口径清晰、可追溯", "后续数据变动需重跑"],
  ["产品规划", "确定1个主项目+1个备选，不再以六方向同时正式立项", "产品经理/负责人", "运营", new Date("2026-08-01"), "待确认", "项目优先级会议纪要", "负责人签字/群内确认", "建议主项目高压点火线，备选AFM/DFM"],
  ["竞对调研", "逐品类核验覆盖销售额70%的ASIN、价格、适配、卖点", "产品经理", "运营/数据", new Date("2026-08-02"), "进行中", "竞对价格带页+核验备注", "覆盖≥70%，排除错类", "排气和Wire必须按GM范围"],
  ["产品定义", "主项目形成Top10候选SKU、适配边界、BOM/套装定义", "产品经理", "研发/质量", new Date("2026-08-02"), "未开始", "产品定义一页纸+Top10清单", "客户/场景/规格/差异化明确", "不能只写品类名"],
  ["询价发起", "向采购发RFQ：至少头/中/尾3家供应商，包含目标成本红线", "产品经理", "采购", new Date("2026-08-01"), "未开始", "RFQ邮件/群记录/询价表", "采购确认接单与返回时间", "报价未回也要保留已发起证据"],
  ["供应评估", "收集价格、MOQ、交期、产能、包装、质量标准", "采购", "产品/质量", new Date("2026-08-04"), "待协同", "供应商选择矩阵", "至少3家可比", "若未返回，记录阻塞人和新截止日"],
  ["利润过滤", "按中位价/目标售价录入采购价、FBA、头尾程、推广、退款费率", "产品经理", "运营/采购", new Date("2026-08-05"), "待报价", "GMV与利润页/系统测算", "批次整体毛利≥15%或例外获批", "不要把GMV当利润"],
  ["样品验证", "定义样品购买、装车/台架、兼容、漏油/报码/耐久检查项", "产品经理", "质量/研发", new Date("2026-08-05"), "未开始", "样品验证计划", "测试项、责任人、时间、判退标准明确", "8/7前未必完成测试，但必须完成计划"],
  ["预评审", "与负责人、运营、采购做30分钟红队预审", "产品经理", "运营/采购/质量", new Date("2026-08-06"), "未开始", "问题清单与关闭状态", "重大问题有责任人和日期", "提前暴露而非会上首次出现"],
  ["阶段门决策", "申请预研/小批验证，而不是直接规模化上市", "项目负责人", "评审组", new Date("2026-08-07"), "未开始", "决策纪要", "立项/有条件立项/暂缓三选一", "有条件项必须注明责任人与日期"],
  ["转正口径", "让直属负责人书面确认转正验收看正式立项还是阶段门交付", "本人/直属负责人", "HR", new Date("2026-08-01"), "必须确认", "聊天/邮件纪要", "验收标准明确", "这是管理边界，不应靠猜"],
];
const actionEnd = 3 + actionRows.length;
actionSheet.getRange(`A4:I${actionEnd}`).values = actionRows;
body(actionSheet.getRange(`A4:I${actionEnd}`));
actionSheet.getRange(`E4:E${actionEnd}`).format.numberFormat = "yyyy-mm-dd";
actionSheet.getRange(`F4:F${actionEnd}`).dataValidation = {
  rule: { type: "list", values: ["已完成", "进行中", "待确认", "未开始", "待协同", "待报价", "必须确认"] }
};
for (const [textValue, fill, fontColor] of [
  ["已完成", colors.lightGreen, "#166534"],
  ["进行中", colors.lightBlue, "#1D4ED8"],
  ["未开始", colors.lightGray, "#475569"],
  ["待报价", colors.lightOrange, "#92400E"],
  ["必须确认", colors.lightRed, "#991B1B"],
]) {
  actionSheet.getRange(`F4:F${actionEnd}`).conditionalFormats.add("containsText", {
    text: textValue, format: { fill, font: { bold: true, color: fontColor } }
  });
}
actionSheet.getRange(`B4:I${actionEnd}`).format.wrapText = true;
actionSheet.getRange(`A4:I${actionEnd}`).format.rowHeight = 46;
[14, 34, 18, 18, 12, 12, 30, 28, 32].forEach((w, i) => actionSheet.getRangeByIndexes(0, i, actionEnd + 3, 1).format.columnWidth = w);
actionSheet.tables.add(`A3:I${actionEnd}`, true, "ActionPlanTable").style = "TableStyleMedium2";
actionSheet.freezePanes.freezeRows(3);

// 数据口径
notesSheet.showGridLines = false;
title(notesSheet, "A1:H1", "数据口径、限制与评审使用说明", "本页用于防止评审会上把预测、事实、目标和待补数据混在一起。");
notesSheet.getRange("A3:B3").values = [["主题", "口径/结论"]];
header(notesSheet.getRange("A3:B3"));
const notes = [
  ["系统数据", `来源：${data.database}；抽取日期：${data.generated_at}。`],
  ["有效样本", "按系统“有效保留样本”口径：ASIN存在、未人工剔除、样本质量风险分<70且月销售额>0；全局删除ASIN不进入计算。"],
  ["销售额市占率", "品牌月销售额 ÷ 当前品类有效样本月销售额；显示为百分比，保留两位小数。"],
  ["竞对覆盖", "样本按月销售额降序，累计到至少70%的ASIN标为“70%覆盖集”；这对应公司SOP的竞对调研最低覆盖要求。"],
  ["成交均价", "样本月销售额 ÷ 月销量；品类成交均价也是总销售额÷总销量。"],
  ["Listing中位价", "有效样本标价的中位数；比简单均价更不容易被极端价影响。"],
  ["主流价格带", "固定价格桶中月销售额最高的区间，不等于推荐售价；推荐售价需结合产品定位和竞对组。"],
  ["立项目标范围", "高压点火线剔除船机、农机、非GM车型等；排气头段剔除Mini Bike、Ford、HEMI及其他车型。其余方向暂按全品类或对标品牌口径。"],
  ["V2.4 GMV公式", "月度基数 × 有效市场系数 × 目标比例 × 12 × 汇率。50%有效系数为可编辑假设，不是数据事实。"],
  ["目标比例歧义", "AFM、Wire、排气使用品类目标份额；油冷、AN接头、燃油管使用EVIL ENERGY销售额的20%，应称“对标品牌规模比例”，不能称品类市占率。"],
  ["趋势数据", "仅AFM、AN管接头、排气头段有约25个月趋势；Wire、油冷、燃油管缺趋势，不能用“增长稳定”作为强结论。"],
  ["采购边界", "公司SOP指出寻源询价需要产品参与并协同采购；产品经理负责需求、竞对、目标售价/成本红线和RFQ，采购负责供应商报价与商务信息。"],
  ["利润门", "公司SOP一般产品毛利红线15%；批次整体15%，个别SKU下探需预立项确认。必须录入采购、包装、FBA/头尾程、推广、退款等费率。"],
  ["IPD阶段判断", "当前已经完成市场洞察，产品规划部分完成；尚未完整进入项目评审门。现阶段合理申请“预研+小批验证”，不是直接详细开发/规模上市。"],
  ["建议主项目", "高压点火线最容易在8月7日前闭合产品定义、适配、供应询价和样品计划；AFM/DFM市场更大，但电子兼容、报码、车型/发动机边界与退货风险验证更重。"],
  ["组合策略", "AN接头、燃油管更适合作为LS项目配套和客单提升，不宜单独以高GMV作为首个主立项；头部品牌销售额份额高，进入需靠套装/BOM/适配内容而非单纯低价。"],
  ["文件依据", "开品SOPV2.1：立项需品类矩阵、选型宽表、商品清单、备货、供应调研；竞对覆盖70%；需中位价、费率、询价与利润过滤。V2.4：自身已将项目定义为“预研+小批验证”，并注明正式开发前仍需询价、贡献利润、适配、质量和小批验证。"],
];
notesSheet.getRange(`A4:B${3 + notes.length}`).values = notes;
body(notesSheet.getRange(`A4:B${3 + notes.length}`));
notesSheet.getRange(`A4:A${3 + notes.length}`).format = {
  fill: colors.lightBlue, font: { bold: true, color: colors.navy },
  verticalAlignment: "top", wrapText: true,
};
notesSheet.getRange(`B4:B${3 + notes.length}`).format.wrapText = true;
notesSheet.getRange(`A4:B${3 + notes.length}`).format.rowHeight = 46;
notesSheet.getRange(`A1:A${3 + notes.length}`).format.columnWidth = 22;
notesSheet.getRange(`B1:B${3 + notes.length}`).format.columnWidth = 100;
notesSheet.freezePanes.freezeRows(3);

// Global typeface and verification.
for (const sheet of [overview, competitors, brandSheet, bandSheet, modelSheet, trendSheet, actionSheet, notesSheet]) {
  const used = sheet.getUsedRange();
  used.format.font.name = "Microsoft YaHei";
}

// Export first so workbook is preserved even if one preview is too large.
const xlsx = await SpreadsheetFile.exportXlsx(wb);
await xlsx.save(outputPath);

const previewSpecs = [
  ["评审总览", "评审总览.png", 0.85],
  ["竞对价格带", "竞对价格带.png", 0.45],
  ["品牌竞对", "品牌竞对.png", 0.55],
  ["价格带汇总", "价格带汇总.png", 0.8],
  ["GMV与利润", "GMV与利润.png", 0.8],
  ["销量趋势", "销量趋势.png", 0.7],
  ["行动清单", "行动清单.png", 0.8],
  ["数据口径", "数据口径.png", 0.8],
];
const previewResults = [];
for (const [sheetName, fileName, scale] of previewSpecs) {
  try {
    const image = await wb.render({ sheetName, autoCrop: "all", scale, format: "png" });
    const target = path.join(previewDir, fileName);
    await fs.writeFile(target, new Uint8Array(await image.arrayBuffer()));
    previewResults.push({ sheetName, target, ok: true });
  } catch (error) {
    previewResults.push({ sheetName, ok: false, error: String(error) });
  }
}

const formulaChecks = {};
for (const sheetName of ["评审总览", "GMV与利润"]) {
  formulaChecks[sheetName] = await wb.inspect({
    kind: "formula",
    sheetId: sheetName,
    range: sheetName === "评审总览" ? "Q9:S15" : "D4:S10",
    maxChars: 12000,
    options: { maxResults: 200 },
  });
}

await fs.writeFile(
  path.join(previewDir, "verification.json"),
  JSON.stringify({
    workbook: outputPath,
    previewResults,
    formulaChecks,
    sheets: ["评审总览", "竞对价格带", "品牌竞对", "价格带汇总", "GMV与利润", "销量趋势", "行动清单", "数据口径"],
    rowCounts: {
      competitors: compRows.length,
      brands: brandRows.length,
      priceBands: bandRows.length,
      trends: trendRows.length,
    },
  }, null, 2),
  "utf8"
);

console.log(JSON.stringify({
  outputPath,
  previewDir,
  previews: previewResults,
  counts: { competitors: compRows.length, brands: brandRows.length, bands: bandRows.length, trends: trendRows.length },
}));
