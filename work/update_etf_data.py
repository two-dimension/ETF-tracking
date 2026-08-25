from __future__ import annotations

import argparse
import io
import json
import random
import sys
import time
import warnings
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

import akshare as ak
import numpy as np
import pandas as pd
import requests


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "etf_pools.json"
DATA_DIR = ROOT / "data"
WORK_DIR = ROOT / "work"
REPORT_DIR = ROOT / "outputs" / "实时更新"
SHARES_PATH = DATA_DIR / "etf_shares_daily.csv"
FLOW_PATH = DATA_DIR / "etf_daily_flow.csv"

GROUP_ORDER = ["汇金ETF固定名单", "宽基科技", "半导体与电子", "AI算力、通信、软件", "机器人与自动化"]
WINDOWS = (5, 10, 20, 60)


def log(message: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def retry(call: Callable[[], pd.DataFrame], label: str, attempts: int = 3) -> pd.DataFrame:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return call()
        except Exception as exc:  # Network-facing functions fail in several ways.
            last_error = exc
            if attempt < attempts:
                time.sleep(attempt * 1.2)
    raise RuntimeError(f"{label} failed after {attempts} attempts: {last_error}") from last_error


def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def normalize_code(series: pd.Series) -> pd.Series:
    return series.astype(str).str.extract(r"(\d{1,6})", expand=False).str.zfill(6)


def direct_szse_history(start_day: date, end_day: date) -> pd.DataFrame:
    url = "https://www.szse.cn/api/report/ShowReport"
    headers = {
        "Host": "www.szse.cn",
        "Referer": "https://www.szse.cn/market/fund/volume/etf/index.html",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/132 Safari/537.36",
    }
    params = {
        "SHOWTYPE": "xlsx",
        "CATALOGID": "scsj_fund_jjgm",
        "TABKEY": "tab1",
        "txtStart": start_day.strftime("%Y-%m-%d"),
        "txtEnd": end_day.strftime("%Y-%m-%d"),
        "jjlb": "ETF",
        "random": str(random.random()),
    }
    response = requests.get(url, params=params, headers=headers, timeout=20)
    response.raise_for_status()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        frame = pd.read_excel(io.BytesIO(response.content), engine="openpyxl")
    frame = frame.dropna(how="all").rename(columns={"基金规模(份)": "基金份额"})
    required = ["日期", "基金代码", "基金简称", "基金份额"]
    if frame.empty or not set(required).issubset(frame.columns):
        return pd.DataFrame(columns=required)
    return frame[required]


def fetch_szse_history_chunk(start_day: date, end_day: date) -> pd.DataFrame:
    start_text = start_day.strftime("%Y%m%d")
    end_text = end_day.strftime("%Y%m%d")
    if hasattr(ak, "fund_scale_daily_szse"):
        try:
            frame = retry(
                lambda: ak.fund_scale_daily_szse(start_date=start_text, end_date=end_text, symbol="ETF"),
                "AkShare fund_scale_daily_szse",
            )
        except RuntimeError as exc:
            log(f"AkShare深交所历史接口失败，改用交易所公开接口: {exc}")
            frame = retry(lambda: direct_szse_history(start_day, end_day), "SZSE direct history")
    else:
        log("当前AkShare没有fund_scale_daily_szse，改用交易所公开接口")
        frame = retry(lambda: direct_szse_history(start_day, end_day), "SZSE direct history")
    if frame.empty:
        return pd.DataFrame(columns=["日期", "基金代码", "基金简称", "基金份额", "交易所"])
    frame = frame.rename(columns={"日期": "日期", "基金代码": "基金代码", "基金简称": "基金简称", "基金份额": "基金份额"})
    frame["日期"] = pd.to_datetime(frame["日期"], errors="coerce").dt.date
    frame["基金代码"] = normalize_code(frame["基金代码"])
    frame["基金份额"] = pd.to_numeric(frame["基金份额"], errors="coerce")
    frame["交易所"] = "深交所"
    return frame.dropna(subset=["日期", "基金代码", "基金份额"])


def fetch_szse_history(start_day: date, end_day: date) -> pd.DataFrame:
    parts: list[pd.DataFrame] = []
    chunk_start = start_day
    while chunk_start <= end_day:
        chunk_end = min(chunk_start + timedelta(days=170), end_day)
        part = fetch_szse_history_chunk(chunk_start, chunk_end)
        if not part.empty:
            parts.append(part)
        chunk_start = chunk_end + timedelta(days=1)
    if not parts:
        return pd.DataFrame(columns=["日期", "基金代码", "基金简称", "基金份额", "交易所"])
    return pd.concat(parts, ignore_index=True)


def fetch_sse_day(day: date) -> pd.DataFrame:
    day_text = day.strftime("%Y%m%d")
    try:
        frame = ak.fund_etf_scale_sse(date=day_text)
    except Exception:
        return pd.DataFrame(columns=["日期", "基金代码", "基金简称", "基金份额", "交易所"])
    required = ["基金代码", "基金简称", "统计日期", "基金份额"]
    if frame.empty or not set(required).issubset(frame.columns):
        return pd.DataFrame(columns=["日期", "基金代码", "基金简称", "基金份额", "交易所"])
    frame = frame[required].rename(columns={"统计日期": "日期"})
    frame["日期"] = pd.to_datetime(frame["日期"], errors="coerce").dt.date
    frame["基金代码"] = normalize_code(frame["基金代码"])
    frame["基金份额"] = pd.to_numeric(frame["基金份额"], errors="coerce")
    frame["交易所"] = "上交所"
    return frame.dropna(subset=["日期", "基金代码", "基金份额"])


def business_days(start_day: date, end_day: date) -> list[date]:
    return [item.date() for item in pd.bdate_range(start_day, end_day)]


def latest_common_day(today: date) -> tuple[date, pd.DataFrame, pd.DataFrame]:
    probe_start = today - timedelta(days=20)
    szse_probe = fetch_szse_history(probe_start, today)
    szse_dates = set(szse_probe["日期"].dropna())
    for candidate in reversed(business_days(probe_start, today)):
        if candidate not in szse_dates:
            continue
        sse = fetch_sse_day(candidate)
        if not sse.empty:
            szse = szse_probe[szse_probe["日期"] == candidate].copy()
            if len(sse) >= 100 and len(szse) >= 100:
                return candidate, sse, szse
    raise RuntimeError("未能找到沪深两市同时发布ETF份额的最近交易日")


def fetch_sse_history(start_day: date, end_day: date, cached_latest: pd.DataFrame, latest_day: date) -> pd.DataFrame:
    parts: list[pd.DataFrame] = []
    for index, day in enumerate(business_days(start_day, end_day), start=1):
        frame = cached_latest.copy() if day == latest_day else fetch_sse_day(day)
        if not frame.empty:
            parts.append(frame)
        if index % 15 == 0:
            log(f"上交所份额历史: 已检查 {index} 个工作日")
    if not parts:
        return pd.DataFrame(columns=["日期", "基金代码", "基金简称", "基金份额", "交易所"])
    return pd.concat(parts, ignore_index=True)


def merge_share_history(new_data: pd.DataFrame) -> pd.DataFrame:
    if SHARES_PATH.exists():
        old = pd.read_csv(SHARES_PATH, dtype={"基金代码": str}, parse_dates=["日期"])
        old["日期"] = old["日期"].dt.date
        combined = pd.concat([old, new_data], ignore_index=True)
    else:
        combined = new_data.copy()
    combined["基金代码"] = normalize_code(combined["基金代码"])
    combined["基金份额"] = pd.to_numeric(combined["基金份额"], errors="coerce")
    combined = combined.dropna(subset=["日期", "基金代码", "基金份额"])
    combined = combined.drop_duplicates(["日期", "基金代码"], keep="last")
    combined = combined.sort_values(["日期", "基金代码"]).reset_index(drop=True)
    combined.to_csv(SHARES_PATH, index=False, encoding="utf-8-sig")
    return combined


def fetch_nav_snapshot(report_day: date) -> pd.DataFrame:
    try:
        frame = retry(lambda: ak.fund_etf_spot_ths(), "AkShare fund_etf_spot_ths")
        out = frame[["基金代码", "基金名称", "最新-交易日", "最新-单位净值"]].rename(
            columns={"基金名称": "净值基金名称", "最新-交易日": "净值日期", "最新-单位净值": "最新单位净值"}
        )
    except RuntimeError:
        frame = retry(lambda: ak.fund_etf_fund_daily_em(), "AkShare fund_etf_fund_daily_em")
        nav_columns = [column for column in frame.columns if str(column).endswith("-单位净值")]
        if not nav_columns:
            raise RuntimeError("ETF净值快照缺少单位净值列")
        nav_column = sorted(nav_columns, reverse=True)[0]
        out = frame[["基金代码", "基金简称", nav_column]].rename(
            columns={"基金简称": "净值基金名称", nav_column: "最新单位净值"}
        )
        out["净值日期"] = nav_column.split("-")[0]
    out["基金代码"] = normalize_code(out["基金代码"])
    out["净值日期"] = pd.to_datetime(out["净值日期"], errors="coerce").dt.date
    out["最新单位净值"] = pd.to_numeric(out["最新单位净值"], errors="coerce")
    out = out.dropna(subset=["基金代码", "最新单位净值"]).drop_duplicates("基金代码", keep="first")
    lagged = out["净值日期"].dropna().max()
    if lagged and lagged < report_day:
        log(f"提示: 净值快照日期 {lagged} 早于份额截止日 {report_day}")
    return out


def fetch_eastmoney_name_snapshot() -> pd.DataFrame:
    frame = retry(lambda: ak.fund_etf_spot_em(), "AkShare fund_etf_spot_em")
    required = {"代码", "名称"}
    if not required.issubset(frame.columns):
        raise RuntimeError("东方财富ETF行情快照缺少代码或名称列")
    out = frame[["代码", "名称"]].rename(columns={"代码": "基金代码", "名称": "东财基金名称"})
    out["基金代码"] = normalize_code(out["基金代码"])
    out["东财基金名称"] = out["东财基金名称"].astype("string").str.strip()
    out = out.dropna(subset=["基金代码", "东财基金名称"])
    out = out[out["东财基金名称"].ne("")].drop_duplicates("基金代码", keep="first")
    return out


def classify_technology(name: str, config: dict) -> tuple[str | None, str | None]:
    groups = {item["name"]: item["keywords"] for item in config["technology_groups"]}
    upper_name = str(name).upper()
    for group_name in config["classification_priority"]:
        for keyword in groups[group_name]:
            if str(keyword).upper() in upper_name:
                return group_name, str(keyword)
    return None, None


def fetch_price_history(code: str, start_day: date, end_day: date) -> pd.DataFrame:
    prefix = "sh" if code.startswith(("5", "6")) else "sz"
    symbol = f"{prefix}{code}"
    try:
        frame = retry(
            lambda: ak.stock_zh_a_hist_tx(
                symbol=symbol,
                start_date=start_day.strftime("%Y%m%d"),
                end_date=end_day.strftime("%Y%m%d"),
                adjust="qfq",
                timeout=15,
            ),
            f"Tencent price {code}",
            attempts=2,
        )
        frame = frame.rename(columns={"date": "日期", "close": "收盘价"})
    except RuntimeError:
        frame = retry(lambda: ak.fund_etf_hist_sina(symbol=symbol), f"Sina price {code}", attempts=2)
        frame = frame.rename(columns={"date": "日期", "close": "收盘价"})
        frame["日期"] = pd.to_datetime(frame["日期"], errors="coerce").dt.date
        frame = frame[(frame["日期"] >= start_day) & (frame["日期"] <= end_day)]
    frame["日期"] = pd.to_datetime(frame["日期"], errors="coerce").dt.date
    frame["收盘价"] = pd.to_numeric(frame["收盘价"], errors="coerce")
    frame = frame.dropna(subset=["日期", "收盘价"]).sort_values("日期")
    frame["涨跌幅(%)"] = frame["收盘价"].pct_change() * 100
    return frame[["日期", "收盘价", "涨跌幅(%)"]]


def relationship(flow: float, return_pct: float | None) -> str:
    if pd.isna(return_pct):
        return "行情缺失"
    if flow >= 0 and return_pct < 0:
        return "逆势承接"
    if flow >= 0 and return_pct >= 0:
        return "追涨流入"
    if flow < 0 and return_pct >= 0:
        return "上涨赎回"
    return "下跌赎回"


def consecutive_run(values: pd.Series) -> tuple[int, str]:
    signs = np.sign(values.fillna(0).to_numpy())
    if not len(signs) or signs[-1] == 0:
        return 0, "持平"
    last = signs[-1]
    length = 0
    for sign in signs[::-1]:
        if sign != last:
            break
        length += 1
    return length, "连续流入" if last > 0 else "连续流出"


def create_outputs(
    shares: pd.DataFrame, nav: pd.DataFrame, eastmoney_names: pd.DataFrame, config: dict, report_day: date
) -> dict:
    shares = shares[shares["日期"] <= report_day].copy()
    shares = shares.merge(nav[["基金代码", "净值基金名称", "最新单位净值", "净值日期"]], on="基金代码", how="left")
    shares = shares.merge(eastmoney_names, on="基金代码", how="left")
    shares["基金名称"] = shares["东财基金名称"].fillna(shares["净值基金名称"]).fillna(shares["基金简称"])
    shares["前一交易日基金份额"] = shares.groupby("基金代码")["基金份额"].shift(1)
    shares["份额变动"] = shares["基金份额"] - shares["前一交易日基金份额"]
    shares["日度净流入/流出(亿元)"] = shares["份额变动"] * shares["最新单位净值"] / 100_000_000
    shares["估算规模(亿元)"] = shares["基金份额"] * shares["最新单位净值"] / 100_000_000
    shares["数据截止日"] = report_day
    shares.to_csv(FLOW_PATH, index=False, encoding="utf-8-sig")

    latest_names = shares.sort_values("日期").drop_duplicates("基金代码", keep="last")[["基金代码", "基金简称"]]
    huijin = pd.DataFrame(config["huijin"]).rename(columns={"series": "系列", "code": "基金代码", "name": "指定名称"})
    huijin = huijin.merge(latest_names, on="基金代码", how="left")
    huijin["数据状态"] = np.where(huijin["基金简称"].notna(), "已覆盖", "缺失")
    huijin["基金简称"] = huijin["指定名称"]
    huijin = huijin[["系列", "基金代码", "基金简称", "数据状态"]]
    huijin.to_csv(WORK_DIR / "huijin_pool.csv", index=False, encoding="utf-8-sig")

    relevant = shares[shares["日度净流入/流出(亿元)"].notna()].copy()
    huijin_codes = set(huijin["基金代码"])
    classifications = relevant["基金简称"].map(lambda item: classify_technology(item, config))
    relevant["科技分类"] = classifications.map(lambda item: item[0])
    relevant["命中关键词"] = classifications.map(lambda item: item[1])
    relevant["汇金标记"] = relevant["基金代码"].isin(huijin_codes)

    tech_pool = relevant[relevant["科技分类"].notna()].sort_values("日期").drop_duplicates("基金代码", keep="last")
    tech_pool = tech_pool[["科技分类", "命中关键词", "基金代码", "基金名称", "交易所", "最新单位净值", "估算规模(亿元)"]]
    tech_pool = tech_pool.sort_values(["科技分类", "估算规模(亿元)"], ascending=[True, False])
    tech_pool.to_csv(WORK_DIR / "tech_pool.csv", index=False, encoding="utf-8-sig")

    group_frames: list[pd.DataFrame] = []
    huijin_daily = relevant[relevant["汇金标记"]].groupby("日期", as_index=False).agg(
        **{"日度净流入/流出(亿元)": ("日度净流入/流出(亿元)", "sum"), "估算规模(亿元)": ("估算规模(亿元)", "sum")}
    )
    huijin_daily["资金流分组"] = "汇金ETF固定名单"
    group_frames.append(huijin_daily)
    for group_name in [item["name"] for item in config["technology_groups"]]:
        daily = relevant[relevant["科技分类"] == group_name].groupby("日期", as_index=False).agg(
            **{"日度净流入/流出(亿元)": ("日度净流入/流出(亿元)", "sum"), "估算规模(亿元)": ("估算规模(亿元)", "sum")}
        )
        daily["资金流分组"] = group_name
        group_frames.append(daily)
    all_daily = pd.concat(group_frames, ignore_index=True)

    leaders: dict[str, str] = {"汇金ETF固定名单": "510300"}
    for group_name in [item["name"] for item in config["technology_groups"]]:
        candidates = tech_pool[tech_pool["科技分类"] == group_name]
        if not candidates.empty:
            leaders[group_name] = str(candidates.iloc[0]["基金代码"])
    price_start = min(all_daily["日期"]) - timedelta(days=10)
    price_frames = []
    for group_name, code in leaders.items():
        try:
            price = fetch_price_history(code, price_start, report_day)
            price["资金流分组"] = group_name
            price["行情代表ETF"] = code
            price_frames.append(price)
        except RuntimeError as exc:
            log(f"行情代表ETF {code} 获取失败: {exc}")
    price_data = pd.concat(price_frames, ignore_index=True) if price_frames else pd.DataFrame(
        columns=["日期", "收盘价", "涨跌幅(%)", "资金流分组", "行情代表ETF"]
    )
    all_daily = all_daily.merge(price_data, on=["日期", "资金流分组"], how="left")
    all_daily = all_daily.sort_values(["资金流分组", "日期"])
    all_daily["累计净流入/流出(亿元)"] = all_daily.groupby("资金流分组")["日度净流入/流出(亿元)"].cumsum()
    all_daily["资金流与行情关系"] = [
        relationship(flow, ret) for flow, ret in zip(all_daily["日度净流入/流出(亿元)"], all_daily["涨跌幅(%)"])
    ]

    summary_rows = []
    dates_by_group: dict[str, list[date]] = {}
    for group_name in GROUP_ORDER:
        group = all_daily[all_daily["资金流分组"] == group_name].sort_values("日期")
        dates = list(group["日期"].drop_duplicates())
        dates_by_group[group_name] = dates
        row: dict[str, object] = {"资金流分组": group_name}
        for window in WINDOWS:
            selected = group.tail(window)
            start_scale = float(selected.iloc[0]["估算规模(亿元)"]) if not selected.empty else np.nan
            total_flow = float(selected["日度净流入/流出(亿元)"].sum()) if not selected.empty else np.nan
            row[f"{window}日累计净流入/流出(亿元)"] = total_flow
            row[f"{window}日资金流强度(%)"] = total_flow / start_scale * 100 if start_scale else np.nan
        row["可用交易日数"] = len(dates)
        row["行情代表ETF"] = leaders.get(group_name, "")
        summary_rows.append(row)
    window_summary = pd.DataFrame(summary_rows)

    huijin_dates = dates_by_group["汇金ETF固定名单"][-60:]
    huijin_detail = relevant[relevant["汇金标记"] & relevant["日期"].isin(huijin_dates)].copy()
    contribution = huijin_detail.groupby("基金代码", as_index=False).agg(
        **{"60日累计净流入/流出(亿元)": ("日度净流入/流出(亿元)", "sum"), "期初估算规模(亿元)": ("估算规模(亿元)", "first")}
    )
    huijin_names = huijin[["基金代码", "基金简称"]].rename(columns={"基金简称": "指定基金名称"})
    contribution = contribution.merge(huijin_names, on="基金代码", how="left")
    contribution = contribution.rename(columns={"指定基金名称": "基金简称"})
    total_huijin = contribution["60日累计净流入/流出(亿元)"].sum()
    contribution["对汇金总流量贡献率(%)"] = np.where(
        total_huijin != 0, contribution["60日累计净流入/流出(亿元)"] / total_huijin * 100, np.nan
    )
    contribution["60日资金流强度(%)"] = contribution["60日累计净流入/流出(亿元)"] / contribution["期初估算规模(亿元)"] * 100
    contribution = contribution.sort_values("60日累计净流入/流出(亿元)", ascending=False)

    huijin_daily_final = all_daily[all_daily["资金流分组"] == "汇金ETF固定名单"].tail(60).copy()
    huijin_daily_final["累计净流入/流出(亿元)"] = huijin_daily_final["日度净流入/流出(亿元)"].cumsum()
    run_length, run_type = consecutive_run(huijin_daily_final["日度净流入/流出(亿元)"])
    threshold = huijin_daily_final["日度净流入/流出(亿元)"].abs().mean() + 2 * huijin_daily_final["日度净流入/流出(亿元)"].std(ddof=0)
    anomalies = huijin_daily_final[huijin_daily_final["日度净流入/流出(亿元)"].abs() >= threshold].copy()
    if anomalies.empty:
        anomalies = huijin_daily_final.reindex(huijin_daily_final["日度净流入/流出(亿元)"].abs().nlargest(5).index)
    anomalies = anomalies[["日期", "日度净流入/流出(亿元)", "涨跌幅(%)", "资金流与行情关系"]].copy()
    anomalies["异常判定阈值(亿元)"] = threshold

    latest_20 = huijin_daily_final.tail(20).copy()
    heat = relevant[relevant["汇金标记"] & relevant["日期"].isin(latest_20["日期"])].pivot_table(
        index=["基金代码", "基金简称"], columns="日期", values="日度净流入/流出(亿元)", aggfunc="sum"
    ).reset_index()
    heat = heat.merge(huijin_names, on="基金代码", how="left")
    heat["基金简称"] = heat["指定基金名称"].fillna(heat["基金简称"])
    heat = heat.drop(columns=["指定基金名称"])
    heat.columns = [column.strftime("%Y-%m-%d") if isinstance(column, date) else column for column in heat.columns]

    tech_daily = (
        all_daily[all_daily["资金流分组"] != "汇金ETF固定名单"]
        .groupby("资金流分组", group_keys=False)
        .tail(60)
        .copy()
    )
    tech_daily["累计净流入/流出(亿元)"] = tech_daily.groupby("资金流分组")["日度净流入/流出(亿元)"].cumsum()
    tech_focus = relevant[relevant["科技分类"].notna() & relevant["日期"].isin(dates_by_group["宽基科技"][-60:])]
    tech_leaders = tech_focus.groupby(["科技分类", "基金代码"], as_index=False).agg(
        **{"60日累计净流入/流出(亿元)": ("日度净流入/流出(亿元)", "sum"), "最新估算规模(亿元)": ("估算规模(亿元)", "last")}
    )
    tech_names = tech_pool[["科技分类", "命中关键词", "基金代码", "基金名称"]].drop_duplicates(
        ["科技分类", "基金代码"], keep="first"
    )
    tech_leaders = tech_leaders.merge(tech_names, on=["科技分类", "基金代码"], how="left")
    tech_leaders = tech_leaders[
        ["科技分类", "命中关键词", "基金代码", "基金名称", "60日累计净流入/流出(亿元)", "最新估算规模(亿元)"]
    ]
    totals = tech_leaders.groupby("科技分类")["60日累计净流入/流出(亿元)"].transform("sum")
    tech_leaders["赛道流量贡献率(%)"] = np.where(totals != 0, tech_leaders["60日累计净流入/流出(亿元)"] / totals * 100, np.nan)
    tech_leaders = tech_leaders.sort_values(["科技分类", "60日累计净流入/流出(亿元)"], ascending=[True, False])

    positive_flow = tech_leaders.assign(
        正流入金额=lambda frame: frame["60日累计净流入/流出(亿元)"].clip(lower=0)
    )
    concentration_rows = []
    for group_name in [item["name"] for item in config["technology_groups"]]:
        group = positive_flow[positive_flow["科技分类"] == group_name].sort_values("正流入金额", ascending=False)
        positive_total = float(group["正流入金额"].sum())
        concentration_rows.append(
            {
                "资金流分组": group_name,
                "ETF数量": int(len(group)),
                "Top1正流入集中度(%)": float(group.head(1)["正流入金额"].sum()) / positive_total * 100 if positive_total else np.nan,
                "Top3正流入集中度(%)": float(group.head(3)["正流入金额"].sum()) / positive_total * 100 if positive_total else np.nan,
                "60日净流入第一ETF": str(group.iloc[0]["基金代码"]) if not group.empty else "",
            }
        )
    concentration = pd.DataFrame(concentration_rows)

    performance_rows = []
    for group_name in [item["name"] for item in config["technology_groups"]]:
        group = tech_daily[tech_daily["资金流分组"] == group_name].dropna(subset=["收盘价"]).sort_values("日期")
        return_60 = (float(group.iloc[-1]["收盘价"]) / float(group.iloc[0]["收盘价"]) - 1) * 100 if len(group) >= 2 else np.nan
        performance_rows.append({"资金流分组": group_name, "代表ETF60日涨跌幅(%)": return_60})
    performance = pd.DataFrame(performance_rows)

    tech_summary = window_summary[window_summary["资金流分组"] != "汇金ETF固定名单"].copy()
    tech_summary = tech_summary.merge(concentration, on="资金流分组", how="left")
    tech_summary = tech_summary.merge(performance, on="资金流分组", how="left")
    tech_summary["60日资金流与行情关系"] = [
        relationship(flow, return_pct)
        for flow, return_pct in zip(
            tech_summary["60日累计净流入/流出(亿元)"], tech_summary["代表ETF60日涨跌幅(%)"]
        )
    ]

    tech_list = tech_pool.merge(
        tech_leaders[["科技分类", "基金代码", "60日累计净流入/流出(亿元)", "赛道流量贡献率(%)"]],
        on=["科技分类", "基金代码"],
        how="left",
    )
    tech_list = tech_list[
        [
            "科技分类",
            "命中关键词",
            "基金代码",
            "基金名称",
            "交易所",
            "最新单位净值",
            "估算规模(亿元)",
            "60日累计净流入/流出(亿元)",
            "赛道流量贡献率(%)",
        ]
    ]
    group_rank = {item["name"]: index for index, item in enumerate(config["technology_groups"])}
    tech_list["_分类顺序"] = tech_list["科技分类"].map(group_rank)
    tech_list = tech_list.sort_values(["_分类顺序", "估算规模(亿元)"], ascending=[True, False]).drop(columns="_分类顺序")

    output_map = {
        "huijin_daily.csv": huijin_daily_final,
        "huijin_window.csv": window_summary[window_summary["资金流分组"] == "汇金ETF固定名单"],
        "huijin_contribution.csv": contribution,
        "huijin_anomalies.csv": anomalies,
        "huijin_heatmap.csv": heat,
        "tech_daily.csv": tech_daily,
        "tech_summary.csv": tech_summary,
        "tech_list.csv": tech_list,
        "window_summary.csv": window_summary,
    }
    for filename, frame in output_map.items():
        frame.to_csv(WORK_DIR / filename, index=False, encoding="utf-8-sig")

    report_outputs = {
        "汇金ETF日度资金流.csv": huijin_daily_final,
        "汇金ETF窗口汇总.csv": window_summary[window_summary["资金流分组"] == "汇金ETF固定名单"],
        "汇金ETF贡献明细.csv": contribution,
        "汇金ETF连续与异常.csv": anomalies,
        "科技ETF日度与累计资金流.csv": tech_daily,
        "科技四大类窗口汇总.csv": tech_summary,
        "科技ETF分类名单.csv": tech_list,
        "5-10-20-60日资金流汇总.csv": window_summary,
    }
    for filename, frame in report_outputs.items():
        frame.to_csv(REPORT_DIR / filename, index=False, encoding="utf-8-sig")

    metadata = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "report_date": report_day.isoformat(),
        "akshare_version": ak.__version__,
        "share_history_start": min(shares["日期"]).isoformat(),
        "share_history_end": max(shares["日期"]).isoformat(),
        "share_rows": int(len(shares)),
        "huijin_count": int(len(huijin)),
        "tech_count": int(len(tech_pool)),
        "nav_latest_date": max(nav["净值日期"].dropna()).isoformat() if nav["净值日期"].notna().any() else None,
        "calculation": "日度净流入/流出=(当日基金份额-上一交易日基金份额)×最新单位净值÷100000000",
        "source_notes": [
            "上交所ETF份额: AkShare fund_etf_scale_sse",
            "深交所ETF份额: AkShare fund_scale_daily_szse；接口缺失或失败时使用深交所公开ShowReport接口",
            "ETF最新单位净值: AkShare fund_etf_spot_ths，失败时使用fund_etf_fund_daily_em",
            "ETF基金名称: AkShare fund_etf_spot_em（东方财富实时行情名称）；缺失时回退至净值名称和交易所简称",
            "行情代表ETF: 腾讯前复权日线stock_zh_a_hist_tx，失败时使用新浪fund_etf_hist_sina",
        ],
    }
    (WORK_DIR / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    (REPORT_DIR / "更新状态.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return metadata


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="增量更新沪深ETF份额并重算ETF日度资金流")
    parser.add_argument("--bootstrap-calendar-days", type=int, default=135, help="首次运行回填的自然日数")
    parser.add_argument("--full-refresh", action="store_true", help="忽略本地缓存并完整重拉")
    parser.add_argument("--as-of", help="仅用于复现的日期上限，格式YYYY-MM-DD；默认今天")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    if args.full_refresh and SHARES_PATH.exists():
        SHARES_PATH.unlink()
    today = date.fromisoformat(args.as_of) if args.as_of else date.today()
    config = load_config()
    log(f"AkShare {ak.__version__}; 探测 {today} 之前沪深两市共同最新发布日")
    report_day, latest_sse, latest_szse = latest_common_day(today)
    log(f"共同最新发布日: {report_day}; 上交所 {len(latest_sse)} 只, 深交所 {len(latest_szse)} 只")

    if SHARES_PATH.exists():
        cached = pd.read_csv(SHARES_PATH, usecols=["日期"], parse_dates=["日期"])
        last_day = cached["日期"].max().date()
        fetch_start = last_day - timedelta(days=5)
        log(f"增量更新: 本地截止 {last_day}, 从 {fetch_start} 重拉")
    else:
        fetch_start = report_day - timedelta(days=args.bootstrap_calendar_days)
        log(f"首次回填: {fetch_start} 至 {report_day}")

    sse = fetch_sse_history(fetch_start, report_day, latest_sse, report_day)
    szse = fetch_szse_history(fetch_start, report_day)
    if sse.empty or szse.empty:
        raise RuntimeError(f"份额数据不完整: 上交所 {len(sse)} 行, 深交所 {len(szse)} 行")
    shares = merge_share_history(pd.concat([sse, szse], ignore_index=True))
    common_dates = sorted(set(shares[shares["交易所"] == "上交所"]["日期"]) & set(shares[shares["交易所"] == "深交所"]["日期"]))
    if not common_dates or common_dates[-1] != report_day:
        raise RuntimeError("合并后沪深共同最新日校验失败")
    if len(common_dates) < 61:
        raise RuntimeError(f"只有 {len(common_dates)} 个共同交易日，不足以计算60日资金流")
    log(f"份额历史就绪: {common_dates[0]} 至 {common_dates[-1]}, 共同交易日 {len(common_dates)} 个")

    nav = fetch_nav_snapshot(report_day)
    eastmoney_names = fetch_eastmoney_name_snapshot()
    log(f"东方财富ETF名称映射: {len(eastmoney_names)} 只")
    metadata = create_outputs(shares, nav, eastmoney_names, config, report_day)
    log(f"资金流重算完成: {metadata['share_rows']} 条份额记录, {metadata['tech_count']} 只科技ETF")
    log(f"正式结果已写入: {REPORT_DIR}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        log(f"更新失败: {exc}")
        raise
