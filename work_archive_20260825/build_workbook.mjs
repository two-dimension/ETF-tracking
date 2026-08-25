import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const root = path.resolve("..");
const workDir = path.join(root, "work");
const outDir = path.join(root, "outputs");
const workbookPath = path.join(outDir, "ETF资金流复盘_数据表_调整版.xlsx");

function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = "";
  let inQuotes = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    const next = text[i + 1];
    if (inQuotes) {
      if (ch === '"' && next === '"') {
        field += '"';
        i += 1;
      } else if (ch === '"') {
        inQuotes = false;
      } else {
        field += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ",") {
      row.push(field);
      field = "";
    } else if (ch === "\n") {
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else if (ch !== "\r") {
      field += ch;
    }
  }
  if (field.length || row.length) {
    row.push(field);
    rows.push(row);
  }
  return rows.filter((r) => r.some((v) => v !== ""));
}

async function loadCsv(fileName) {
  const text = await fs.readFile(path.join(workDir, fileName), "utf8");
  return parseCsv(text);
}

function normalizeCell(value, header) {
  if (value === "") return null;
  if (/date$/i.test(header) || header === "date" || header.includes("日期")) {
    const parsed = new Date(value);
    if (!Number.isNaN(parsed.getTime())) return parsed;
    return value;
  }
  if (value === "True") return true;
  if (value === "False") return false;
  const num = Number(value);
  if (!Number.isNaN(num) && value.trim() !== "") return num;
  return value;
}

function colLetter(n) {
  let s = "";
  let x = n;
  while (x > 0) {
    const m = (x - 1) % 26;
    s = String.fromCharCode(65 + m) + s;
    x = Math.floor((x - 1) / 26);
  }
  return s;
}

function styleSheet(sheet, headers, rowCount) {
  sheet.showGridLines = false;
  if (rowCount <= 0 || headers.length === 0) return;
  const lastCol = colLetter(headers.length);
  const header = sheet.getRange(`A1:${lastCol}1`);
  header.format = {
    fill: "#16324F",
    font: { bold: true, color: "#FFFFFF" },
    horizontalAlignment: "center",
    verticalAlignment: "center",
    wrapText: true,
  };
  header.format.rowHeightPx = 32;
  sheet.freezePanes.freezeRows(1);
  if (rowCount > 20000) {
    for (let c = 0; c < headers.length; c += 1) {
      const name = headers[c];
      const range = sheet.getRange(`${colLetter(c + 1)}2:${colLetter(c + 1)}${rowCount}`);
      if (name === "date" || /date$/i.test(name) || name.includes("日期")) {
        range.setNumberFormat("yyyy-mm-dd");
      }
    }
    sheet.getRange(`A1:${lastCol}${Math.min(rowCount, 200)}`).format.borders = {
      insideHorizontal: { style: "thin", color: "#D9E2EC" },
      insideVertical: { style: "thin", color: "#E9EEF3" },
      bottom: { style: "thin", color: "#9FB3C8" },
    };
    sheet.getRange(`A1:${lastCol}${Math.min(rowCount, 200)}`).format.autofitColumns();
    return;
  }
  const used = sheet.getRange(`A1:${lastCol}${rowCount}`);
  used.format.borders = {
    insideHorizontal: { style: "thin", color: "#D9E2EC" },
    insideVertical: { style: "thin", color: "#E9EEF3" },
    bottom: { style: "thin", color: "#9FB3C8" },
  };
  used.format.autofitColumns();
  used.format.autofitRows();
  for (let c = 0; c < headers.length; c += 1) {
    const name = headers[c];
    const range = sheet.getRange(`${colLetter(c + 1)}2:${colLetter(c + 1)}${rowCount}`);
    if (name === "date" || /date$/i.test(name) || name.includes("日期")) {
      range.setNumberFormat("yyyy-mm-dd");
    } else if (
      name.includes("pct") ||
      name.includes("return") ||
      name.includes("strength") ||
      name.includes("增长率") ||
      name.includes("涨跌幅") ||
      name.includes("强度") ||
      name.includes("占比")
    ) {
      range.setNumberFormat("0.00");
    } else if (
      name.includes("flow") ||
      name.includes("mktcap") ||
      name.includes("close") ||
      name.includes("open") ||
      name.includes("high") ||
      name.includes("low") ||
      name.includes("净值") ||
      name.includes("金额") ||
      name.includes("亿元") ||
      name.includes("市值") ||
      name.includes("开盘价") ||
      name.includes("收盘价") ||
      name.includes("最高价") ||
      name.includes("最低价")
    ) {
      range.setNumberFormat("#,##0.00");
    } else if (
      name.includes("count") ||
      name.includes("days") ||
      name.includes("volume") ||
      name.includes("份额") ||
      name.includes("数量") ||
      name.includes("次数") ||
      name.includes("天数") ||
      name.includes("交易日数") ||
      name.includes("成交量") ||
      name === "序号"
    ) {
      range.setNumberFormat("#,##0");
    }
  }
  if (rowCount > 1) {
    try {
      sheet.tables.add(`A1:${lastCol}${rowCount}`, true, `${sheet.name.replace(/[^A-Za-z0-9]/g, "")}Table`);
    } catch {
      // Tables are useful but not required for export.
    }
  }
}

async function addDataSheet(workbook, sheetName, fileName) {
  const rows = await loadCsv(fileName);
  const sheet = workbook.worksheets.add(sheetName);
  const headers = rows[0] || [];
  if (headers.length === 0) {
    sheet.getRange("A1").values = [["无数据"]];
    styleSheet(sheet, ["无数据"], 1);
    return sheet;
  }
  const body = rows.slice(1).map((r) => headers.map((h, idx) => normalizeCell(r[idx] ?? "", h)));
  sheet.getRangeByIndexes(0, 0, rows.length, headers.length).values = [headers, ...body];
  styleSheet(sheet, headers, rows.length);
  return sheet;
}

function addCover(workbook) {
  const sheet = workbook.worksheets.add("封面摘要");
  sheet.showGridLines = false;
  const rows = [
    ["ETF资金流复盘", "", "", ""],
    ["生成日期", new Date(), "数据截止", "2026-08-11"],
    ["资金流口径", "AkShare交易所ETF份额变化×同花顺最新单位净值估算", "行情口径", "腾讯 fqkline 近60交易日"],
    ["汇金池口径", "按用户提供的同花顺汇金 ETF 跟踪名单固定为14只：沪深300、上证50、中证500、中证1000、创业板系列；不再使用关键词扩展池。", "", ""],
    ["重要提示", "汇金 ETF 跟踪池资金流不等于汇金本人买入或卖出；除非有持有人披露，只能表述为相关 ETF 获得流入/流出。", "", ""],
    ["交付内容", "封面、资金流口径、汇金ETF名单、汇金框架复盘、科技框架比较、5-10-20-60资金流、图表、来源与检查；过程底稿另存CSV。", "", ""],
    ["主要发现1", "已用交易所ETF份额变化口径替代 ETF模板.pdf 截图资金流数据。", "", ""],
    ["主要发现2", "资金流为估算口径：当日基金份额-上一交易日基金份额，再乘最新单位净值；不是同花顺资金模块原始增减金额。", "", ""],
  ];
  sheet.getRange(`A1:D${rows.length}`).values = rows;
  sheet.getRange("A1:D1").merge();
  sheet.getRange("A1:D1").format = { fill: "#16324F", font: { bold: true, color: "#FFFFFF", size: 16 } };
  sheet.getRange(`A2:D${rows.length}`).format.borders = { preset: "all", style: "thin", color: "#D9E2EC" };
  sheet.getRange(`A2:A${rows.length}`).format = { fill: "#EAF2F8", font: { bold: true } };
  sheet.getRange(`A1:D${rows.length}`).format.wrapText = true;
  sheet.getRange(`A1:D${rows.length}`).format.autofitColumns();
  sheet.getRange(`A1:D${rows.length}`).format.autofitRows();
  sheet.getRange("B2").setNumberFormat("yyyy-mm-dd hh:mm");
}

function addFlowMethodology(workbook) {
  const sheet = workbook.worksheets.add("资金流口径");
  sheet.showGridLines = false;
  const rows = [
    ["资金流入/流出计算口径", "", "", ""],
    ["指标", "计算方式", "单位", "说明"],
    ["日度净流入/流出", "(当日基金份额 - 上一交易日基金份额) × 最新单位净值 ÷ 100,000,000", "亿元", "大于0表示份额净增加，记为净流入；小于0表示份额净减少，记为净流出。"],
    ["估算规模", "当日基金份额 × 最新单位净值 ÷ 100,000,000", "亿元", "用于衡量资金流相对规模，不等同于交易所披露的实时资产净值。"],
    ["资金流强度", "窗口累计净流入/流出 ÷ 窗口期初估算规模 × 100", "%", "用于比较不同ETF或赛道之间资金流的相对强弱。"],
    ["5/10/20/60日累计", "对应窗口内日度净流入/流出求和", "亿元", "交易日窗口，非自然日窗口。"],
    ["汇金ETF池", "按用户提供的同花顺汇金ETF跟踪名单固定14只", "只", "不使用关键词扩展，不包含名单外同指数或相近名称ETF。"],
    ["数据来源", "上交所/深交所ETF份额日频数据 + 同花顺ETF最新单位净值快照", "", "通过AkShare及等价交易所接口整理。"],
    ["重要限制", "该口径是一级市场份额变化估算资金流，不是同花顺资金模块原始增减金额，也不等于汇金本人买入或卖出。", "", "除非有公告或持有人披露，只能表述为相关ETF获得资金流入/流出。"],
  ];
  sheet.getRange(`A1:D${rows.length}`).values = rows;
  sheet.getRange("A1:D1").merge();
  sheet.getRange("A1:D1").format = { fill: "#16324F", font: { bold: true, color: "#FFFFFF", size: 15 } };
  sheet.getRange("A2:D2").format = { fill: "#EAF2F8", font: { bold: true } };
  sheet.getRange(`A1:D${rows.length}`).format.borders = { preset: "all", style: "thin", color: "#D9E2EC" };
  sheet.getRange(`A1:D${rows.length}`).format.wrapText = true;
  sheet.getRange("A:A").format.columnWidthPx = 150;
  sheet.getRange("B:B").format.columnWidthPx = 390;
  sheet.getRange("C:C").format.columnWidthPx = 80;
  sheet.getRange("D:D").format.columnWidthPx = 430;
  sheet.getRange(`A1:D${rows.length}`).format.autofitRows();
}

async function addNotes(workbook) {
  const sheet = workbook.worksheets.add("来源与检查");
  sheet.showGridLines = false;
  const rows = [
    ["项目", "说明"],
    ["AkShare", "本地包版本 1.18.49；使用 fund_etf_spot_ths 获取同花顺 ETF 净值快照。"],
    ["腾讯行情", "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"],
    ["AkShare资金流", "上交所：fund_etf_scale_sse；深交所：fund_scale_daily_szse/同等深交所接口；单位净值：fund_etf_spot_ths。"],
    ["资金流限制", "资金流为份额变化估算：净流入/流出=(当日基金份额-上一交易日基金份额)×最新单位净值；不是同花顺资金模块原始增减金额。全市场60日明细已另存 outputs/akshare_60d_all_etf_daily_flow.csv。"],
    ["检查", "已生成交付版Excel；剔除原始行情、净值快照、分类底表等过程工作表；导出前进行公式错误扫描和核心页渲染预览。"],
  ];
  sheet.getRange(`A1:B${rows.length}`).values = rows;
  sheet.getRange("A1:B1").format = { fill: "#16324F", font: { bold: true, color: "#FFFFFF" } };
  sheet.getRange(`A1:B${rows.length}`).format.borders = { preset: "all", style: "thin", color: "#D9E2EC" };
  sheet.getRange("A:B").format.wrapText = true;
  sheet.getRange("A:B").format.autofitColumns();
  sheet.getRange("A:B").format.autofitRows();
}

async function addChartsSheet(workbook) {
  const sheet = workbook.worksheets.add("图表");
  sheet.showGridLines = false;
  sheet.getRange("A1:H1").merge();
  sheet.getRange("A1").values = [["关键图表"]];
  sheet.getRange("A1:H1").format = { fill: "#16324F", font: { bold: true, color: "#FFFFFF", size: 14 } };
  const indexRows = [
    ["图表", "文件", "用途"],
    ["汇金日度资金流与累计", "huijin_daily_cum.png", "观察同花顺汇金ETF固定名单每日净流入/流出及累计变化"],
    ["汇金ETF资金流热力图", "flow_heatmap.png", "定位同花顺汇金ETF固定名单内近20日集中流入/流出"],
    ["科技四大类累计资金流", "tech_group_cum.png", "比较宽基科技、半导体、通信软件、机器人自动化"],
    ["资金流与行情背离", "flow_return_divergence.png", "核验上涨但赎回的文章观点"],
    ["四只重点ETF 60日表现", "target_etf_60d_return.png", "比较用户指定四只 ETF 的价格走势"],
  ];
  sheet.getRange("A2:C7").values = indexRows;
  sheet.getRange("A2:C2").format = { fill: "#EAF2F8", font: { bold: true } };
  sheet.getRange("A2:C7").format.borders = { preset: "all", style: "thin", color: "#D9E2EC" };
  sheet.getRange("A2:C7").format.wrapText = true;
  sheet.getRange("A:C").format.autofitColumns();
  sheet.getRange("A:C").format.autofitRows();
  const charts = [
    ["huijin_daily_cum.png", 9, 0, 560, 280],
    ["flow_heatmap.png", 9, 8, 560, 360],
    ["tech_group_cum.png", 27, 0, 560, 280],
    ["flow_return_divergence.png", 27, 8, 560, 300],
    ["target_etf_60d_return.png", 45, 0, 560, 280],
  ];
  for (const [file, row, col, widthPx, heightPx] of charts) {
    const bytes = await fs.readFile(path.join(outDir, file));
    const dataUrl = `data:image/png;base64,${bytes.toString("base64")}`;
    sheet.images.add({ dataUrl, anchor: { from: { row, col }, extent: { widthPx, heightPx } } });
  }
}

async function main() {
  await fs.mkdir(outDir, { recursive: true });
  const workbook = Workbook.create();
  addCover(workbook);
  addFlowMethodology(workbook);
  await addDataSheet(workbook, "汇金ETF名单", "huijin_fixed_pool.csv");
  await addDataSheet(workbook, "汇金框架-日度", "huijin_framework_daily.csv");
  await addDataSheet(workbook, "汇金框架-窗口", "huijin_framework_window.csv");
  await addDataSheet(workbook, "汇金框架-贡献", "huijin_framework_contribution.csv");
  await addDataSheet(workbook, "汇金框架-连续异常", "huijin_framework_streak_anomaly.csv");
  await addDataSheet(workbook, "科技框架-日度累计", "tech_framework_daily.csv");
  await addDataSheet(workbook, "科技框架-汇总", "tech_framework_summary.csv");
  await addDataSheet(workbook, "5-10-20-60资金流", "estimated_flow_window.csv");
  await addChartsSheet(workbook);
  await addNotes(workbook);

  const errors = await workbook.inspect({
    kind: "match",
    searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
    options: { useRegex: true, maxResults: 100 },
    summary: "final formula error scan",
  });
  console.log(errors.ndjson);

  const previewDir = path.join(workDir, "workbook_previews");
  await fs.mkdir(previewDir, { recursive: true });
  for (const sheetName of [
    "封面摘要",
    "资金流口径",
    "汇金ETF名单",
    "汇金框架-日度",
    "汇金框架-窗口",
    "汇金框架-贡献",
    "汇金框架-连续异常",
    "科技框架-日度累计",
    "科技框架-汇总",
    "5-10-20-60资金流",
    "图表",
    "来源与检查",
  ]) {
    let preview;
    try {
      preview = await workbook.render({ sheetName, range: "A1:K40", scale: 1, format: "png" });
    } catch {
      preview = await workbook.render({ sheetName, range: "A1:H25", scale: 1, format: "png" });
    }
    await fs.writeFile(path.join(previewDir, `${sheetName}.png`), new Uint8Array(await preview.arrayBuffer()));
  }

  const output = await SpreadsheetFile.exportXlsx(workbook);
  await output.save(workbookPath);
  console.log(workbookPath);
}

await main();
