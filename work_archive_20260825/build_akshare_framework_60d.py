# -*- coding: utf-8 -*-
import io
import random
import time
import warnings
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

try:
    import akshare as ak
except Exception as exc:
    raise SystemExit(f"AkShare import failed: {exc}")


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
OUT = ROOT / "outputs"
WORK.mkdir(exist_ok=True)
OUT.mkdir(exist_ok=True)

TECH_GROUPS = ["宽基科技", "半导体与电子", "AI算力通信软件", "机器人与自动化"]
HUJIN_KEYWORDS = ["沪深300", "300ETF", "HS300", "中证500", "500ETF", "中证1000", "1000ETF", "上证50", "50ETF", "科创50", "创业板", "A500", "A50"]
TECH_KEYWORDS = {
    "宽基科技": ["科创50", "科创100", "科创创业", "创业板", "双创", "科创板"],
    "半导体与电子": ["半导体", "芯片", "电子", "集成电路", "半导体设备"],
    "AI算力通信软件": ["人工智能", "AI", "算力", "云计算", "通信", "软件", "计算机", "数据"],
    "机器人与自动化": ["机器人", "自动化", "智能制造", "工业母机"],
}
REPRESENTATIVE_CODES = {
    "汇金/宽基": "510300",
    "宽基科技": "588000",
    "半导体与电子": "513310",
    "AI算力通信软件": "515880",
    "机器人与自动化": "562500",
}
TARGET_CODES = {"159915", "510300", "513310", "588000"}

COLUMN_LABELS = {
    "date": "日期",
    "code": "基金代码",
    "symbol": "证券代码",
    "name": "ETF名称",
    "full_name": "ETF全称",
    "category": "ETF分类",
    "tech_group": "科技大类",
    "huijin_visible_pool": "是否纳入汇金跟踪池替代口径",
    "shares": "当日基金份额",
    "previous_shares": "上一交易日基金份额",
    "share_change": "份额变化",
    "latest_nav": "最新单位净值",
    "latest_return_pct": "最新涨跌幅(%)",
    "total_mktcap_100m": "估算规模(亿元)",
    "net_flow_100m": "净流入/流出(亿元)",
    "flow_strength_pct": "资金流强度(%)",
    "source": "数据来源",
    "etf_count": "ETF数量",
    "cum_net_flow_100m": "累计净流入/流出(亿元)",
    "avg_return_pct": "代表ETF涨跌幅(%)",
    "market_flow_relation": "资金流与行情关系",
    "window_days": "窗口天数",
    "available_visible_days": "可用交易日数",
    "cumulative_net_flow_100m": "累计净流入/流出(亿元)",
    "start_estimated_mktcap_100m": "期初估算规模(亿元)",
    "note": "说明",
    "observations": "观察次数",
    "avg_flow_strength_pct": "平均资金流强度(%)",
    "total_contribution_pct": "总流量贡献占比(%)",
    "metric": "指标",
    "value": "数值",
    "detail": "明细",
    "flow_direction": "资金流方向",
    "top_category": "最大贡献ETF/类别",
    "top_category_share_pct": "最大贡献占比(%)",
    "divergence_count": "上涨赎回背离次数",
    "latest_outflow_streak_days": "最新连续失血天数",
    "estimated_group": "估算分组",
    "framework": "分析框架",
    "requirement": "分析要求",
    "status": "完成状态",
    "location_or_note": "位置/说明",
}


def configure_font():
    for font in ["Microsoft YaHei", "SimHei", "Arial Unicode MS"]:
        try:
            path = font_manager.findfont(font, fallback_to_default=False)
            if path:
                plt.rcParams["font.sans-serif"] = [font]
                break
        except Exception:
            continue
    plt.rcParams["axes.unicode_minus"] = False


def norm_code(series):
    return series.astype(str).str.extract(r"(\d{6})", expand=False).str.zfill(6)


def market_symbol(code):
    return f"{code}.SH" if str(code).startswith("5") else f"{code}.SZ"


def sina_symbol(code):
    return f"sh{code}" if str(code).startswith("5") else f"sz{code}"


def classify_tech(name):
    text = str(name).upper()
    for group, keywords in TECH_KEYWORDS.items():
        if any(keyword.upper() in text for keyword in keywords):
            return group
    return "其他"


def is_huijin_related(name):
    text = str(name).upper()
    return any(keyword.upper() in text for keyword in HUJIN_KEYWORDS)


def flow_relation(ret, flow):
    if pd.isna(ret) or pd.isna(flow):
        return "缺涨跌幅"
    if ret > 0 and flow > 0:
        return "上涨申购/追涨"
    if ret > 0 and flow < 0:
        return "上涨赎回/止盈"
    if ret < 0 and flow > 0:
        return "下跌申购/逆势承接"
    if ret < 0 and flow < 0:
        return "下跌赎回/风险收缩"
    return "震荡/持平"


def latest_trade_dates(limit=61):
    df = ak.fund_etf_hist_sina("sh510300")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    dates = df["date"].dropna().sort_values().drop_duplicates().tail(limit).tolist()
    if len(dates) < limit:
        raise RuntimeError(f"可用交易日不足 {limit} 天")
    return [pd.Timestamp(x) for x in dates]


def fetch_sse_scale(date):
    date_str = pd.Timestamp(date).strftime("%Y-%m-%d")
    session = requests.Session()
    session.trust_env = False
    url = "https://query.sse.com.cn/commonQuery.do"
    params = {
        "isPagination": "true",
        "pageHelp.pageSize": "10000",
        "pageHelp.pageNo": "1",
        "pageHelp.beginPage": "1",
        "pageHelp.cacheSize": "1",
        "pageHelp.endPage": "1",
        "sqlId": "COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L",
        "STAT_DATE": date_str,
    }
    headers = {"Referer": "https://www.sse.com.cn/", "User-Agent": "Mozilla/5.0"}
    resp = session.get(url, params=params, headers=headers, timeout=15)
    resp.raise_for_status()
    result = resp.json().get("result", [])
    if not result:
        return pd.DataFrame(columns=["date", "code", "name", "shares", "exchange_type"])
    df = pd.DataFrame(result)
    out = pd.DataFrame(
        {
            "date": pd.to_datetime(df["STAT_DATE"], errors="coerce"),
            "code": df["SEC_CODE"].astype(str).str.zfill(6),
            "name": df["SEC_NAME"].astype(str),
            "shares": pd.to_numeric(df["TOT_VOL"], errors="coerce") * 10000,
            "exchange_type": df.get("ETF_TYPE", "上交所ETF"),
        }
    )
    return out.dropna(subset=["date", "code", "shares"])


def fetch_szse_scale(start_date, end_date):
    if hasattr(ak, "fund_scale_daily_szse"):
        df = ak.fund_scale_daily_szse(start_date=start_date, end_date=end_date, symbol="ETF")
    else:
        df = fetch_szse_scale_fallback(start_date, end_date)
    if df is None or df.empty:
        return pd.DataFrame(columns=["date", "code", "name", "shares", "exchange_type"])
    df = df.copy()
    df = df.rename(columns={"日期": "date", "基金代码": "code", "基金简称": "name", "基金规模(份)": "shares", "基金份额": "shares"})
    out = pd.DataFrame(
        {
            "date": pd.to_datetime(df["date"], errors="coerce"),
            "code": norm_code(df["code"]),
            "name": df["name"].astype(str),
            "shares": pd.to_numeric(df["shares"].astype(str).str.replace(",", "", regex=False), errors="coerce"),
            "exchange_type": "深交所ETF",
        }
    )
    return out.dropna(subset=["date", "code", "shares"])


def fetch_szse_scale_fallback(start_date, end_date):
    start = datetime.strptime(start_date, "%Y%m%d")
    end = datetime.strptime(end_date, "%Y%m%d")
    url = "https://www.szse.cn/api/report/ShowReport"
    headers = {
        "Host": "www.szse.cn",
        "Referer": "https://www.szse.cn/market/fund/volume/etf/index.html",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36",
    }
    params = {
        "SHOWTYPE": "xlsx",
        "CATALOGID": "scsj_fund_jjgm",
        "TABKEY": "tab1",
        "txtStart": start.strftime("%Y-%m-%d"),
        "txtEnd": end.strftime("%Y-%m-%d"),
        "jjlb": "ETF",
        "random": str(random.random()),
    }
    resp = requests.get(url, params=params, headers=headers, timeout=30)
    resp.raise_for_status()
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        return pd.read_excel(io.BytesIO(resp.content), engine="openpyxl")


def ths_nav_snapshot():
    df = ak.fund_etf_spot_ths().copy()
    df["code"] = norm_code(df["基金代码"])
    df["latest_nav"] = pd.to_numeric(df["最新-单位净值"], errors="coerce")
    df["latest_return_pct"] = pd.to_numeric(df["增长率"], errors="coerce")
    return df[["code", "基金名称", "latest_nav", "latest_return_pct", "最新-交易日", "申购状态", "赎回状态"]].rename(columns={"基金名称": "full_name"})


def representative_returns(dates):
    parts = []
    start = min(dates)
    end = max(dates)
    for group, code in REPRESENTATIVE_CODES.items():
        try:
            hist = ak.fund_etf_hist_sina(sina_symbol(code))
        except Exception:
            continue
        if hist is None or hist.empty:
            continue
        hist["date"] = pd.to_datetime(hist["date"], errors="coerce")
        hist = hist[(hist["date"] >= start) & (hist["date"] <= end)].copy()
        hist["close"] = pd.to_numeric(hist["close"], errors="coerce")
        hist["representative_return_pct"] = hist["close"].pct_change() * 100
        hist["return_group"] = group
        parts.append(hist[["date", "return_group", "representative_return_pct"]])
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["date", "return_group", "representative_return_pct"])


def build_flow_history():
    dates = latest_trade_dates(61)
    start = min(dates).strftime("%Y%m%d")
    end = max(dates).strftime("%Y%m%d")
    sse_parts = []
    for dt in dates:
        for attempt in range(3):
            try:
                sse_parts.append(fetch_sse_scale(dt))
                break
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(0.8 + attempt)
        time.sleep(0.03)
    sse = pd.concat(sse_parts, ignore_index=True)
    szse = fetch_szse_scale(start, end)
    scales = pd.concat([sse, szse], ignore_index=True)
    scales = scales[scales["date"].isin(dates)].copy()
    nav = ths_nav_snapshot()
    flow = scales.merge(nav, on="code", how="left")
    flow["name"] = flow["full_name"].fillna(flow["name"])
    flow["symbol"] = flow["code"].apply(market_symbol)
    flow["category"] = flow["name"]
    flow["tech_group"] = flow["name"].apply(classify_tech)
    flow["huijin_visible_pool"] = flow["name"].apply(is_huijin_related)
    flow["latest_nav"] = pd.to_numeric(flow["latest_nav"], errors="coerce")
    flow = flow.sort_values(["code", "date"])
    flow["previous_shares"] = flow.groupby("code")["shares"].shift(1)
    flow["share_change"] = flow["shares"] - flow["previous_shares"]
    flow["net_flow_100m"] = flow["share_change"] * flow["latest_nav"] / 1e8
    flow["total_mktcap_100m"] = flow["shares"] * flow["latest_nav"] / 1e8
    flow["flow_strength_pct"] = flow["net_flow_100m"] / flow["total_mktcap_100m"] * 100
    flow["source"] = "AkShare交易所ETF份额日频+同花顺ETF最新单位净值估算"
    flow = flow.dropna(subset=["net_flow_100m"]).copy()
    return flow, dates[1:]


def add_returns(daily, group_name, returns):
    ret = returns[returns["return_group"].eq(group_name)][["date", "representative_return_pct"]]
    out = daily.merge(ret, on="date", how="left")
    out["avg_return_pct"] = out["representative_return_pct"]
    out["market_flow_relation"] = out.apply(lambda r: flow_relation(r["avg_return_pct"], r["net_flow_100m"]), axis=1)
    return out.drop(columns=["representative_return_pct"])


def window_summary(daily, windows=(5, 10, 20, 60)):
    rows = []
    dates = sorted(daily["date"].dropna().unique())
    for window in windows:
        available = len(dates)
        if available >= window:
            selected_dates = dates[-window:]
            selected = daily[daily["date"].isin(selected_dates)]
            cumulative = selected["net_flow_100m"].sum()
            start_scale = selected.sort_values("date").groupby("date")["total_mktcap_100m"].sum().iloc[0]
            strength = cumulative / start_scale * 100 if start_scale else None
            note = f"近{window}个交易日，按AkShare份额变化估算"
        else:
            cumulative = None
            start_scale = None
            strength = None
            note = f"可用交易日不足{window}日"
        rows.append(
            {
                "window_days": window,
                "available_visible_days": available,
                "cumulative_net_flow_100m": cumulative,
                "start_estimated_mktcap_100m": start_scale,
                "flow_strength_pct": strength,
                "note": note,
            }
        )
    return pd.DataFrame(rows)


def streak_metrics(daily):
    if daily.empty:
        return pd.DataFrame(columns=["metric", "value", "detail"])
    ordered = daily.sort_values("date")

    def current_streak(sign):
        count = 0
        for x in reversed(ordered["net_flow_100m"].tolist()):
            if (x > 0 and sign > 0) or (x < 0 and sign < 0):
                count += 1
            else:
                break
        return count

    mean = ordered["net_flow_100m"].mean()
    std = ordered["net_flow_100m"].std(ddof=0)
    low_threshold = mean - 2 * std
    high_threshold = mean + 2 * std
    anomalies = ordered[(ordered["net_flow_100m"].le(low_threshold)) | (ordered["net_flow_100m"].ge(high_threshold))]
    if anomalies.empty:
        anomalies = pd.concat([ordered.nsmallest(1, "net_flow_100m"), ordered.nlargest(1, "net_flow_100m")]).drop_duplicates()
    worst = ordered.loc[ordered["net_flow_100m"].idxmin()]
    best = ordered.loc[ordered["net_flow_100m"].idxmax()]
    return pd.DataFrame(
        [
            {"metric": "最新连续净流入天数", "value": current_streak(1), "detail": "从最新交易日向前连续统计"},
            {"metric": "最新连续净流出天数", "value": current_streak(-1), "detail": "从最新交易日向前连续统计"},
            {"metric": "最大单日净流入", "value": best["net_flow_100m"], "detail": pd.Timestamp(best["date"]).strftime("%Y-%m-%d")},
            {"metric": "最大单日净流出", "value": worst["net_flow_100m"], "detail": pd.Timestamp(worst["date"]).strftime("%Y-%m-%d")},
            {"metric": "异常大额日期", "value": "; ".join(pd.to_datetime(anomalies["date"]).dt.strftime("%Y-%m-%d")), "detail": "按均值±2倍标准差；若无则取最大流入/流出日"},
        ]
    )


def write_csv(df, name):
    df.rename(columns=COLUMN_LABELS).to_csv(WORK / name, index=False, encoding="utf-8-sig")


def build_tables(flow, dates):
    raw_cols = [
        "date",
        "code",
        "symbol",
        "name",
        "category",
        "tech_group",
        "huijin_visible_pool",
        "shares",
        "previous_shares",
        "share_change",
        "latest_nav",
        "latest_return_pct",
        "total_mktcap_100m",
        "net_flow_100m",
        "flow_strength_pct",
        "source",
    ]
    excel_scope = flow[
        flow["huijin_visible_pool"] | flow["tech_group"].isin(TECH_GROUPS) | flow["code"].isin(TARGET_CODES)
    ].copy()
    write_csv(excel_scope[raw_cols].sort_values(["date", "net_flow_100m"], ascending=[True, False]), "pdf_flow_raw.csv")
    returns = representative_returns(dates)

    huijin_rows = flow[flow["huijin_visible_pool"]].copy()
    huijin_daily = (
        huijin_rows.groupby("date", as_index=False)
        .agg(
            net_flow_100m=("net_flow_100m", "sum"),
            total_mktcap_100m=("total_mktcap_100m", "sum"),
            etf_count=("code", "nunique"),
        )
        .sort_values("date")
    )
    huijin_daily["cum_net_flow_100m"] = huijin_daily["net_flow_100m"].cumsum()
    huijin_daily["flow_strength_pct"] = huijin_daily["net_flow_100m"] / huijin_daily["total_mktcap_100m"] * 100
    huijin_daily = add_returns(huijin_daily, "汇金/宽基", returns)
    write_csv(huijin_daily, "huijin_daily.csv")
    write_csv(huijin_daily, "huijin_framework_daily.csv")
    write_csv(window_summary(huijin_daily), "huijin_framework_window.csv")

    contribution = (
        huijin_rows.groupby(["code", "symbol", "name", "tech_group"], as_index=False)
        .agg(
            observations=("date", "count"),
            cumulative_net_flow_100m=("net_flow_100m", "sum"),
            start_estimated_mktcap_100m=("total_mktcap_100m", "first"),
            avg_flow_strength_pct=("flow_strength_pct", "mean"),
        )
        .sort_values("cumulative_net_flow_100m")
    )
    total_abs = contribution["cumulative_net_flow_100m"].abs().sum()
    contribution["total_contribution_pct"] = contribution["cumulative_net_flow_100m"].abs() / total_abs * 100 if total_abs else 0
    write_csv(contribution, "huijin_framework_contribution.csv")
    write_csv(streak_metrics(huijin_daily), "huijin_framework_streak_anomaly.csv")

    tech = flow[flow["tech_group"].isin(TECH_GROUPS)].copy()
    tech_daily = (
        tech.groupby(["date", "tech_group"], as_index=False)
        .agg(
            net_flow_100m=("net_flow_100m", "sum"),
            total_mktcap_100m=("total_mktcap_100m", "sum"),
            etf_count=("code", "nunique"),
        )
        .sort_values(["tech_group", "date"])
    )
    frames = []
    for group, rows in tech_daily.groupby("tech_group"):
        rows = rows.sort_values("date").copy()
        rows["cum_net_flow_100m"] = rows["net_flow_100m"].cumsum()
        rows["flow_strength_pct"] = rows["net_flow_100m"] / rows["total_mktcap_100m"] * 100
        rows = add_returns(rows, group, returns)
        frames.append(rows)
    tech_daily = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    write_csv(tech_daily, "tech_group_daily.csv")
    write_csv(tech_daily, "tech_framework_daily.csv")

    summary_rows = []
    for group in TECH_GROUPS:
        rows = tech[tech["tech_group"].eq(group)].copy()
        daily_rows = tech_daily[tech_daily["tech_group"].eq(group)].copy() if not tech_daily.empty else pd.DataFrame()
        if rows.empty:
            summary_rows.append(
                {
                    "tech_group": group,
                    "cumulative_net_flow_100m": None,
                    "flow_direction": "无可用样本",
                    "flow_strength_pct": None,
                    "top_category": None,
                    "top_category_share_pct": None,
                    "divergence_count": 0,
                    "latest_outflow_streak_days": 0,
                }
            )
            continue
        by_etf = rows.groupby(["code", "symbol", "name"], as_index=False)["net_flow_100m"].sum()
        total = by_etf["net_flow_100m"].sum()
        top = by_etf.loc[by_etf["net_flow_100m"].idxmax()] if total > 0 else by_etf.loc[by_etf["net_flow_100m"].idxmin()]
        first_scale = rows.sort_values("date").groupby("date")["total_mktcap_100m"].sum().iloc[0]
        latest_outflow_streak = 0
        if not daily_rows.empty:
            for x in reversed(daily_rows.sort_values("date")["net_flow_100m"].tolist()):
                if x < 0:
                    latest_outflow_streak += 1
                else:
                    break
        divergence_count = daily_rows[(daily_rows["avg_return_pct"] > 0) & (daily_rows["net_flow_100m"] < 0)].shape[0] if not daily_rows.empty else 0
        summary_rows.append(
            {
                "tech_group": group,
                "cumulative_net_flow_100m": total,
                "flow_direction": "吸金" if total > 0 else "持续失血" if latest_outflow_streak >= 5 else "失血",
                "flow_strength_pct": total / first_scale * 100 if first_scale else None,
                "top_category": f"{top['symbol']} {top['name']}",
                "top_category_share_pct": abs(top["net_flow_100m"]) / abs(total) * 100 if total else None,
                "divergence_count": divergence_count,
                "latest_outflow_streak_days": latest_outflow_streak,
            }
        )
    write_csv(pd.DataFrame(summary_rows), "tech_framework_summary.csv")

    category_summary = (
        flow.groupby(["category", "tech_group", "huijin_visible_pool"], as_index=False)
        .agg(
            observations=("date", "count"),
            cumulative_net_flow_100m=("net_flow_100m", "sum"),
            avg_return_pct=("latest_return_pct", "mean"),
            avg_flow_strength_pct=("flow_strength_pct", "mean"),
            total_mktcap_100m=("total_mktcap_100m", "sum"),
        )
        .sort_values("cumulative_net_flow_100m")
    )
    write_csv(category_summary, "category_summary.csv")
    write_csv(excel_scope[["category", "tech_group", "huijin_visible_pool"]].drop_duplicates().sort_values("category"), "etf_classification.csv")

    estimated_window = []
    for group in ["汇金/宽基"] + TECH_GROUPS:
        daily_table = huijin_daily if group == "汇金/宽基" else tech_daily[tech_daily["tech_group"].eq(group)]
        temp = window_summary(daily_table)
        temp["estimated_group"] = group
        estimated_window.append(temp)
    write_csv(pd.concat(estimated_window, ignore_index=True), "estimated_flow_window.csv")
    write_csv(excel_scope[["code", "symbol", "name", "tech_group", "huijin_visible_pool", "latest_nav", "latest_return_pct"]].drop_duplicates("code"), "estimated_flow_universe.csv")
    write_csv(excel_scope[raw_cols], "estimated_flow_daily.csv")
    top_rows = []
    for window in [5, 10, 20, 60]:
        selected_dates = sorted(flow["date"].dropna().unique())[-window:]
        temp = flow[flow["date"].isin(selected_dates)].groupby(["code", "symbol", "name", "tech_group"], as_index=False)["net_flow_100m"].sum()
        temp["window_days"] = window
        top_rows.append(temp.sort_values("net_flow_100m").head(20))
    write_csv(pd.concat(top_rows, ignore_index=True), "estimated_flow_top_etf.csv")

    checklist = pd.DataFrame(
        [
            {"framework": "汇金 ETF 日度复盘", "requirement": "每日合计净流入/流出", "status": "已补齐", "location_or_note": "汇金框架-日度"},
            {"framework": "汇金 ETF 日度复盘", "requirement": "5/10/20/60日累计净流入", "status": "已补齐", "location_or_note": "汇金框架-窗口"},
            {"framework": "汇金 ETF 日度复盘", "requirement": "各ETF对总流量贡献", "status": "已补齐", "location_or_note": "汇金框架-贡献"},
            {"framework": "汇金 ETF 日度复盘", "requirement": "连续流入/流出天数及异常大额日期", "status": "已补齐", "location_or_note": "汇金框架-连续异常"},
            {"framework": "汇金 ETF 日度复盘", "requirement": "净流入占期初规模比例", "status": "已补齐", "location_or_note": "汇金框架-窗口/日度"},
            {"framework": "汇金 ETF 日度复盘", "requirement": "资金流与指数涨跌关系", "status": "已补齐", "location_or_note": "以代表ETF 510300 涨跌幅判断关系"},
            {"framework": "科技 ETF 横向比较", "requirement": "四大类日度与累计资金流", "status": "已补齐", "location_or_note": "科技框架-日度累计"},
            {"framework": "科技 ETF 横向比较", "requirement": "吸金/失血、集中度、资金流强度、背离", "status": "已补齐", "location_or_note": "科技框架-汇总"},
        ]
    )
    write_csv(checklist, "framework_checklist.csv")
    return huijin_daily, tech_daily


def make_charts(flow, huijin_daily, tech_daily):
    configure_font()
    fig, ax1 = plt.subplots(figsize=(9, 4.8))
    labels = huijin_daily["date"].dt.strftime("%m-%d")
    ax1.bar(labels, huijin_daily["net_flow_100m"], color=["#D65245" if x < 0 else "#2E8B57" for x in huijin_daily["net_flow_100m"]])
    ax1.axhline(0, color="#333333", lw=0.8)
    ax1.set_ylabel("日度净流入/流出(亿元)")
    ax1.tick_params(axis="x", labelrotation=75, labelsize=7)
    ax2 = ax1.twinx()
    ax2.plot(labels, huijin_daily["cum_net_flow_100m"], color="#174A7E", lw=1.6)
    ax2.set_ylabel("累计净流入/流出(亿元)")
    ax1.set_title("汇金/宽基相关ETF：日度资金流与累计")
    fig.tight_layout()
    fig.savefig(OUT / "huijin_daily_cum.png", dpi=180)
    plt.close(fig)

    latest_date = flow["date"].max()
    top = flow[flow["date"].eq(latest_date)].sort_values("net_flow_100m").head(35)
    pivot = top.pivot_table(index="name", columns=top["date"].dt.strftime("%m-%d"), values="net_flow_100m", aggfunc="sum").fillna(0)
    fig, ax = plt.subplots(figsize=(9.5, max(5, 0.25 * len(pivot))))
    im = ax.imshow(pivot.values, cmap="RdYlGn", aspect="auto", vmin=min(-10, pivot.values.min()), vmax=max(10, pivot.values.max()))
    ax.set_xticks(range(len(pivot.columns)), pivot.columns)
    ax.set_yticks(range(len(pivot.index)), pivot.index)
    ax.set_title("最新日ETF资金流热力图：净流出Top样本")
    fig.colorbar(im, ax=ax, label="净流入/流出(亿元)")
    fig.tight_layout()
    fig.savefig(OUT / "flow_heatmap.png", dpi=180)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 4.8))
    for group, rows in tech_daily.groupby("tech_group"):
        rows = rows.sort_values("date")
        ax.plot(rows["date"].dt.strftime("%m-%d"), rows["cum_net_flow_100m"], label=group, lw=1.6)
    ax.axhline(0, color="#333333", lw=0.8)
    ax.tick_params(axis="x", labelrotation=75, labelsize=7)
    ax.set_title("科技四大类累计资金流比较")
    ax.set_ylabel("累计净流入/流出(亿元)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "tech_group_cum.png", dpi=180)
    plt.close(fig)

    plot_df = pd.concat([huijin_daily.assign(group="汇金/宽基"), tech_daily.rename(columns={"tech_group": "group"})], ignore_index=True)
    fig, ax = plt.subplots(figsize=(8.8, 4.8))
    colors = plot_df["group"].astype("category").cat.codes
    ax.scatter(plot_df["avg_return_pct"], plot_df["net_flow_100m"], c=colors, cmap="tab10", alpha=0.75, s=38)
    ax.axhline(0, color="#333333", lw=0.8)
    ax.axvline(0, color="#333333", lw=0.8)
    ax.set_xlabel("代表ETF日涨跌幅(%)")
    ax.set_ylabel("日度净流入/流出(亿元)")
    ax.set_title("资金流与行情背离：上涨但赎回/下跌承接")
    fig.tight_layout()
    fig.savefig(OUT / "flow_return_divergence.png", dpi=180)
    plt.close(fig)


def main():
    flow, dates = build_flow_history()
    huijin_daily, tech_daily = build_tables(flow, dates)
    make_charts(flow, huijin_daily, tech_daily)
    print(f"built 60d framework from {len(flow)} ETF-date flow rows, {len(dates)} trading days")


if __name__ == "__main__":
    main()
