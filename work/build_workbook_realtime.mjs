import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";


const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const outputDir = path.join(root, "outputs", "实时更新");
const outputPath = process.env.ETF_OUTPUT_PATH
  ? path.resolve(process.env.ETF_OUTPUT_PATH)
  : path.join(outputDir, "ETF资金流复盘_实时更新.xlsx");
const previewDir = path.join(here, "previews");

const colors = {
  navy: "#17365D",
  blue: "#4472C4",
  lightBlue: "#D9EAF7",
  paleBlue: "#EEF5FB",
  paleGreen: "#E2F0D9",
  red: "#C00000",
  paleRed: "#FCE4D6",
  paleGold: "#FFF2CC",
  border: "#D9E2F3",
  text: "#1F1F1F",
  white: "#FFFFFF",
};

const orderedSheets = [
  "复盘总览",
  "口径与分类",
  "汇金ETF名单",
  "汇金日度复盘",
  "汇金窗口与贡献",
  "汇金连续与异常",
  "汇金资金流热力图",
  "科技ETF名单",
  "科技日度复盘",
  "科技横向比较",
  "复盘图表",
  "来源与检查",
];

const groupOrder = ["宽基科技", "半导体与电子", "AI算力、通信、软件", "机器人与自动化"];
const chartGroupLabels = new Map([
  ["宽基科技", "宽基科技"],
  ["半导体与电子", "半导体/电子"],
  ["AI算力、通信、软件", "AI/算力/通信/软件"],
  ["机器人与自动化", "机器人/自动化"],
]);

function parseCsv(text) {
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const char = text[i];
    if (quoted) {
      if (char === '"' && text[i + 1] === '"') {
        cell += '"';
        i += 1;
      } else if (char === '"') quoted = false;
      else cell += char;
    } else if (char === '"') quoted = true;
    else if (char === ",") {
      row.push(cell);
      cell = "";
    } else if (char === "\n") {
      row.push(cell.replace(/\r$/, ""));
      rows.push(row);
      row = [];
      cell = "";
    } else cell += char;
  }
  if (cell.length || row.length) {
    row.push(cell.replace(/\r$/, ""));
    rows.push(row);
  }
  return rows.filter((item) => item.some((value) => value !== ""));
}

function coerce(value, header) {
  if (value === "") return null;
  if (header.includes("日期") || /^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const date = new Date(`${value}T00:00:00+08:00`);
    if (!Number.isNaN(date.getTime())) return date;
  }
  if (header.includes("基金代码") || header === "行情代表ETF" || header === "60日净流入第一ETF") return value;
  if (/^-?\d+(\.\d+)?(?:e[+-]?\d+)?$/i.test(value)) return Number(value);
  return value;
}

async function readCsv(filename) {
  const text = (await fs.readFile(path.join(here, filename), "utf8")).replace(/^\uFEFF/, "");
  const rows = parseCsv(text);
  const headers = rows[0];
  return [headers, ...rows.slice(1).map((row) => headers.map((header, index) => coerce(row[index] ?? "", header)))];
}

function colName(index) {
  let value = index + 1;
  let name = "";
  while (value > 0) {
    const rem = (value - 1) % 26;
    name = String.fromCharCode(65 + rem) + name;
    value = Math.floor((value - 1) / 26);
  }
  return name;
}

function tableRange(rows, startRow = 1) {
  return `A${startRow}:${colName(rows[0].length - 1)}${startRow + rows.length - 1}`;
}

function styleTable(sheet, rows, options = {}) {
  const startRow = options.startRow ?? 1;
  const endRow = startRow + rows.length - 1;
  const lastCol = colName(rows[0].length - 1);
  const range = sheet.getRange(`A${startRow}:${lastCol}${endRow}`);
  range.format.font = { name: "Microsoft YaHei", size: 10, color: colors.text };
  range.format.borders = { preset: "inside", style: "thin", color: colors.border };
  range.format.verticalAlignment = "center";
  const header = sheet.getRange(`A${startRow}:${lastCol}${startRow}`);
  header.format.fill = colors.navy;
  header.format.font = { name: "Microsoft YaHei", size: 10, bold: true, color: colors.white };
  header.format.horizontalAlignment = "center";
  header.format.verticalAlignment = "center";
  header.format.wrapText = true;
  header.format.rowHeight = 36;
  sheet.showGridLines = false;
  range.format.autofitColumns();
  range.format.autofitRows();
  rows[0].forEach((headerName, index) => {
    const columnName = colName(index);
    const column = sheet.getRange(`${columnName}${startRow + 1}:${columnName}${endRow}`);
    if (String(headerName).includes("日期")) column.format.numberFormat = "yyyy-mm-dd";
    if (String(headerName).includes("亿元")) column.format.numberFormat = "0.00;[Red]-0.00;-";
    if (String(headerName).includes("(%)")) column.format.numberFormat = "0.00;[Red]-0.00;-";
    if (String(headerName).includes("单位净值")) column.format.numberFormat = "0.0000";
    if (String(headerName).includes("基金代码") || String(headerName).includes("代表ETF") || String(headerName).includes("第一ETF")) {
      column.format.numberFormat = "@";
    }
  });
  Object.entries(options.widths ?? {}).forEach(([column, width]) => {
    sheet.getRange(`${column}:${column}`).format.columnWidth = width;
  });
  (options.wrapColumns ?? []).forEach((column) => {
    sheet.getRange(`${column}${startRow}:${column}${endRow}`).format.wrapText = true;
  });
}

function addTitle(sheet, title, subtitle, width = 10) {
  const lastCol = colName(width - 1);
  sheet.getRange(`A1:${lastCol}1`).merge();
  sheet.getRange("A1").values = [[title]];
  sheet.getRange("A1").format.fill = colors.navy;
  sheet.getRange("A1").format.font = { name: "Microsoft YaHei", size: 18, bold: true, color: colors.white };
  sheet.getRange("A1").format.rowHeight = 34;
  sheet.getRange(`A2:${lastCol}2`).merge();
  sheet.getRange("A2").values = [[subtitle]];
  sheet.getRange("A2").format.fill = colors.lightBlue;
  sheet.getRange("A2").format.font = { name: "Microsoft YaHei", size: 10, color: colors.text };
  sheet.getRange("A2").format.wrapText = true;
  sheet.getRange("A2").format.rowHeight = 32;
}

function addDataSheet(workbook, name, rows, description, options = {}) {
  const sheet = workbook.worksheets.add(name);
  addTitle(sheet, name, description, Math.max(rows[0].length, 8));
  sheet.getRange(tableRange(rows, 4)).values = rows;
  styleTable(sheet, rows, { ...options, startRow: 4 });
  sheet.freezePanes.freezeRows(4);
  return sheet;
}

function applyFlowFormatting(sheet, rows, startRow = 4) {
  rows[0].forEach((header, index) => {
    if (String(header).includes("净流入/流出")) {
      const column = colName(index);
      const endRow = startRow + rows.length - 1;
      const range = sheet.getRange(`${column}${startRow + 1}:${column}${endRow}`);
      range.conditionalFormats.addCellIs({ operator: "greaterThan", formula: 0, format: { font: { color: colors.red }, fill: colors.paleRed } });
      range.conditionalFormats.addCellIs({ operator: "lessThan", formula: 0, format: { font: { color: "#008000" }, fill: colors.paleGreen } });
    }
  });
}

function number(row, headers, name) {
  return Number(row[headers.indexOf(name)] ?? 0);
}

function value(row, headers, name) {
  return row[headers.indexOf(name)];
}

function dateText(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function addChart(chartSheet, sourceSheet, range, type, title, fromCell, toCell, legendPosition = "bottom") {
  const chart = chartSheet.charts.add(type, sourceSheet.getRange(range));
  chart.titleText = title;
  chart.hasLegend = true;
  chart.legend.position = legendPosition;
  chart.setPosition(fromCell, toCell);
  return chart;
}

async function main() {
  const metadata = JSON.parse(await fs.readFile(path.join(here, "metadata.json"), "utf8"));
  const csvFiles = {
    pool: "huijin_pool.csv",
    huijinDaily: "huijin_daily.csv",
    huijinWindow: "huijin_window.csv",
    contribution: "huijin_contribution.csv",
    anomalies: "huijin_anomalies.csv",
    heatmap: "huijin_heatmap.csv",
    techList: "tech_list.csv",
    techDaily: "tech_daily.csv",
    techSummary: "tech_summary.csv",
    windowSummary: "window_summary.csv",
  };
  const entries = await Promise.all(Object.entries(csvFiles).map(async ([key, filename]) => [key, await readCsv(filename)]));
  const data = Object.fromEntries(entries);
  const workbook = Workbook.create();

  const overview = workbook.worksheets.add("复盘总览");
  overview.showGridLines = false;
  addTitle(overview, "ETF资金流复盘", `数据截至 ${metadata.report_date}。正值为净流入，负值为净流出；汇金相关ETF资金变化不等同于汇金本人买卖。`, 12);
  overview.getRange("A4:B9").values = [
    ["项目", "当前状态"],
    ["数据截止日", new Date(`${metadata.report_date}T00:00:00+08:00`)],
    ["汇金ETF数量", metadata.huijin_count],
    ["科技ETF数量", metadata.tech_count],
    ["可回溯区间", `${metadata.share_history_start} 至 ${metadata.share_history_end}`],
    ["更新方式", "运行 update_all.ps1，增量补齐份额并重建工作簿"],
  ];
  overview.getRange("A4:B9").format.borders = { preset: "all", style: "thin", color: colors.border };
  overview.getRange("A4:B9").format.font = { name: "Microsoft YaHei", size: 10, color: colors.text };
  overview.getRange("A4:B4").format.fill = colors.navy;
  overview.getRange("A4:B4").format.font = { bold: true, color: colors.white };
  overview.getRange("A4:B4").format.horizontalAlignment = "center";
  overview.getRange("B5").format.numberFormat = "yyyy-mm-dd";
  overview.getRange("A:A").format.columnWidth = 22;
  overview.getRange("B:B").format.columnWidth = 52;

  const summaryHeaders = data.windowSummary[0];
  const summaryRows = data.windowSummary.slice(1);
  const latestReviewRows = [...summaryRows].sort((left, right) => number(right, summaryHeaders, "5日累计净流入/流出(亿元)") - number(left, summaryHeaders, "5日累计净流入/流出(亿元)"));
  const latestHuijin = summaryRows.find((row) => value(row, summaryHeaders, "资金流分组") === "汇金ETF固定名单");
  const overviewTable = [
    ["分析分组", "5日累计(亿元)", "10日累计(亿元)", "20日累计(亿元)", "60日累计(亿元)", "60日强度(%)"],
    ...summaryRows.map((row) => [
      value(row, summaryHeaders, "资金流分组"),
      number(row, summaryHeaders, "5日累计净流入/流出(亿元)"),
      number(row, summaryHeaders, "10日累计净流入/流出(亿元)"),
      number(row, summaryHeaders, "20日累计净流入/流出(亿元)"),
      number(row, summaryHeaders, "60日累计净流入/流出(亿元)"),
      number(row, summaryHeaders, "60日资金流强度(%)"),
    ]),
  ];
  overview.getRange("A11:F11").merge();
  overview.getRange("A11").values = [["5/10/20/60日资金流核心结果"]];
  overview.getRange("A11").format.fill = colors.navy;
  overview.getRange("A11").format.font = { bold: true, color: colors.white };
  overview.getRange(tableRange(overviewTable, 12)).values = overviewTable;
  styleTable(overview, overviewTable, { startRow: 12, widths: { A: 24, B: 18, C: 18, D: 18, E: 18, F: 16 } });
  applyFlowFormatting(overview, overviewTable, 12);
  overview.getRange("H4:L4").merge();
  overview.getRange("H4").values = [["自动复盘要点"]];
  overview.getRange("H4").format.fill = colors.navy;
  overview.getRange("H4").format.font = { bold: true, color: colors.white };
  overview.getRange("H5:L8").merge();
  overview.getRange("H5").values = [[
    `近5日：汇金相关ETF${number(latestHuijin, summaryHeaders, "5日累计净流入/流出(亿元)") >= 0 ? "净流入" : "净流出"}${Math.abs(number(latestHuijin, summaryHeaders, "5日累计净流入/流出(亿元)")).toFixed(2)}亿元；科技中${value(latestReviewRows[0], summaryHeaders, "资金流分组")}最强（${number(latestReviewRows[0], summaryHeaders, "5日累计净流入/流出(亿元)").toFixed(2)}亿元），${value(latestReviewRows.at(-1), summaryHeaders, "资金流分组")}最弱（${number(latestReviewRows.at(-1), summaryHeaders, "5日累计净流入/流出(亿元)").toFixed(2)}亿元）。详见“汇金窗口与贡献”和“科技横向比较”。`,
  ]];
  overview.getRange("H5").format.fill = colors.paleGold;
  overview.getRange("H5").format.font = { name: "Microsoft YaHei", size: 10, color: colors.text };
  overview.getRange("H5").format.wrapText = true;
  overview.getRange("H5:L8").format.borders = { preset: "outside", style: "thin", color: colors.border };
  overview.getRange("H:L").format.columnWidth = 16;
  overview.freezePanes.freezeRows(2);

  const methodology = workbook.worksheets.add("口径与分类");
  methodology.showGridLines = false;
  addTitle(methodology, "口径与分类", "先统一计算、样本和分类口径；本页也是阅读其他工作表时的字段说明。", 8);
  const methodRows = [
    ["项目", "公式/规则", "用处"],
    ["日度净流入/流出", "(当日基金份额-上一交易日基金份额)×最新单位净值÷100,000,000", "估算ETF一级市场净申购/赎回金额；正值流入，负值流出"],
    ["估算规模", "当日基金份额×最新单位净值÷100,000,000", "作为资金流强度的规模分母"],
    ["5/10/20/60日累计", "最近对应交易日的日度净流入/流出求和", "分别观察短期、中短期、月度和季度资金趋势"],
    ["资金流强度", "窗口累计净流入/流出÷窗口期初估算规模×100", "跨不同规模ETF或赛道比较流量强弱"],
    ["汇金ETF池", "固定采用用户提供的同花顺14只名单", "仅表述为汇金相关ETF资金变化，不能断言汇金本人买卖"],
    ["科技ETF池", "ETF简称命中下方关键词即纳入；同一ETF仅保留一个类别", "剔除联接基金后，按基金代码聚合到ETF和赛道两层"],
    ["互斥优先级", "机器人与自动化 → 半导体与电子 → AI算力、通信、软件 → 宽基科技", "名称同时命中多个关键词时，按此顺序确定唯一类别"],
    ["异常日期", "|日度流量|≥60日均值绝对值+2倍标准差；不足时展示绝对值最大的5日", "识别异常大额申赎日期"],
    ["集中度", "Top1/Top3正流入ETF金额÷该组所有正流入ETF金额", "判断流入是否集中于少数龙头，避免正负流量互相抵消"],
    ["行情关系", "资金流方向×代表ETF涨跌方向；详细条件见本页下方", "区分逆势承接、追涨流入、上涨赎回和下跌赎回"],
  ];
  methodology.getRange(tableRange(methodRows, 4)).values = methodRows;
  styleTable(methodology, methodRows, { startRow: 4, widths: { A: 20, B: 68, C: 52 }, wrapColumns: ["B", "C"] });
  methodology.getRange("4:14").format.rowHeight = 40;
  const classificationRows = [
    ["科技类别", "纳入关键词", "计算方法", "边界说明"],
    ["宽基科技", "科创50、科创100、科创200、科创创业、双创、科创综指、创业板ETF、创业板50、科技50、科技100", "组内所有命中ETF逐日净流量求和", "刻画覆盖多个科技行业的宽基或宽主题ETF"],
    ["半导体与电子", "半导体、芯片、集成电路、电子ETF、消费电子、半导体设备", "组内所有命中ETF逐日净流量求和", "优先于宽基分类"],
    ["AI算力、通信、软件", "人工智能、AI、算力、通信、软件、云计算、大数据、数据产业、信创", "组内所有命中ETF逐日净流量求和", "若同时命中机器人或半导体，按优先级归入前者"],
    ["机器人与自动化", "机器人、工业母机、智能制造、自动化", "组内所有命中ETF逐日净流量求和", "优先级最高"],
    ["开盘啦误差简核", "2026-08-12三只ETF合计测算值与开盘啦相对误差0.0236%", "588710、589020一致；588170差13.04万元", "误差很小，主要是APP按亿元两位小数展示造成的四舍五入"],
  ];
  methodology.getRange(tableRange(classificationRows, 16)).values = classificationRows;
  styleTable(methodology, classificationRows, { startRow: 16, widths: { A: 24, B: 76, C: 42, D: 52 }, wrapColumns: ["B", "C", "D"] });
  methodology.getRange("16:21").format.rowHeight = 46;
  methodology.getRange("A23:D23").merge();
  methodology.getRange("A23").values = [["资金流与行情关系设定"]];
  methodology.getRange("A23").format.fill = colors.blue;
  methodology.getRange("A23").format.font = { bold: true, color: colors.white };
  methodology.getRange("A23").format.horizontalAlignment = "left";
  const relationshipRows = [
    ["判断标签", "资金流条件", "代表ETF行情条件", "解释"],
    ["逆势承接", "净流入/流出金额 ≥ 0", "涨跌幅 < 0", "行情下跌但ETF份额增加，表示资金倾向于逢跌申购或承接"],
    ["追涨流入", "净流入/流出金额 ≥ 0", "涨跌幅 ≥ 0", "行情上涨同时ETF份额增加，表示资金顺势流入"],
    ["上涨赎回", "净流入/流出金额 < 0", "涨跌幅 ≥ 0", "行情上涨但ETF份额减少，可能反映止盈、兑现或调仓"],
    ["下跌赎回", "净流入/流出金额 < 0", "涨跌幅 < 0", "行情下跌同时ETF份额减少，可能反映资金撤离"],
    ["行情缺失", "任意", "代表ETF行情数据缺失", "无法判断资金流与行情的方向关系"],
    ["代表ETF与周期口径", "每组采用最新估算规模最大的ETF作为行情代表", "日度关系使用当日涨跌幅；60日关系使用区间首日至最新日涨跌幅", "汇金和科技资金流均为组内ETF合计，但行情表现由一只代表ETF近似"],
    ["判断限制", "只比较资金流正负方向，不设置金额显著性阈值", "只比较涨跌方向，不设置涨跌幅显著性阈值", "用于快速识别背离或同向变化，不代表资金流与行情之间存在因果关系"],
  ];
  methodology.getRange(tableRange(relationshipRows, 24)).values = relationshipRows;
  styleTable(methodology, relationshipRows, { startRow: 24, widths: { A: 24, B: 50, C: 54, D: 66 }, wrapColumns: ["B", "C", "D"] });
  methodology.getRange("24:31").format.rowHeight = 46;
  methodology.freezePanes.freezeRows(4);

  const pool = addDataSheet(workbook, "汇金ETF名单", data.pool, "冻结同花顺汇金ETF跟踪名单，作为汇金日度、窗口、贡献和热力图的唯一样本池。", { widths: { A: 18, B: 14, C: 30, D: 14 } });
  const hDaily = addDataSheet(workbook, "汇金日度复盘", data.huijinDaily, "按交易日汇总14只汇金相关ETF，回答每日合计流入/流出、累计变化及资金流与行情关系。", { widths: { A: 14, B: 24, C: 18, D: 22, E: 14, F: 14, G: 16, H: 24, I: 18 } });
  hDaily.getRange(`H5:H${data.huijinDaily.length + 3}`).formulas = data.huijinDaily.slice(1).map((_, index) => [`=SUM($B$5:B${index + 5})`]);
  hDaily.getRange(`I5:I${data.huijinDaily.length + 3}`).formulas = data.huijinDaily.slice(1).map((_, index) => {
    const row = index + 5;
    return [`=IF(F${row}="","行情缺失",IF(B${row}>=0,IF(F${row}<0,"逆势承接","追涨流入"),IF(F${row}>=0,"上涨赎回","下跌赎回")))`];
  });
  applyFlowFormatting(hDaily, data.huijinDaily);

  const hWindow = workbook.worksheets.add("汇金窗口与贡献");
  hWindow.showGridLines = false;
  addTitle(hWindow, "汇金窗口与贡献", "上表看5/10/20/60日累计及强度；下表拆分各ETF对60日总流量的贡献和相对自身规模的强度。", 11);
  hWindow.getRange(tableRange(data.huijinWindow, 4)).values = data.huijinWindow;
  styleTable(hWindow, data.huijinWindow, { startRow: 4, widths: { A: 24 } });
  hWindow.getRange("B5:I5").formulas = [[
    "=SUM('汇金日度复盘'!B60:B64)", "=B5/'汇金日度复盘'!C60*100",
    "=SUM('汇金日度复盘'!B55:B64)", "=D5/'汇金日度复盘'!C55*100",
    "=SUM('汇金日度复盘'!B45:B64)", "=F5/'汇金日度复盘'!C45*100",
    "=SUM('汇金日度复盘'!B5:B64)", "=H5/'汇金日度复盘'!C5*100",
  ]];
  applyFlowFormatting(hWindow, data.huijinWindow, 4);
  hWindow.getRange("A8:F8").merge();
  hWindow.getRange("A8").values = [["单只ETF 60日贡献明细"]];
  hWindow.getRange("A8").format.fill = colors.blue;
  hWindow.getRange("A8").format.font = { bold: true, color: colors.white };
  hWindow.getRange(tableRange(data.contribution, 9)).values = data.contribution;
  styleTable(hWindow, data.contribution, { startRow: 9, widths: { A: 14, B: 24, C: 20, D: 30, E: 24, F: 20 } });
  applyFlowFormatting(hWindow, data.contribution, 9);
  hWindow.freezePanes.freezeRows(4);

  const anomalySheet = workbook.worksheets.add("汇金连续与异常");
  anomalySheet.showGridLines = false;
  addTitle(anomalySheet, "汇金连续与异常", "顶部仅展示截至最新日的当前连续状态；下方单独列示历史异常大额日期，二者不是同一维度。", 8);
  const huijinDailyHeaders = data.huijinDaily[0];
  const huijinDailyRows = data.huijinDaily.slice(1);
  const flowIndex = huijinDailyHeaders.indexOf("日度净流入/流出(亿元)");
  let runLength = 0;
  let runSign = 0;
  for (let index = huijinDailyRows.length - 1; index >= 0; index -= 1) {
    const flow = Number(huijinDailyRows[index][flowIndex]);
    const sign = flow > 0 ? 1 : flow < 0 ? -1 : 0;
    if (runLength === 0) {
      if (sign === 0) break;
      runSign = sign;
    }
    if (sign !== runSign) break;
    runLength += 1;
  }
  const runRows = runLength > 0 ? huijinDailyRows.slice(-runLength) : [];
  const runStart = runRows.length ? dateText(value(runRows[0], huijinDailyHeaders, "日期")) : "无";
  const runEnd = runRows.length ? dateText(value(runRows.at(-1), huijinDailyHeaders, "日期")) : "无";
  const runTotal = runRows.reduce((sum, row) => sum + number(row, huijinDailyHeaders, "日度净流入/流出(亿元)"), 0);
  const runType = runSign > 0 ? "连续流入" : runSign < 0 ? "连续流出" : "持平";
  const statusRows = [
    ["截至日期", "当前连续状态", "连续交易日数", "连续区间", "区间累计净流入/流出(亿元)"],
    [metadata.report_date, runType, runLength, runLength ? `${runStart} 至 ${runEnd}` : "无", runTotal],
  ];
  anomalySheet.getRange(tableRange(statusRows, 4)).values = statusRows;
  styleTable(anomalySheet, statusRows, { startRow: 4, widths: { A: 16, B: 20, C: 18, D: 46, E: 30 } });
  anomalySheet.getRange("D5").format.wrapText = false;
  anomalySheet.getRange("E5").format.numberFormat = "0.00;[Red]-0.00;-";
  anomalySheet.getRange("A8:E8").merge();
  anomalySheet.getRange("A8").values = [["历史异常大额日期"]];
  anomalySheet.getRange("A8").format.fill = colors.blue;
  anomalySheet.getRange("A8").format.font = { bold: true, color: colors.white };
  const anomalyHeaders = data.anomalies[0];
  const statusColumn = anomalyHeaders.indexOf("截至最新日连续状态");
  const anomalyTable = statusColumn >= 0
    ? data.anomalies.map((row) => row.filter((_, index) => index !== statusColumn))
    : data.anomalies;
  anomalySheet.getRange(tableRange(anomalyTable, 9)).values = anomalyTable;
  styleTable(anomalySheet, anomalyTable, { startRow: 9, widths: { A: 16, B: 26, C: 16, D: 20, E: 24 } });
  anomalySheet.getRange("D:D").format.columnWidth = 46;
  applyFlowFormatting(anomalySheet, anomalyTable, 9);
  anomalySheet.freezePanes.freezeRows(4);
  const heat = addDataSheet(workbook, "汇金资金流热力图", data.heatmap, "逐只展示最近20个交易日净流量，快速定位某日流入/流出的主要贡献ETF。", { widths: { A: 14, B: 30 } });
  heat.getRange(`C5:${colName(data.heatmap[0].length - 1)}${data.heatmap.length + 3}`).format.numberFormat = "0.00;[Red]-0.00;-";
  heat.getRange(`C5:${colName(data.heatmap[0].length - 1)}${data.heatmap.length + 3}`).conditionalFormats.addColorScale({ minColor: "#63BE7B", midColor: "#FFEB84", maxColor: "#F8696B" });
  heat.freezePanes.freezeColumns(2);

  const techList = addDataSheet(workbook, "科技ETF名单", data.techList, "科技ETF完整分类清单。基金名称以东方财富ETF实时行情展示名称为主，缺失时回退至净值名称和交易所简称；‘命中关键词’用于回查归类依据。", { widths: { A: 24, B: 16, C: 14, D: 36, E: 12, F: 16, G: 20, H: 26, I: 22 } });
  applyFlowFormatting(techList, data.techList);
  const tDaily = addDataSheet(workbook, "科技日度复盘", data.techDaily, "四个科技大类逐日汇总，展示日度与累计资金流，并用各组最大规模ETF作为行情代表。", { widths: { A: 14, B: 24, C: 18, D: 26, E: 14, F: 14, G: 16, H: 24, I: 18 } });
  tDaily.getRange(`H5:H${data.techDaily.length + 3}`).formulas = data.techDaily.slice(1).map((_, index) => {
    const row = index + 5;
    return [`=IF(D${row}=D${row - 1},H${row - 1}+B${row},B${row})`];
  });
  tDaily.getRange(`I5:I${data.techDaily.length + 3}`).formulas = data.techDaily.slice(1).map((_, index) => {
    const row = index + 5;
    return [`=IF(F${row}="","行情缺失",IF(B${row}>=0,IF(F${row}<0,"逆势承接","追涨流入"),IF(F${row}>=0,"上涨赎回","下跌赎回")))`];
  });
  applyFlowFormatting(tDaily, data.techDaily);
  const tSummary = addDataSheet(workbook, "科技横向比较", data.techSummary, "比较四组5/10/20/60日流量、资金流强度、Top1/Top3集中度、代表ETF表现及60日背离关系。", { widths: { A: 26, L: 22, M: 22, N: 18, O: 22, P: 18, Q: 22 } });
  applyFlowFormatting(tSummary, data.techSummary);

  const charts = workbook.worksheets.add("复盘图表");
  charts.showGridLines = false;
  addTitle(charts, "复盘图表", "日度图观察单日流量冲击，60日累计曲线观察资金形成路径，5/10/20/60日窗口图比较短中长期的期末累计结果。", 18);
  const huijinChartRows = data.huijinDaily.slice(1);
  const huijinCategories = huijinChartRows.map((row) => dateText(row[0]));
  const techHeaders = data.techDaily[0];
  const techRows = data.techDaily.slice(1);
  const dates = [...new Map(techRows.map((row) => [value(row, techHeaders, "日期").getTime(), value(row, techHeaders, "日期")])).values()].sort((a, b) => a - b);
  const cumulative = new Map(techRows.map((row) => [`${value(row, techHeaders, "资金流分组")}|${value(row, techHeaders, "日期").getTime()}`, number(row, techHeaders, "累计净流入/流出(亿元)")]));
  const dailyFlow = new Map(techRows.map((row) => [`${value(row, techHeaders, "资金流分组")}|${value(row, techHeaders, "日期").getTime()}`, number(row, techHeaders, "日度净流入/流出(亿元)")]));
  const tHeaders = data.techSummary[0];
  const tRows = data.techSummary.slice(1);
  charts.charts.add("bar", {
    title: "汇金ETF日度净流入/流出",
    categories: huijinCategories,
    series: [{ name: "日度净流入/流出(亿元)", values: huijinChartRows.map((row) => Number(row[1])) }],
    hasLegend: true,
    legend: { position: "bottom" },
    barOptions: { direction: "column", grouping: "clustered", gapWidth: 70 },
    from: { row: 3, col: 0 },
    extent: { widthPx: 720, heightPx: 330 },
  });
  charts.charts.add("line", {
    title: "汇金ETF60日累计资金流路径",
    categories: huijinCategories,
    series: [{ name: "累计净流入/流出(亿元)", values: huijinChartRows.map((row) => Number(row[7])) }],
    hasLegend: true,
    legend: { position: "bottom" },
    from: { row: 3, col: 9 },
    extent: { widthPx: 720, heightPx: 330 },
  });
  charts.charts.add("line", {
    title: "科技四大类日度净流入/流出（亿元）",
    categories: dates.map(dateText),
    series: groupOrder.map((group) => ({
      name: group,
      values: dates.map((date) => dailyFlow.get(`${group}|${date.getTime()}`) ?? null),
    })),
    hasLegend: true,
    legend: { position: "bottom" },
    from: { row: 21, col: 0 },
    extent: { widthPx: 720, heightPx: 330 },
  });
  charts.charts.add("line", {
    title: "科技四大类60日累计资金流路径",
    categories: dates.map(dateText),
    series: groupOrder.map((group) => ({
      name: group,
      values: dates.map((date) => cumulative.get(`${group}|${date.getTime()}`) ?? null),
    })),
    hasLegend: true,
    legend: { position: "bottom" },
    from: { row: 21, col: 9 },
    extent: { widthPx: 720, heightPx: 330 },
  });
  charts.charts.add("bar", {
    title: "科技四大类近5/10/20/60日累计资金流",
    categories: tRows.map((row) => chartGroupLabels.get(value(row, tHeaders, "资金流分组")) ?? value(row, tHeaders, "资金流分组")),
    series: [5, 10, 20, 60].map((window) => ({
      name: `${window}日累计净流入/流出`,
      values: tRows.map((row) => number(row, tHeaders, `${window}日累计净流入/流出(亿元)`)),
    })),
    hasLegend: true,
    legend: { position: "bottom" },
    barOptions: { direction: "column", grouping: "clustered", gapWidth: 70 },
    from: { row: 39, col: 0 },
    extent: { widthPx: 720, heightPx: 330 },
  });
  charts.charts.add("bar", {
    title: "科技资金流强度与代表ETF表现（%）",
    categories: tRows.map((row) => chartGroupLabels.get(value(row, tHeaders, "资金流分组")) ?? value(row, tHeaders, "资金流分组")),
    series: [
      { name: "60日资金流强度(%)", values: tRows.map((row) => number(row, tHeaders, "60日资金流强度(%)")) },
      { name: "代表ETF60日涨跌幅(%)", values: tRows.map((row) => number(row, tHeaders, "代表ETF60日涨跌幅(%)")) },
    ],
    hasLegend: true,
    legend: { position: "bottom" },
    barOptions: { direction: "column", grouping: "clustered", gapWidth: 90 },
    from: { row: 39, col: 9 },
    extent: { widthPx: 720, heightPx: 330 },
  });

  const sources = workbook.worksheets.add("来源与检查");
  sources.showGridLines = false;
  addTitle(sources, "来源与检查", `数据截至 ${metadata.report_date}；仅保留更新审计和数据缺口判断所需信息。`, 8);
  const sourceRows = [
    ["检查项", "结果", "说明/来源"],
    ["沪深共同最新ETF份额日", metadata.report_date, "两个交易所均有份额数据才作为报告日"],
    ["本地份额历史", `${metadata.share_history_start} 至 ${metadata.share_history_end}`, "用于滚动计算最近5/10/20/60个交易日"],
    ["汇金ETF覆盖", `${metadata.huijin_count}/14`, "用户提供并冻结的同花顺汇金ETF名单"],
    ["科技ETF识别数量", metadata.tech_count, "按ETF名称关键词互斥分类；逐只东财展示名称及依据见‘科技ETF名单’"],
    ["上交所ETF份额", "已启用", "上交所ETF基金份额公开数据"],
    ["深交所ETF份额", "已启用", "深交所基金规模日频公开数据"],
    ["单位净值", metadata.nav_latest_date ?? "缺失", "ETF最新单位净值快照；用于把份额变动折算为金额"],
    ["行情", "已启用", "代表ETF前复权日线，主源腾讯，备用新浪；避免份额折算扭曲涨跌幅"],
    ["注意事项", "估算口径", "全历史份额变动使用当前最新单位净值折算，适合资金方向与相对比较，不替代基金公司精确申赎金额"],
  ];
  sources.getRange(tableRange(sourceRows, 4)).values = sourceRows;
  styleTable(sources, sourceRows, { startRow: 4, widths: { A: 24, B: 34, C: 72 }, wrapColumns: ["B", "C"] });
  sources.freezePanes.freezeRows(4);

  for (const name of orderedSheets) {
    const sheet = workbook.worksheets.getItem(name);
    const usedRange = sheet.getUsedRange();
    if (usedRange) usedRange.format.verticalAlignment = "center";
  }

  await fs.mkdir(outputDir, { recursive: true });
  await fs.rm(previewDir, { recursive: true, force: true });
  await fs.mkdir(previewDir, { recursive: true });
  const sheetAudit = await workbook.inspect({ kind: "sheet", include: "id,name", maxChars: 8000 });
  await fs.writeFile(path.join(here, "workbook_sheet_check.ndjson"), sheetAudit.ndjson, "utf8");
  const techAudit = await workbook.inspect({ kind: "table", range: "科技横向比较!A4:Q8", include: "values,formulas", tableMaxRows: 8, tableMaxCols: 17, maxChars: 16000 });
  await fs.writeFile(path.join(here, "tech_summary_audit.ndjson"), techAudit.ndjson, "utf8");
  const errors = await workbook.inspect({
    kind: "match",
    searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
    options: { useRegex: true, maxResults: 300 },
    summary: "final formula error scan",
  });
  await fs.writeFile(path.join(here, "workbook_formula_check.ndjson"), errors.ndjson, "utf8");
  for (const sheetName of orderedSheets) {
    const preview = await workbook.render({ sheetName, autoCrop: "all", scale: 0.8, format: "png" });
    await fs.writeFile(path.join(previewDir, `${sheetName}.png`), new Uint8Array(await preview.arrayBuffer()));
  }
  const output = await SpreadsheetFile.exportXlsx(workbook);
  await output.save(outputPath);
  console.log(JSON.stringify({ outputPath, reportDate: metadata.report_date, sheets: orderedSheets.length }));
}

await main();
