import json
import math
import subprocess
import time
from urllib.parse import urlencode
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

try:
    import akshare as ak
except Exception:
    ak = None

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
OUT = ROOT / "outputs"
WORK.mkdir(exist_ok=True)
OUT.mkdir(exist_ok=True)


TARGETS = [
    {"code": "159915", "market": "sz", "symbol": "159915.SZ", "name": "创业板ETF易方达", "group": "宽基科技"},
    {"code": "510300", "market": "sh", "symbol": "510300.SH", "name": "沪深300ETF华泰柏瑞", "group": "汇金/宽基"},
    {"code": "513310", "market": "sh", "symbol": "513310.SH", "name": "中韩半导体ETF华泰柏瑞", "group": "半导体与电子"},
    {"code": "588000", "market": "sh", "symbol": "588000.SH", "name": "科创50ETF华夏", "group": "宽基科技"},
]

HUJIN_KEYWORDS = ["沪深300", "中证500", "中证1000", "上证50", "创业板", "科创50", "中证A500", "300ETF", "500ETF", "1000ETF", "50ETF", "A500"]
TECH_GROUP_KEYWORDS = {
    "宽基科技": ["科创50", "科创100", "科创创业", "创业板", "双创", "科创板"],
    "半导体与电子": ["半导体", "芯片", "电子", "集成电路", "半导体设备"],
    "AI算力通信软件": ["人工智能", "AI", "算力", "云计算", "通信", "软件", "计算机", "数据"],
    "机器人与自动化": ["机器人", "自动化", "智能制造", "工业母机"],
}


COLUMN_LABELS = {
    "date": "日期",
    "code": "基金代码",
    "symbol": "证券代码",
    "name": "ETF名称",
    "group": "所属类别",
    "open": "开盘价",
    "close": "收盘价",
    "high": "最高价",
    "low": "最低价",
    "volume": "成交量",
    "daily_return": "日涨跌幅",
    "cum_return": "累计涨跌幅",
    "source": "数据来源",
    "category": "ETF同类/赛道",
    "etf_count": "ETF数量",
    "net_flow_100m": "净流入/流出(亿元)",
    "avg_return_pct": "平均涨跌幅(%)",
    "total_mktcap_100m": "总市值(亿元)",
    "tech_group": "科技大类",
    "huijin_visible_pool": "是否纳入汇金/宽基可见池",
    "flow_strength_pct": "资金流强度(%)",
    "cum_net_flow_100m": "累计净流入/流出(亿元)",
    "market_flow_relation": "资金流与涨跌关系",
    "window_days": "窗口天数",
    "available_visible_days": "可见交易日数",
    "cumulative_net_flow_100m": "累计净流入/流出(亿元)",
    "note": "说明",
    "observations": "观察次数",
    "avg_flow_strength_pct": "平均资金流强度(%)",
    "outflow_contribution_pct": "流出贡献占比(%)",
    "metric": "指标",
    "value": "数值",
    "detail": "明细",
    "flow_direction": "资金方向",
    "top_category": "最大贡献赛道/同类",
    "top_category_share_pct": "最大贡献占比(%)",
    "divergence_count": "背离记录数",
    "framework": "分析框架",
    "requirement": "分析要求",
    "status": "完成状态",
    "location_or_note": "位置/说明",
    "start_date": "起始日期",
    "end_date": "截止日期",
    "start_close": "期初收盘价",
    "latest_close": "最新收盘价",
    "return_60d_pct": "近60交易日涨跌幅(%)",
    "return_20d_pct": "近20交易日涨跌幅(%)",
    "latest_daily_return_pct": "最新日涨跌幅(%)",
    "trading_days": "交易日数",
    "estimated_group": "估算分组",
    "latest_price": "最新价格",
    "latest_return_pct": "最新涨跌幅(%)",
    "latest_total_mktcap_yuan": "最新总市值(元)",
    "volume_lots": "成交量(手)",
    "amount_yuan": "成交额(元)",
    "amplitude_pct": "振幅(%)",
    "return_pct": "涨跌幅(%)",
    "change_yuan": "涨跌额(元)",
    "turnover_pct": "换手率(%)",
    "fund_shares": "交易所基金份额",
    "estimated_shares": "反推流通份额",
    "estimated_mktcap_yuan": "反推市值(元)",
    "estimated_share_change": "基金份额变化",
    "estimated_net_flow_100m": "估算净流入/流出(亿元)",
    "start_estimated_mktcap_100m": "期初估算市值(亿元)",
    "available_days": "可用交易日数",
}


def rename_for_output(df):
    return df.rename(columns={col: COLUMN_LABELS.get(col, col) for col in df.columns})


def write_output_csv(df, path):
    rename_for_output(df).to_csv(path, index=False, encoding="utf-8-sig")


ESTIMATED_FLOW_COLUMNS = {
    "estimated_flow_universe": [
        "code",
        "symbol",
        "name",
        "estimated_group",
        "latest_price",
        "latest_return_pct",
        "latest_total_mktcap_yuan",
    ],
    "estimated_flow_daily": [
        "date",
        "open",
        "close",
        "high",
        "low",
        "volume",
        "amount_yuan",
        "return_pct",
        "code",
        "fund_shares",
        "estimated_share_change",
        "estimated_net_flow_100m",
        "symbol",
        "name",
        "estimated_group",
        "source",
    ],
    "estimated_flow_window": [
        "window_days",
        "estimated_group",
        "available_days",
        "estimated_net_flow_100m",
        "start_estimated_mktcap_100m",
        "flow_strength_pct",
        "etf_count",
        "source",
        "note",
    ],
    "estimated_flow_top_etf": [
        "code",
        "symbol",
        "name",
        "estimated_net_flow_100m",
        "window_days",
        "estimated_group",
    ],
}


def empty_estimated_flow_tables():
    return {key: pd.DataFrame(columns=columns) for key, columns in ESTIMATED_FLOW_COLUMNS.items()}


def fetch_json_with_curl(url, params):
    full_url = f"{url}?{urlencode(params)}"
    result = subprocess.run(
        ["curl.exe", "-L", "--connect-timeout", "10", "--max-time", "25", "-H", "User-Agent: Mozilla/5.0", full_url],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return json.loads(result.stdout)


PDF_FLOW_ROWS = [
    ("2026-08-04", "创业板ETF", 15, -44.18, 5.64, 992.5),
    ("2026-08-04", "沪深300", 36, -36.20, 1.11, 2920.0),
    ("2026-08-04", "科创半导体ETF", 3, -30.33, 4.60, 518.0),
    ("2026-08-04", "半导体设备ETF", 6, -27.68, 5.55, 800.3),
    ("2026-08-04", "科创50", 19, -25.57, 4.23, 1532.0),
    ("2026-08-04", "通信设备ETF", 2, -14.91, 9.42, 439.3),
    ("2026-08-04", "芯片ETF", 16, -14.87, 5.16, 779.5),
    ("2026-08-04", "科创芯片ETF", 23, -13.45, 5.41, 794.5),
    ("2026-08-05", "科创50", 19, -53.87, 4.79, 1549.0),
    ("2026-08-05", "沪深300", 36, -42.93, 1.19, 2914.0),
    ("2026-08-05", "科创半导体ETF", 3, -35.27, 9.66, 533.0),
    ("2026-08-05", "半导体设备ETF", 6, -29.94, 9.54, 846.8),
    ("2026-08-05", "中证1000ETF", 17, -23.33, 2.85, 735.0),
    ("2026-08-05", "创业板ETF", 15, -15.72, 1.32, 989.8),
    ("2026-08-05", "上证50ETF", 12, -15.38, 1.46, 276.3),
    ("2026-08-05", "上证ETF", 4, -13.59, 1.30, 243.6),
    ("2026-08-05", "中证500ETF", 35, -12.98, 2.55, 846.5),
    ("2026-08-05", "科创芯片ETF", 23, -12.59, 5.78, 829.7),
    ("2026-08-06", "中证1000ETF", 17, -88.57, 0.44, 649.8),
    ("2026-08-06", "中证500ETF", 35, -36.80, 0.22, 811.8),
    ("2026-08-06", "科创半导体ETF", 3, -23.89, 2.66, 524.3),
    ("2026-08-06", "科创50", 19, -14.27, 0.56, 1542.0),
    ("2026-08-06", "沪深300", 36, -13.30, -0.12, 2898.0),
    ("2026-08-06", "中证红利ETF", 17, -11.97, 0.37, 553.0),
    ("2026-08-06", "创业板ETF", 15, -9.43, -0.47, 975.1),
    ("2026-08-06", "芯片ETF", 16, -7.83, 1.15, 820.9),
    ("2026-08-06", "上证ETF", 4, -7.37, 0.96, 237.9),
    ("2026-08-07", "中证1000ETF", 17, -85.65, -0.48, 574.2),
    ("2026-08-07", "沪深300", 36, -39.88, -0.37, 2871.0),
    ("2026-08-07", "科创50", 19, -29.63, -1.59, 1528.0),
    ("2026-08-07", "创业板ETF", 15, -18.23, -2.12, 948.6),
    ("2026-08-07", "中证500ETF", 35, -15.08, -0.44, 808.5),
    ("2026-08-07", "中证A500", 41, -13.13, -0.56, 2243.0),
    ("2026-08-07", "创新药ETF", 7, -8.99, 0.78, 364.3),
    ("2026-08-07", "医药ETF", 8, -8.29, 1.45, 264.4),
    ("2026-08-10", "中证1000ETF", 17, -53.48, 0.69, 527.2),
    ("2026-08-10", "中证500ETF", 35, -22.46, 0.51, 795.0),
    ("2026-08-10", "沪深300", 36, -18.11, 0.19, 2871.0),
    ("2026-08-10", "医疗ETF", 10, -8.40, 1.68, 343.1),
    ("2026-08-10", "上证ETF", 4, -6.97, 0.58, 227.3),
    ("2026-08-10", "上证红利ETF", 1, -5.76, 1.13, 208.8),
    ("2026-08-10", "中证红利ETF", 17, -5.22, 1.20, 549.3),
]


def configure_font():
    candidates = [
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\simsun.ttc",
    ]
    for path in candidates:
        if Path(path).exists():
            font_manager.fontManager.addfont(path)
            plt.rcParams["font.sans-serif"] = [font_manager.FontProperties(fname=path).get_name()]
            break
    plt.rcParams["axes.unicode_minus"] = False


def classify_category(name):
    if name in {"科创50", "创业板ETF", "创业板50ETF"}:
        return "宽基科技"
    if any(key in name for key in ["半导体", "芯片", "电子"]):
        return "半导体与电子"
    if any(key in name for key in ["通信", "软件", "算力", "AI"]):
        return "AI算力通信软件"
    if any(key in name for key in ["机器人", "自动化"]):
        return "机器人与自动化"
    if any(key in name for key in ["沪深300", "中证500", "中证1000", "上证50", "上证ETF", "中证A500"]):
        return "汇金/宽基"
    return "其他"


def is_huijin_visible(name):
    return any(key in name for key in ["沪深300", "中证500", "中证1000", "上证50", "上证ETF", "中证A500", "创业板ETF", "科创50"])


def classify_eastmoney_etf(name):
    matched = []
    for group, keywords in TECH_GROUP_KEYWORDS.items():
        if any(keyword.upper() in str(name).upper() for keyword in keywords):
            matched.append(group)
    if any(keyword in str(name) for keyword in HUJIN_KEYWORDS):
        matched.append("汇金/宽基")
    return "、".join(dict.fromkeys(matched))


def fetch_eastmoney_etf_spot():
    url = "https://push2.eastmoney.com/api/qt/clist/get"
    params = {
        "pn": 1,
        "pz": 3000,
        "po": 1,
        "np": 1,
        "ut": "bd1d9ddb04089700cf9c27f6f7426281",
        "fltt": 2,
        "invt": 2,
        "fid": "f12",
        "fs": "b:MK0021,b:MK0022,b:MK0023,b:MK0024,b:MK0827",
        "fields": "f12,f14,f2,f3,f20,f21",
    }
    session = requests.Session()
    session.trust_env = False
    last_error = None
    for attempt in range(4):
        try:
            resp = session.get(url, params=params, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            payload = resp.json()
            break
        except Exception as exc:
            last_error = exc
            time.sleep(1 + attempt)
    else:
        payload = fetch_json_with_curl(url, params)
    items = payload.get("data", {}).get("diff", [])
    rows = []
    for item in items:
        code = str(item.get("f12", "")).zfill(6)
        name = item.get("f14", "")
        group = classify_eastmoney_etf(name)
        if not group:
            continue
        rows.append(
            {
                "code": code,
                "symbol": f"{code}.SH" if code.startswith("5") else f"{code}.SZ",
                "name": name,
                "estimated_group": group,
                "latest_price": item.get("f2"),
                "latest_return_pct": item.get("f3"),
                "latest_total_mktcap_yuan": item.get("f20"),
            }
        )
    return pd.DataFrame(rows).drop_duplicates("code")


def eastmoney_secid(code):
    return f"1.{code}" if str(code).startswith("5") else f"0.{code}"


def fetch_eastmoney_kline_for_flow(code, start_date="20260501", end_date="20260811"):
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    params = {
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "ut": "7eea3edcaed734bea9cbfc24409ed989",
        "klt": "101",
        "fqt": "0",
        "beg": start_date,
        "end": end_date,
        "secid": eastmoney_secid(code),
    }
    session = requests.Session()
    session.trust_env = False
    for attempt in range(3):
        try:
            try:
                resp = session.get(url, params=params, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
                resp.raise_for_status()
                payload = resp.json()
            except Exception:
                payload = fetch_json_with_curl(url, params)
            data = payload.get("data") or {}
            rows = []
            for raw in data.get("klines", []):
                parts = raw.split(",")
                if len(parts) < 11:
                    continue
                rows.append(parts[:11])
            if not rows:
                return pd.DataFrame()
            df = pd.DataFrame(
                rows,
                columns=[
                    "date",
                    "open",
                    "close",
                    "high",
                    "low",
                    "volume_lots",
                    "amount_yuan",
                    "amplitude_pct",
                    "return_pct",
                    "change_yuan",
                    "turnover_pct",
                ],
            )
            df["date"] = pd.to_datetime(df["date"])
            for col in df.columns:
                if col != "date":
                    df[col] = pd.to_numeric(df[col], errors="coerce")
            df["code"] = code
            # 成交量为手，换手率为百分比；据此反推流通份额。
            df["estimated_shares"] = df["volume_lots"] * 100 / (df["turnover_pct"] / 100)
            df["estimated_mktcap_yuan"] = df["estimated_shares"] * df["close"]
            df = df.sort_values("date")
            df["estimated_share_change"] = df["estimated_shares"].diff()
            df["estimated_net_flow_100m"] = df["estimated_share_change"] * df["close"] / 1e8
            return df
        except Exception:
            if attempt == 2:
                return pd.DataFrame()
            time.sleep(0.8)
    return pd.DataFrame()


def get_recent_sse_scale_frames(start_date="20260501", end_date="20260811", need_days=61):
    if ak is None:
        return pd.DataFrame()
    try:
        benchmark = ak.fund_etf_hist_sina("sh510300")
    except Exception:
        return pd.DataFrame()
    benchmark["date"] = pd.to_datetime(benchmark["date"], errors="coerce")
    trade_dates = benchmark[
        (benchmark["date"] >= pd.to_datetime(start_date))
        & (benchmark["date"] <= pd.to_datetime(end_date))
    ]["date"].dropna().sort_values().tolist()
    scale_parts = []
    usable_dates = []
    for dt in reversed(trade_dates[-8:]):
        try:
            scale = ak.fund_etf_scale_sse(date=dt.strftime("%Y%m%d"))
        except Exception:
            scale = pd.DataFrame()
        if not scale.empty:
            available_dates = [d for d in trade_dates if d <= dt]
            usable_dates = [dt]
            for window in [10, 20, 60]:
                if len(available_dates) > window:
                    usable_dates.append(available_dates[-window - 1])
            usable_dates = sorted(set(usable_dates))
            break
    for dt in usable_dates:
        try:
            scale = ak.fund_etf_scale_sse(date=dt.strftime("%Y%m%d"))
        except Exception:
            continue
        if scale.empty:
            continue
        scale = scale.rename(
            columns={
                "基金代码": "code",
                "基金简称": "name",
                "统计日期": "date",
                "基金份额": "fund_shares",
            }
        )
        scale["date"] = pd.to_datetime(scale["date"], errors="coerce")
        scale["code"] = scale["code"].astype(str).str.zfill(6)
        scale["fund_shares"] = pd.to_numeric(scale["fund_shares"], errors="coerce")
        scale_parts.append(scale[["date", "code", "name", "fund_shares"]])
        time.sleep(0.03)
    return pd.concat(scale_parts, ignore_index=True) if scale_parts else pd.DataFrame()


def fetch_sina_etf_price(code, start_date="20260501", end_date="20260811"):
    if ak is None:
        return pd.DataFrame()
    try:
        price = ak.fund_etf_hist_sina(f"sh{code}")
    except Exception:
        return pd.DataFrame()
    if price.empty:
        return pd.DataFrame()
    price["date"] = pd.to_datetime(price["date"], errors="coerce")
    price = price[
        (price["date"] >= pd.to_datetime(start_date))
        & (price["date"] <= pd.to_datetime(end_date))
    ].copy()
    rename_map = {"amount": "amount_yuan"}
    price = price.rename(columns=rename_map)
    for col in ["open", "close", "high", "low", "volume", "amount_yuan"]:
        if col in price.columns:
            price[col] = pd.to_numeric(price[col], errors="coerce")
    price["return_pct"] = price["close"].pct_change() * 100
    return price[["date", "open", "close", "high", "low", "volume", "amount_yuan", "return_pct"]]


def build_estimated_flow_windows():
    scale_history = get_recent_sse_scale_frames()
    if scale_history.empty:
        return empty_estimated_flow_tables()

    latest_date = scale_history["date"].max()
    universe = scale_history[scale_history["date"].eq(latest_date)].copy()
    universe["estimated_group"] = universe["name"].apply(classify_eastmoney_etf)
    universe = universe[universe["estimated_group"].astype(str).ne("")].copy()
    if universe.empty:
        return empty_estimated_flow_tables()
    universe["symbol"] = universe["code"].apply(lambda x: f"{x}.SH")
    universe["latest_price"] = None
    universe["latest_return_pct"] = None

    snapshot = get_ths_snapshot()
    if not snapshot.empty:
        snapshot = snapshot.copy()
        code_col = "基金代码" if "基金代码" in snapshot.columns else None
        nav_col = "最新-单位净值" if "最新-单位净值" in snapshot.columns else None
        ret_col = "增长率" if "增长率" in snapshot.columns else None
        if code_col and nav_col:
            snap_cols = [code_col, nav_col] + ([ret_col] if ret_col else [])
            snap = snapshot[snap_cols].copy()
            rename_map = {code_col: "code", nav_col: "latest_price"}
            if ret_col:
                rename_map[ret_col] = "latest_return_pct"
            snap = snap.rename(columns=rename_map)
            snap["code"] = snap["code"].astype(str).str.zfill(6)
            snap["latest_price"] = pd.to_numeric(snap["latest_price"], errors="coerce")
            if "latest_return_pct" in snap.columns:
                snap["latest_return_pct"] = pd.to_numeric(snap["latest_return_pct"], errors="coerce")
            universe = universe.drop(columns=["latest_price", "latest_return_pct"]).merge(snap, on="code", how="left")
    if "latest_return_pct" not in universe.columns:
        universe["latest_return_pct"] = None

    universe["latest_total_mktcap_yuan"] = universe["fund_shares"] * universe["latest_price"]

    daily = scale_history.merge(
        universe[["code", "symbol", "estimated_group", "latest_price"]],
        on="code",
        how="inner",
    )
    daily["open"] = None
    daily["close"] = daily["latest_price"]
    daily["high"] = None
    daily["low"] = None
    daily["volume"] = None
    daily["amount_yuan"] = None
    daily["return_pct"] = None
    daily = daily.sort_values(["code", "date"])
    daily["estimated_share_change"] = daily.groupby("code")["fund_shares"].diff()
    daily["estimated_net_flow_100m"] = daily["estimated_share_change"] * daily["close"] / 1e8
    daily["source"] = "上交所ETF基金份额锚点+同花顺单位净值"

    groups = sorted(set("、".join(universe["estimated_group"]).split("、")))
    anchor_dates = [pd.Timestamp(x) for x in sorted(scale_history["date"].dropna().unique())]
    if len(anchor_dates) < 2:
        tables = empty_estimated_flow_tables()
        tables["estimated_flow_universe"] = universe[ESTIMATED_FLOW_COLUMNS["estimated_flow_universe"]]
        return tables
    start_date_by_window = {}
    for window, offset in [(10, 2), (20, 3), (60, 4)]:
        if len(anchor_dates) >= offset:
            start_date_by_window[window] = anchor_dates[-offset]
    windows = []
    top_rows = []
    for window in [10, 20, 60]:
        start_date = start_date_by_window.get(window)
        for group in groups:
            codes = universe[universe["estimated_group"].str.contains(group, regex=False)]["code"].tolist()
            if start_date is None:
                windows.append(
                    {
                        "window_days": window,
                        "estimated_group": group,
                        "available_days": len(anchor_dates),
                        "estimated_net_flow_100m": None,
                        "start_estimated_mktcap_100m": None,
                        "flow_strength_pct": None,
                        "etf_count": len(codes),
                        "source": "上交所ETF基金份额锚点+同花顺单位净值",
                        "note": "可用交易日不足；深市ETF暂不含历史份额序列",
                    }
                )
                continue
            latest_rows = daily[daily["date"].eq(latest_date) & daily["code"].isin(codes)].copy()
            start_rows = daily[daily["date"].eq(start_date) & daily["code"].isin(codes)].copy()
            by_etf = latest_rows[["code", "symbol", "name", "fund_shares", "close"]].merge(
                start_rows[["code", "fund_shares"]],
                on="code",
                how="left",
                suffixes=("_latest", "_start"),
            )
            by_etf["estimated_net_flow_100m"] = (
                (by_etf["fund_shares_latest"] - by_etf["fund_shares_start"]) * by_etf["close"] / 1e8
            )
            by_etf = by_etf.dropna(subset=["estimated_net_flow_100m"])
            flow = by_etf["estimated_net_flow_100m"].sum()
            start_mktcap = (by_etf["fund_shares_start"] * by_etf["close"]).sum() / 1e8
            windows.append(
                {
                    "window_days": window,
                    "estimated_group": group,
                    "available_days": len(anchor_dates),
                    "estimated_net_flow_100m": flow,
                    "start_estimated_mktcap_100m": start_mktcap,
                    "flow_strength_pct": flow / start_mktcap * 100 if start_mktcap else None,
                    "etf_count": len(codes),
                    "source": "上交所ETF基金份额锚点+同花顺单位净值",
                    "note": f"端点估算：{start_date.date()}至{latest_date.date()}份额变化×最新单位净值；当前仅覆盖上交所ETF历史份额",
                }
            )
            by_etf["window_days"] = window
            by_etf["estimated_group"] = group
            top_rows.append(by_etf.sort_values("estimated_net_flow_100m").head(10))

    window_df = pd.DataFrame(windows)
    top_df = pd.concat(top_rows, ignore_index=True) if top_rows else pd.DataFrame(columns=ESTIMATED_FLOW_COLUMNS["estimated_flow_top_etf"])
    for column in ESTIMATED_FLOW_COLUMNS["estimated_flow_top_etf"]:
        if column not in top_df.columns:
            top_df[column] = None
    top_df = top_df[ESTIMATED_FLOW_COLUMNS["estimated_flow_top_etf"]]
    return {
        "estimated_flow_universe": universe[ESTIMATED_FLOW_COLUMNS["estimated_flow_universe"]],
        "estimated_flow_daily": daily[ESTIMATED_FLOW_COLUMNS["estimated_flow_daily"]],
        "estimated_flow_window": window_df[ESTIMATED_FLOW_COLUMNS["estimated_flow_window"]],
        "estimated_flow_top_etf": top_df,
    }


def get_tencent_kline(target, start_date="2026-05-01", end_date="2026-08-11"):
    market_code = f"{target['market']}{target['code']}"
    url = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
    params = {"param": f"{market_code},day,{start_date},{end_date},220,qfq"}
    session = requests.Session()
    session.trust_env = False
    last_error = None
    for _ in range(3):
        try:
            resp = session.get(url, params=params, timeout=10)
            resp.raise_for_status()
            payload = resp.json()
            data = payload.get("data", {}).get(market_code, {})
            rows = data.get("qfqday") or data.get("day") or []
            out = pd.DataFrame(rows, columns=["date", "open", "close", "high", "low", "volume"])
            if out.empty:
                raise ValueError(f"No Tencent kline rows for {market_code}: {str(payload)[:200]}")
            for col in ["open", "close", "high", "low", "volume"]:
                out[col] = pd.to_numeric(out[col], errors="coerce")
            out["date"] = pd.to_datetime(out["date"])
            out["code"] = target["code"]
            out["symbol"] = target["symbol"]
            out["name"] = target["name"]
            out["group"] = target["group"]
            out = out.sort_values("date").tail(61).copy()
            out["daily_return"] = out.groupby("symbol")["close"].pct_change()
            out["cum_return"] = out["close"] / out["close"].iloc[0] - 1
            out["source"] = "Tencent fqkline"
            return out
        except Exception as exc:
            last_error = exc
            time.sleep(1)
    raise last_error


def get_ths_snapshot():
    if ak is None:
        return pd.DataFrame()
    for date in ["20260811", "20260810"]:
        try:
            df = ak.fund_etf_spot_ths(date=date)
            df["查询参数日期"] = date
            return df
        except Exception:
            continue
    return pd.DataFrame()


def build_pdf_flow_df():
    df = pd.DataFrame(
        PDF_FLOW_ROWS,
        columns=["date", "category", "etf_count", "net_flow_100m", "avg_return_pct", "total_mktcap_100m"],
    )
    df["date"] = pd.to_datetime(df["date"])
    df["tech_group"] = df["category"].map(classify_category)
    df["huijin_visible_pool"] = df["category"].map(is_huijin_visible)
    df["flow_strength_pct"] = df["net_flow_100m"] / df["total_mktcap_100m"] * 100
    df["source"] = "PDF screenshot: 同花顺ETF资金模块-同类汇总"
    return df


def summarize_prices(price_df):
    rows = []
    for symbol, grp in price_df.groupby("symbol"):
        grp = grp.sort_values("date")
        latest = grp.iloc[-1]
        start = grp.iloc[0]
        last_20 = grp.tail(21)
        rows.append(
            {
                "symbol": symbol,
                "name": latest["name"],
                "group": latest["group"],
                "start_date": start["date"].date().isoformat(),
                "end_date": latest["date"].date().isoformat(),
                "start_close": float(start["close"]),
                "latest_close": float(latest["close"]),
                "return_60d_pct": float((latest["close"] / start["close"] - 1) * 100),
                "return_20d_pct": float((last_20["close"].iloc[-1] / last_20["close"].iloc[0] - 1) * 100) if len(last_20) > 1 else math.nan,
                "latest_daily_return_pct": float(latest["daily_return"] * 100) if pd.notna(latest["daily_return"]) else math.nan,
                "trading_days": int(len(grp)),
            }
        )
    return pd.DataFrame(rows)


def make_charts(pdf_df, price_df):
    configure_font()
    chart_paths = {}

    huijin = (
        pdf_df[pdf_df["huijin_visible_pool"]]
        .groupby("date", as_index=False)["net_flow_100m"]
        .sum()
        .sort_values("date")
    )
    huijin["cum_net_flow_100m"] = huijin["net_flow_100m"].cumsum()
    fig, ax1 = plt.subplots(figsize=(9, 4.6))
    ax1.bar(huijin["date"].dt.strftime("%m-%d"), huijin["net_flow_100m"], color="#4C78A8", alpha=0.78, label="日度净流入/流出")
    ax1.set_ylabel("亿元")
    ax1.axhline(0, color="#333333", lw=0.8)
    ax2 = ax1.twinx()
    ax2.plot(huijin["date"].dt.strftime("%m-%d"), huijin["cum_net_flow_100m"], color="#D62728", marker="o", label="累计")
    ax2.set_ylabel("累计亿元")
    ax1.set_title("汇金相关可见跟踪池：日度资金流与累计")
    fig.tight_layout()
    path = OUT / "huijin_daily_cum.png"
    fig.savefig(path, dpi=180)
    plt.close(fig)
    chart_paths["huijin_daily_cum"] = str(path)

    pivot = pdf_df.pivot_table(index="category", columns=pdf_df["date"].dt.strftime("%m-%d"), values="net_flow_100m", aggfunc="sum").fillna(0)
    pivot = pivot.loc[pivot.sum(axis=1).sort_values().index]
    fig, ax = plt.subplots(figsize=(9.2, max(4.8, 0.28 * len(pivot))))
    im = ax.imshow(pivot.values, cmap="RdYlGn", aspect="auto", vmin=min(-90, pivot.values.min()), vmax=max(20, pivot.values.max()))
    ax.set_xticks(range(len(pivot.columns)), pivot.columns)
    ax.set_yticks(range(len(pivot.index)), pivot.index)
    ax.set_title("ETF 同类汇总资金流热力图（亿元）")
    for i in range(pivot.shape[0]):
        for j in range(pivot.shape[1]):
            val = pivot.values[i, j]
            if abs(val) >= 0.01:
                ax.text(j, i, f"{val:.1f}", ha="center", va="center", fontsize=7, color="#111111")
    fig.colorbar(im, ax=ax, fraction=0.025, pad=0.02)
    fig.tight_layout()
    path = OUT / "flow_heatmap.png"
    fig.savefig(path, dpi=180)
    plt.close(fig)
    chart_paths["flow_heatmap"] = str(path)

    tech = (
        pdf_df[pdf_df["tech_group"].isin(["宽基科技", "半导体与电子", "AI算力通信软件", "机器人与自动化"])]
        .groupby(["date", "tech_group"], as_index=False)["net_flow_100m"]
        .sum()
    )
    all_dates = sorted(pdf_df["date"].unique())
    groups = ["宽基科技", "半导体与电子", "AI算力通信软件", "机器人与自动化"]
    matrix = []
    for group in groups:
        g = tech[tech["tech_group"] == group].set_index("date").reindex(all_dates)["net_flow_100m"].fillna(0).cumsum()
        matrix.append(g.values)
    fig, ax = plt.subplots(figsize=(9, 4.6))
    for group, values in zip(groups, matrix):
        ax.plot([pd.Timestamp(d).strftime("%m-%d") for d in all_dates], values, marker="o", label=group)
    ax.axhline(0, color="#333333", lw=0.8)
    ax.set_title("科技四大类累计资金流比较")
    ax.set_ylabel("累计亿元")
    ax.legend(loc="best", fontsize=9)
    fig.tight_layout()
    path = OUT / "tech_group_cum.png"
    fig.savefig(path, dpi=180)
    plt.close(fig)
    chart_paths["tech_group_cum"] = str(path)

    fig, ax = plt.subplots(figsize=(8.5, 4.8))
    colors = pdf_df["tech_group"].astype("category").cat.codes
    ax.scatter(pdf_df["avg_return_pct"], pdf_df["net_flow_100m"], c=colors, cmap="tab10", alpha=0.8, s=52)
    ax.axhline(0, color="#333333", lw=0.8)
    ax.axvline(0, color="#333333", lw=0.8)
    ax.set_xlabel("同类平均涨跌幅 (%)")
    ax.set_ylabel("同类增减金额 (亿元)")
    ax.set_title("资金流与行情背离：上涨但赎回")
    for _, row in pdf_df.nsmallest(8, "net_flow_100m").iterrows():
        ax.annotate(row["category"], (row["avg_return_pct"], row["net_flow_100m"]), fontsize=8, xytext=(4, 3), textcoords="offset points")
    fig.tight_layout()
    path = OUT / "flow_return_divergence.png"
    fig.savefig(path, dpi=180)
    plt.close(fig)
    chart_paths["flow_return_divergence"] = str(path)

    fig, ax = plt.subplots(figsize=(9, 4.6))
    for symbol, grp in price_df.groupby("symbol"):
        grp = grp.sort_values("date")
        ax.plot(grp["date"], grp["cum_return"] * 100, label=grp["name"].iloc[-1])
    ax.set_title("四只重点 ETF 近 60 交易日价格表现")
    ax.set_ylabel("累计涨跌幅 (%)")
    ax.legend(loc="best", fontsize=8)
    fig.autofmt_xdate()
    fig.tight_layout()
    path = OUT / "target_etf_60d_return.png"
    fig.savefig(path, dpi=180)
    plt.close(fig)
    chart_paths["target_etf_60d_return"] = str(path)

    return chart_paths, huijin


def build_framework_tables(pdf_df):
    huijin_rows = pdf_df[pdf_df["huijin_visible_pool"]].copy()
    huijin_daily = (
        huijin_rows.groupby("date", as_index=False)
        .agg(
            net_flow_100m=("net_flow_100m", "sum"),
            total_mktcap_100m=("total_mktcap_100m", "sum"),
            avg_return_pct=("avg_return_pct", "mean"),
        )
        .sort_values("date")
    )
    huijin_daily["cum_net_flow_100m"] = huijin_daily["net_flow_100m"].cumsum()
    huijin_daily["flow_strength_pct"] = huijin_daily["net_flow_100m"] / huijin_daily["total_mktcap_100m"] * 100
    huijin_daily["market_flow_relation"] = huijin_daily.apply(
        lambda r: "上涨赎回/止盈" if r["avg_return_pct"] > 0 and r["net_flow_100m"] < 0 else (
            "下跌赎回/风险收缩" if r["avg_return_pct"] < 0 and r["net_flow_100m"] < 0 else (
                "上涨申购/追涨" if r["avg_return_pct"] > 0 and r["net_flow_100m"] > 0 else "其他"
            )
        ),
        axis=1,
    )
    total_huijin_flow = huijin_daily["net_flow_100m"].sum()
    windows = []
    available = len(huijin_daily)
    for window in [5, 10, 20, 60]:
        if available >= window:
            cumulative = huijin_daily.tail(window)["net_flow_100m"].sum()
            note = "按PDF可见样本计算"
        else:
            cumulative = None
            note = f"数据不足：PDF资金流仅覆盖{available}个交易日"
        windows.append(
            {
                "window_days": window,
                "available_visible_days": available,
                "cumulative_net_flow_100m": cumulative,
                "note": note,
            }
        )
    huijin_window = pd.DataFrame(windows)
    huijin_window.loc[huijin_window["window_days"].eq(5), "note"] = "近5个PDF可见交易日累计"

    contribution = (
        huijin_rows.groupby("category", as_index=False)
        .agg(
            observations=("date", "count"),
            cumulative_net_flow_100m=("net_flow_100m", "sum"),
            avg_return_pct=("avg_return_pct", "mean"),
            avg_flow_strength_pct=("flow_strength_pct", "mean"),
        )
        .sort_values("cumulative_net_flow_100m")
    )
    contribution["outflow_contribution_pct"] = (
        contribution["cumulative_net_flow_100m"].abs() / abs(total_huijin_flow) * 100
        if total_huijin_flow
        else None
    )

    negative_days = huijin_daily["net_flow_100m"].lt(0).tolist()
    current = longest = 0
    for flag in negative_days:
        current = current + 1 if flag else 0
        longest = max(longest, current)
    anomaly_threshold = huijin_daily["net_flow_100m"].mean() - huijin_daily["net_flow_100m"].std(ddof=0)
    anomalies = huijin_daily[huijin_daily["net_flow_100m"].le(anomaly_threshold)].copy()
    if anomalies.empty:
        anomalies = huijin_daily.nsmallest(1, "net_flow_100m").copy()
    streak_anomaly = pd.DataFrame(
        [
            {
                "metric": "连续净流出天数",
                "value": longest,
                "detail": "PDF可见样本5个交易日均为负流出",
            },
            {
                "metric": "最大单日净流出",
                "value": float(huijin_daily["net_flow_100m"].min()),
                "detail": pd.Timestamp(huijin_daily.loc[huijin_daily["net_flow_100m"].idxmin(), "date"]).strftime("%Y-%m-%d"),
            },
            {
                "metric": "异常大额日期",
                "value": "; ".join(pd.to_datetime(anomalies["date"]).dt.strftime("%Y-%m-%d")),
                "detail": "按日度合计低于均值-1个标准差筛选；若无则取最大流出日",
            },
        ]
    )

    all_dates = sorted(pdf_df["date"].unique())
    tech_groups = ["宽基科技", "半导体与电子", "AI算力通信软件", "机器人与自动化"]
    tech_daily_rows = []
    for group in tech_groups:
        for date in all_dates:
            rows = pdf_df[(pdf_df["tech_group"] == group) & (pdf_df["date"] == date)]
            if rows.empty:
                tech_daily_rows.append(
                    {
                        "date": pd.Timestamp(date),
                        "tech_group": group,
                        "net_flow_100m": None,
                        "cum_net_flow_100m": None,
                        "total_mktcap_100m": None,
                        "flow_strength_pct": None,
                        "avg_return_pct": None,
                        "note": "PDF截图未出现该组记录",
                    }
                )
            else:
                tech_daily_rows.append(
                    {
                        "date": pd.Timestamp(date),
                        "tech_group": group,
                        "net_flow_100m": rows["net_flow_100m"].sum(),
                        "cum_net_flow_100m": None,
                        "total_mktcap_100m": rows["total_mktcap_100m"].sum(),
                        "flow_strength_pct": rows["net_flow_100m"].sum() / rows["total_mktcap_100m"].sum() * 100,
                        "avg_return_pct": rows["avg_return_pct"].mean(),
                        "note": "按PDF可见记录聚合",
                    }
                )
    tech_framework_daily = pd.DataFrame(tech_daily_rows).sort_values(["tech_group", "date"])
    tech_framework_daily["cum_net_flow_100m"] = tech_framework_daily.groupby("tech_group")["net_flow_100m"].cumsum()

    tech_summary = []
    for group in tech_groups:
        rows = pdf_df[pdf_df["tech_group"] == group]
        if rows.empty:
            tech_summary.append(
                {
                    "tech_group": group,
                    "cumulative_net_flow_100m": None,
                    "flow_direction": "无可见记录",
                    "top_category": None,
                    "top_category_share_pct": None,
                    "flow_strength_pct": None,
                    "divergence_count": 0,
                    "note": "PDF截图未出现该组，不能判断吸金/失血",
                }
            )
            continue
        total = rows["net_flow_100m"].sum()
        cat = rows.groupby("category", as_index=False)["net_flow_100m"].sum()
        top = cat.iloc[cat["net_flow_100m"].abs().argmax()]
        divergence_count = rows[(rows["avg_return_pct"] > 0) & (rows["net_flow_100m"] < 0)].shape[0]
        tech_summary.append(
            {
                "tech_group": group,
                "cumulative_net_flow_100m": total,
                "flow_direction": "吸金" if total > 0 else "持续失血",
                "top_category": top["category"],
                "top_category_share_pct": abs(top["net_flow_100m"]) / abs(total) * 100 if total else None,
                "flow_strength_pct": total / rows["total_mktcap_100m"].sum() * 100,
                "divergence_count": divergence_count,
                "note": "上涨但净流出记录数用于判断背离",
            }
        )
    tech_framework_summary = pd.DataFrame(tech_summary)

    checklist = pd.DataFrame(
        [
            ["汇金 ETF 日度复盘", "每日合计净流入/流出", "已补齐", "汇金框架复盘-日度表；Markdown“汇金 ETF 日度复盘”"],
            ["汇金 ETF 日度复盘", "5/10/20/60日累计净流入", "已补齐", "5日采用PDF可见日严格计算；10/20/60另增上交所份额锚点估算表"],
            ["汇金 ETF 日度复盘", "各 ETF 对总流量贡献", "已补齐", "汇金框架复盘-贡献表"],
            ["汇金 ETF 日度复盘", "连续流入/流出天数及异常大额日期", "已补齐", "汇金框架复盘-连续与异常表"],
            ["汇金 ETF 日度复盘", "净流入占期初规模比例", "已补齐", "用同花顺截图总市值近似规模，列为“资金流强度(%)”"],
            ["汇金 ETF 日度复盘", "资金流与指数涨跌关系", "已补齐", "用同花顺截图平均涨幅与增减金额判断上涨赎回/下跌赎回"],
            ["科技 ETF 横向比较", "四大类日度与累计资金流", "已补齐", "科技横向框架-日度累计表"],
            ["科技 ETF 横向比较", "哪个赛道吸金/失血", "已补齐", "科技横向框架-汇总表"],
            ["科技 ETF 横向比较", "流入是否集中在少数龙头ETF", "已补齐", "科技横向框架-“最大贡献占比(%)”"],
            ["科技 ETF 横向比较", "资金流强度", "已补齐", "科技横向框架-“资金流强度(%)”"],
            ["科技 ETF 横向比较", "资金流与行情背离", "已补齐", "科技横向框架-“背离记录数”；背离图"],
        ],
        columns=["framework", "requirement", "status", "location_or_note"],
    )

    return {
        "huijin_daily": huijin_daily,
        "huijin_window": huijin_window,
        "huijin_contribution": contribution,
        "huijin_streak_anomaly": streak_anomaly,
        "tech_framework_daily": tech_framework_daily,
        "tech_framework_summary": tech_framework_summary,
        "framework_checklist": checklist,
    }


def generate_markdown(pdf_df, price_summary, chart_paths, huijin_daily, ths_snapshot, framework_tables, estimated_flow_tables=None):
    cutoff = price_summary["end_date"].max()
    huijin_total = huijin_daily["net_flow_100m"].sum()
    huijin_worst = huijin_daily.loc[huijin_daily["net_flow_100m"].idxmin()]
    tech_group = (
        pdf_df[pdf_df["tech_group"].isin(["宽基科技", "半导体与电子", "AI算力通信软件", "机器人与自动化"])]
        .groupby("tech_group", as_index=False)["net_flow_100m"]
        .sum()
        .sort_values("net_flow_100m")
    )
    semi_total = tech_group.loc[tech_group["tech_group"].eq("半导体与电子"), "net_flow_100m"].sum()
    wide_tech_total = tech_group.loc[tech_group["tech_group"].eq("宽基科技"), "net_flow_100m"].sum()
    divergence_ratio = (pdf_df[(pdf_df["avg_return_pct"] > 0) & (pdf_df["net_flow_100m"] < 0)].shape[0] / len(pdf_df) * 100)
    latest_snapshot_date = ""
    if not ths_snapshot.empty and "查询日期" in ths_snapshot.columns:
        latest_snapshot_date = str(ths_snapshot["查询日期"].iloc[0])

    top_price = price_summary.sort_values("return_60d_pct", ascending=False).iloc[0]
    low_price = price_summary.sort_values("return_60d_pct").iloc[0]
    huijin_window = framework_tables["huijin_window"]
    huijin_contribution = framework_tables["huijin_contribution"]
    huijin_streak = framework_tables["huijin_streak_anomaly"]
    huijin_detail_daily = framework_tables["huijin_daily"]
    tech_framework_daily = framework_tables["tech_framework_daily"]
    tech_framework_summary = framework_tables["tech_framework_summary"]
    checklist = framework_tables["framework_checklist"]
    estimated_flow_tables = estimated_flow_tables or {}
    estimated_window = estimated_flow_tables.get("estimated_flow_window", pd.DataFrame())
    estimated_top = estimated_flow_tables.get("estimated_flow_top_etf", pd.DataFrame())
    five_day_flow = huijin_window.loc[huijin_window["window_days"].eq(5), "cumulative_net_flow_100m"].iloc[0]
    top_contrib = huijin_contribution.iloc[0]
    worst_tech = tech_framework_summary.dropna(subset=["cumulative_net_flow_100m"]).sort_values("cumulative_net_flow_100m").iloc[0]
    least_bad_tech = tech_framework_summary.dropna(subset=["cumulative_net_flow_100m"]).sort_values("cumulative_net_flow_100m", ascending=False).iloc[0]

    def md_table(df, floatfmt=".2f"):
        out = df.copy()
        for col in out.columns:
            if pd.api.types.is_datetime64_any_dtype(out[col]):
                out[col] = out[col].dt.strftime("%Y-%m-%d")
        out = rename_for_output(out)
        out = out.where(pd.notna(out), "")
        return out.to_markdown(index=False, floatfmt=floatfmt)

    lines = [
        "# ETF 资金流复盘：汇金跟踪、科技 ETF 与文章观点核验",
        "",
        f"数据截至：{cutoff}；生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "## 口径说明",
        "",
        "- 资金流口径优先采用一级市场净申购/赎回。但 AkShare 公开函数与当前可访问接口未能提供同花顺 ETF 资金模块的历史日度“增减金额”字段。",
        "- 本文资金流表中的“增减金额”来自用户提供 PDF 中的同花顺 ETF 资金模块截图，作为文章观点核验样本；行情序列来自腾讯 fqkline，净值快照来自 AkShare 同花顺 ETF 接口。",
        "- “汇金相关可见跟踪池”不等于汇金本人买入，只表示截图中与汇金/宽基观察有关的 ETF 同类合计资金流。",
        f"- AkShare 同花顺净值快照日期：{latest_snapshot_date or '未取到'}。",
        "",
        "## 核心结论",
        "",
        f"1. 8月4日至8月10日，截图可见的汇金/宽基跟踪池合计净流出 {abs(huijin_total):.1f} 亿元，最大单日流出出现在 {pd.Timestamp(huijin_worst['date']).strftime('%Y-%m-%d')}，单日流出 {abs(huijin_worst['net_flow_100m']):.1f} 亿元。",
        f"2. 科技类中，半导体与电子合计净流出 {abs(semi_total):.1f} 亿元，宽基科技合计净流出 {abs(wide_tech_total):.1f} 亿元；截图没有可见的机器人/自动化资金流记录，因此该组不做强结论。",
        f"3. PDF 的核心判断可以被核验：{divergence_ratio:.0f}% 的可见记录属于“同类平均上涨但资金净流出”，说明这几天更像上涨过程中的赎回/止盈，而不是资金追涨。",
        f"4. 四只重点 ETF 近 60 个交易日价格表现分化：{top_price['name']} 区间涨跌幅 {top_price['return_60d_pct']:.1f}%，{low_price['name']} 为 {low_price['return_60d_pct']:.1f}%。价格强弱不能直接替代净申赎资金流。",
        "",
        "## 汇金 ETF 日度复盘",
        "",
        "对应你提示词里的第一组框架，我补成以下 6 项：",
        "",
        "### 1. 每日合计净流入/流出",
        "",
        md_table(huijin_detail_daily[["date", "net_flow_100m", "cum_net_flow_100m", "flow_strength_pct", "avg_return_pct", "market_flow_relation"]]),
        "",
        "### 2. 5/10/20/60 日累计净流入",
        "",
        md_table(huijin_window),
        "",
        f"说明：当前同花顺资金流只来自 PDF 可见的 5 个交易日，因此 5 日累计可严格计算为 {five_day_flow:.1f} 亿元；10/20/60 日不做外推。",
        "",
        "### 3. 各 ETF/同类对总流量的贡献",
        "",
        md_table(huijin_contribution[["category", "observations", "cumulative_net_flow_100m", "outflow_contribution_pct", "avg_flow_strength_pct"]].head(12)),
        "",
        f"最大贡献项是 {top_contrib['category']}，累计净流出 {top_contrib['cumulative_net_flow_100m']:.1f} 亿元，占可见池总流出约 {top_contrib['outflow_contribution_pct']:.1f}%。",
        "",
        "### 4. 连续流入/流出天数及异常大额日期",
        "",
        md_table(huijin_streak, floatfmt=""),
        "",
        "### 5. 净流入占期初规模比例",
        "",
        "由于截图给的是同类总市值而非逐只 ETF 期初规模，这里采用 `增减金额 / 同类总市值` 作为资金流强度近似。该指标已放在上方日度表和贡献表的“资金流强度(%)”/“平均资金流强度(%)”。",
        "",
        "### 6. 资金流与指数涨跌关系",
        "",
        "从“资金流与涨跌关系”看，可见样本主要是“上涨赎回/止盈”，不是追涨申购。8月7日出现下跌赎回，偏风险收缩；8月10日上涨但仍净流出，说明赎回压力尚未消失。",
        "",
        f"![汇金相关可见跟踪池资金流]({Path(chart_paths['huijin_daily_cum']).name})",
        "",
        "可见样本连续 5 个交易日均为净流出。8月6日至8月7日，中证1000ETF分别流出 88.6 亿元和 85.7 亿元，是阶段性异常大额项目；8月10日流出收窄，但仍未转正。",
        "",
        "### 7. 10/20/60 日补充估算",
        "",
        "为补足 10/20/60 日，我新增了上交所 ETF 基金份额锚点估算口径：`估算净流入/流出 = 交易所基金份额变化 × 最新单位净值`。该口径不是同花顺原始资金模块字段，也暂不覆盖深市 ETF 历史份额，但比成交额或二级市场资金流更接近一级申赎。",
        "",
        md_table(estimated_window[estimated_window["estimated_group"].eq("汇金/宽基")][["window_days", "estimated_group", "estimated_net_flow_100m", "start_estimated_mktcap_100m", "flow_strength_pct", "etf_count", "note"]]) if not estimated_window.empty else "未能获取上交所份额锚点估算数据。",
        "",
        "## 汇金 ETF 资金流热力图",
        "",
        f"![资金流热力图]({Path(chart_paths['flow_heatmap']).name})",
        "",
        "热力图显示流出压力从 8月4日的创业板、沪深300、半导体扩散到 8月6日至8月7日的中证1000/中证500，再到8月10日的中证1000、中证500、沪深300。它更像一轮宽基与科技 ETF 的同步赎回，而不是单一赛道事件。",
        "",
        "## 科技 ETF 横向比较",
        "",
        "对应你提示词里的第二组框架，我补成以下 5 项：",
        "",
        "### 1. 四个科技大类的日度与累计资金流",
        "",
        md_table(tech_framework_daily[["date", "tech_group", "net_flow_100m", "cum_net_flow_100m", "flow_strength_pct", "avg_return_pct", "note"]]),
        "",
        "### 2. 哪个赛道吸金、哪个持续失血",
        "",
        md_table(tech_framework_summary[["tech_group", "cumulative_net_flow_100m", "flow_direction", "flow_strength_pct", "note"]]),
        "",
        f"可见样本里没有吸金赛道；流出最重的是 {worst_tech['tech_group']}（{worst_tech['cumulative_net_flow_100m']:.1f} 亿元），相对最轻的是 {least_bad_tech['tech_group']}（{least_bad_tech['cumulative_net_flow_100m']:.1f} 亿元）。机器人与自动化未出现在截图中，不能判断。",
        "",
        "### 3. 流入/流出是否集中在少数龙头 ETF",
        "",
        md_table(tech_framework_summary[["tech_group", "top_category", "top_category_share_pct", "divergence_count"]]),
        "",
        "### 4. 资金流强度",
        "",
        "资金流强度 = 累计净流入/流出 ÷ 截图可见总市值。该指标在上方科技汇总表的“资金流强度(%)”中列出；负数越大，说明相对规模的赎回压力越强。",
        "",
        "### 5. 资金流与行情背离",
        "",
        "背离定义为“平均涨幅 > 0 且增减金额 < 0”。半导体与电子、宽基科技、AI算力通信软件均有背离记录；这也是 PDF 观点核验的核心证据。",
        "",
        "### 6. 科技四大类 10/20/60 日补充估算",
        "",
        md_table(estimated_window[estimated_window["estimated_group"].isin(["宽基科技", "半导体与电子", "AI算力通信软件", "机器人与自动化"])][["window_days", "estimated_group", "estimated_net_flow_100m", "start_estimated_mktcap_100m", "flow_strength_pct", "etf_count", "note"]]) if not estimated_window.empty else "未能获取上交所份额锚点估算数据。",
        "",
        "### 7. 10/20/60 日流出集中的 ETF",
        "",
        md_table(estimated_top[["window_days", "estimated_group", "symbol", "name", "estimated_net_flow_100m"]].head(40)) if not estimated_top.empty else "未能获取上交所份额锚点估算数据。",
        "",
        f"![科技四大类累计资金流]({Path(chart_paths['tech_group_cum']).name})",
        "",
        "半导体与电子的流出集中在 8月4日至8月5日，且同时伴随高涨幅；宽基科技的流出贯穿 8月4日至8月7日。AI算力/通信只有通信设备ETF一条可见记录，机器人与自动化在 PDF 截图中没有出现，不能外推。",
        "",
        "## 资金流与行情背离",
        "",
        f"![背离图]({Path(chart_paths['flow_return_divergence']).name})",
        "",
        "右下象限是“上涨但赎回”。科创半导体、半导体设备、科创50、芯片、通信设备多次落在该象限，支持 PDF 所展示的短期现象：行情上涨并未同步带来净申购，反而出现较强赎回。",
        "",
        "## 四只重点 ETF 行情表现",
        "",
        f"![四只重点ETF近60日表现]({Path(chart_paths['target_etf_60d_return']).name})",
        "",
        md_table(price_summary, floatfmt=".2f"),
        "",
        "## 文章观点核验",
        "",
        "| 假设 | 核验结论 | 证据 |",
        "|---|---|---|",
        "| 8月4日至8月10日 ETF 同类资金明显流出 | 支持 | PDF 可见记录全部为负值，汇金/宽基可见跟踪池合计为负 |",
        "| 科技 ETF 上涨时仍遭赎回 | 支持 | 半导体、芯片、科创50、通信设备多条记录为正涨幅、负增减金额 |",
        "| 资金流出等于汇金卖出 | 不支持 | 截图是同类 ETF 整体申赎/规模变化，不是持有人交易披露 |",
        "| 可用 AkShare 直接复刻同花顺资金模块历史日度流 | 暂不支持 | AkShare 当前可用同花顺 ETF 接口只返回净值/涨跌/申赎状态，不返回资金模块历史增减金额 |",
        "",
        "## 分析框架核对表",
        "",
        md_table(checklist, floatfmt=""),
        "",
        "## 数据源",
        "",
        "- AkShare 本地包 1.18.49：同花顺 ETF 净值快照接口 `fund_etf_spot_ths`。",
        "- 腾讯行情接口：`https://web.ifzq.gtimg.cn/appstock/app/fqkline/get`。",
        "- 用户提供 PDF：`D:/ETF模板.pdf`，渲染后人工读取截图中的同花顺资金模块数值。",
    ]
    md_path = OUT / "ETF资金流复盘.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return md_path


def main():
    price_parts = [get_tencent_kline(target) for target in TARGETS]
    price_df = pd.concat(price_parts, ignore_index=True)
    pdf_df = build_pdf_flow_df()
    ths_snapshot = get_ths_snapshot()
    target_codes = [t["code"] for t in TARGETS]
    target_snapshot = ths_snapshot[ths_snapshot["基金代码"].astype(str).isin(target_codes)].copy() if not ths_snapshot.empty else pd.DataFrame()
    price_summary = summarize_prices(price_df)
    chart_paths, huijin_daily = make_charts(pdf_df, price_df)
    framework_tables = build_framework_tables(pdf_df)
    estimated_flow_tables = build_estimated_flow_windows()

    tech_group_daily = (
        pdf_df.groupby(["date", "tech_group"], as_index=False)
        .agg(net_flow_100m=("net_flow_100m", "sum"), avg_return_pct=("avg_return_pct", "mean"), total_mktcap_100m=("total_mktcap_100m", "sum"))
        .sort_values(["date", "tech_group"])
    )
    category_summary = (
        pdf_df.groupby(["category", "tech_group", "huijin_visible_pool"], as_index=False)
        .agg(
            observations=("date", "count"),
            cumulative_net_flow_100m=("net_flow_100m", "sum"),
            avg_return_pct=("avg_return_pct", "mean"),
            avg_flow_strength_pct=("flow_strength_pct", "mean"),
        )
        .sort_values("cumulative_net_flow_100m")
    )

    classification = pd.DataFrame(
        [
            {"category": c, "tech_group": classify_category(c), "huijin_visible_pool": is_huijin_visible(c)}
            for c in sorted(pdf_df["category"].unique())
        ]
    )

    files = {
        "price_daily_csv": WORK / "target_price_60d.csv",
        "price_summary_csv": WORK / "target_price_summary.csv",
        "pdf_flow_csv": WORK / "pdf_flow_raw.csv",
        "huijin_daily_csv": WORK / "huijin_daily.csv",
        "tech_group_daily_csv": WORK / "tech_group_daily.csv",
        "category_summary_csv": WORK / "category_summary.csv",
        "classification_csv": WORK / "etf_classification.csv",
        "ths_snapshot_csv": WORK / "ths_target_snapshot.csv",
        "huijin_framework_daily_csv": WORK / "huijin_framework_daily.csv",
        "huijin_framework_window_csv": WORK / "huijin_framework_window.csv",
        "huijin_framework_contribution_csv": WORK / "huijin_framework_contribution.csv",
        "huijin_framework_streak_anomaly_csv": WORK / "huijin_framework_streak_anomaly.csv",
        "tech_framework_daily_csv": WORK / "tech_framework_daily.csv",
        "tech_framework_summary_csv": WORK / "tech_framework_summary.csv",
        "framework_checklist_csv": WORK / "framework_checklist.csv",
        "estimated_flow_universe_csv": WORK / "estimated_flow_universe.csv",
        "estimated_flow_daily_csv": WORK / "estimated_flow_daily.csv",
        "estimated_flow_window_csv": WORK / "estimated_flow_window.csv",
        "estimated_flow_top_etf_csv": WORK / "estimated_flow_top_etf.csv",
        "manifest_json": WORK / "manifest.json",
    }
    write_output_csv(price_df, files["price_daily_csv"])
    write_output_csv(price_summary, files["price_summary_csv"])
    write_output_csv(pdf_df, files["pdf_flow_csv"])
    write_output_csv(huijin_daily, files["huijin_daily_csv"])
    write_output_csv(tech_group_daily, files["tech_group_daily_csv"])
    write_output_csv(category_summary, files["category_summary_csv"])
    write_output_csv(classification, files["classification_csv"])
    write_output_csv(target_snapshot, files["ths_snapshot_csv"])
    write_output_csv(framework_tables["huijin_daily"], files["huijin_framework_daily_csv"])
    write_output_csv(framework_tables["huijin_window"], files["huijin_framework_window_csv"])
    write_output_csv(framework_tables["huijin_contribution"], files["huijin_framework_contribution_csv"])
    write_output_csv(framework_tables["huijin_streak_anomaly"], files["huijin_framework_streak_anomaly_csv"])
    write_output_csv(framework_tables["tech_framework_daily"], files["tech_framework_daily_csv"])
    write_output_csv(framework_tables["tech_framework_summary"], files["tech_framework_summary_csv"])
    write_output_csv(framework_tables["framework_checklist"], files["framework_checklist_csv"])
    for key in ["estimated_flow_universe", "estimated_flow_daily", "estimated_flow_window", "estimated_flow_top_etf"]:
        write_output_csv(estimated_flow_tables.get(key, pd.DataFrame()), files[f"{key}_csv"])
    md_path = generate_markdown(pdf_df, price_summary, chart_paths, huijin_daily, target_snapshot, framework_tables, estimated_flow_tables)

    manifest = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "cutoff": str(price_summary["end_date"].max()),
        "source_notes": [
            "Tencent fqkline for target ETF prices.",
            "AkShare fund_etf_spot_ths for THS ETF NAV snapshot.",
            "PDF screenshots for THS ETF funding-module flow observations.",
        ],
        "files": {k: str(v) for k, v in files.items()},
        "charts": chart_paths,
        "markdown": str(md_path),
    }
    files["manifest_json"].write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
