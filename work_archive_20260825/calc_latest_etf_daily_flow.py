import io
import random
import warnings
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

try:
    import akshare as ak
except Exception as exc:
    raise SystemExit(f"AkShare import failed: {exc}")


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)

TARGET_CODES = ["159915", "510300", "513310", "588000"]


def norm_code(series):
    return series.astype(str).str.extract(r"(\d{6})", expand=False).str.zfill(6)


def get_sse_scale(date_str):
    df = ak.fund_etf_scale_sse(date=date_str)
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.copy()
    df["基金代码"] = norm_code(df["基金代码"])
    df["基金份额"] = pd.to_numeric(df["基金份额"], errors="coerce")
    df["统计日期"] = pd.to_datetime(df["统计日期"], errors="coerce")
    return df


def fund_scale_daily_szse_fallback(start_date, end_date, symbol="ETF"):
    columns = ["日期", "基金代码", "基金简称", "基金份额"]
    symbol_map = {
        "ETF": {
            "jjlb": "ETF",
            "referer": "https://www.szse.cn/market/fund/volume/etf/index.html",
        },
        "LOF": {
            "jjlb": "LOF",
            "referer": "https://www.szse.cn/market/fund/volume/lof/index.html",
        },
        "REITS": {
            "jjlb": "不动产基金",
            "referer": "https://www.szse.cn/market/fund/volume/reits/index.html",
        },
    }
    if symbol not in symbol_map:
        raise ValueError("symbol 应为 {'ETF', 'LOF', 'REITS'}")
    start = datetime.strptime(start_date, "%Y%m%d")
    end = datetime.strptime(end_date, "%Y%m%d")
    url = "https://www.szse.cn/api/report/ShowReport"
    headers = {
        "Host": "www.szse.cn",
        "Referer": symbol_map[symbol]["referer"],
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36",
    }
    params = {
        "SHOWTYPE": "xlsx",
        "CATALOGID": "scsj_fund_jjgm",
        "TABKEY": "tab1",
        "txtStart": start.strftime("%Y-%m-%d"),
        "txtEnd": end.strftime("%Y-%m-%d"),
        "jjlb": symbol_map[symbol]["jjlb"],
        "random": str(random.random()),
    }
    response = requests.get(url, params=params, headers=headers, timeout=20)
    response.raise_for_status()
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        temp_df = pd.read_excel(io.BytesIO(response.content), engine="openpyxl")
    temp_df = temp_df.dropna(how="all")
    if temp_df.empty:
        return pd.DataFrame(columns=columns)
    temp_df.rename(columns={"基金规模(份)": "基金份额"}, inplace=True)
    if "基金代码" in temp_df.columns:
        code_series = pd.to_numeric(temp_df["基金代码"], errors="coerce")
        temp_df = temp_df[code_series.notna()].copy()
        temp_df["基金代码"] = code_series[code_series.notna()].astype(int).astype(str).str.zfill(6)
    if "日期" in temp_df.columns:
        temp_df["日期"] = pd.to_datetime(temp_df["日期"], errors="coerce")
        temp_df = temp_df[temp_df["日期"].notna()]
    if "基金份额" in temp_df.columns:
        temp_df["基金份额"] = temp_df["基金份额"].astype(str).str.replace(",", "", regex=False)
        temp_df["基金份额"] = pd.to_numeric(temp_df["基金份额"], errors="coerce")
    for col in columns:
        if col not in temp_df.columns:
            temp_df[col] = pd.NA
    return temp_df[columns]


def get_szse_daily_scale(start_date, end_date):
    if hasattr(ak, "fund_scale_daily_szse"):
        df = ak.fund_scale_daily_szse(start_date=start_date, end_date=end_date, symbol="ETF")
    else:
        df = fund_scale_daily_szse_fallback(start_date=start_date, end_date=end_date, symbol="ETF")
    if df is None or df.empty:
        return pd.DataFrame(columns=["日期", "基金代码", "基金简称", "基金份额"])
    df = df.copy()
    df["日期"] = pd.to_datetime(df["日期"], errors="coerce")
    df["基金代码"] = norm_code(df["基金代码"])
    df["基金份额"] = pd.to_numeric(df["基金份额"], errors="coerce")
    return df.dropna(subset=["日期", "基金代码"])


def latest_two_sse_scale_days():
    frames = []
    for offset in range(0, 20):
        date_str = (datetime.now() - timedelta(days=offset)).strftime("%Y%m%d")
        try:
            df = get_sse_scale(date_str)
        except Exception:
            continue
        if df.empty:
            continue
        stat_date = df["统计日期"].dropna().max()
        if any(item[0] == stat_date for item in frames):
            continue
        frames.append((stat_date, date_str, df))
        if len(frames) >= 2:
            break
    if len(frames) < 2:
        raise RuntimeError("未能通过 AkShare 获取上交所最近两个交易日 ETF 份额")
    frames = sorted(frames, key=lambda x: x[0], reverse=True)
    return frames[0], frames[1]


def latest_two_szse_scale_days():
    end = datetime.now()
    start = end - timedelta(days=20)
    df = get_szse_daily_scale(start.strftime("%Y%m%d"), end.strftime("%Y%m%d"))
    if df.empty:
        raise RuntimeError("未能通过 AkShare/深交所接口获取深交所最近 ETF 份额日频数据")
    dates = sorted(df["日期"].dropna().unique(), reverse=True)
    if len(dates) < 2:
        raise RuntimeError("深交所 ETF 份额日频数据不足两个交易日")
    latest_date = pd.Timestamp(dates[0])
    prev_date = pd.Timestamp(dates[1])
    latest = df[df["日期"].eq(latest_date)].copy()
    prev = df[df["日期"].eq(prev_date)].copy()
    return (latest_date, latest_date.strftime("%Y%m%d"), latest), (prev_date, prev_date.strftime("%Y%m%d"), prev)


def ths_nav_snapshot():
    df = ak.fund_etf_spot_ths()
    df = df.copy()
    df["基金代码"] = norm_code(df["基金代码"])
    keep = [
        "基金代码",
        "基金名称",
        "最新-交易日",
        "最新-单位净值",
        "增长率",
        "申购状态",
        "赎回状态",
    ]
    df = df[[c for c in keep if c in df.columns]]
    df["最新-单位净值"] = pd.to_numeric(df["最新-单位净值"], errors="coerce")
    if "增长率" in df.columns:
        df["增长率"] = pd.to_numeric(df["增长率"], errors="coerce")
    return df


def build_sse_daily_flow():
    (latest_date, latest_query, latest), (prev_date, prev_query, prev) = latest_two_sse_scale_days()
    nav = ths_nav_snapshot()

    latest = latest.rename(
        columns={
            "基金简称": "基金简称_交易所",
            "ETF类型": "ETF类型",
            "基金份额": "当日基金份额",
        }
    )
    prev = prev[["基金代码", "基金份额"]].rename(columns={"基金份额": "上一交易日基金份额"})
    flow = latest[["基金代码", "基金简称_交易所", "ETF类型", "统计日期", "当日基金份额"]].merge(
        prev, on="基金代码", how="left"
    )
    flow = flow.merge(nav, on="基金代码", how="left")
    flow["份额变化"] = flow["当日基金份额"] - flow["上一交易日基金份额"]
    flow["估算日度净流入/流出(亿元)"] = flow["份额变化"] * flow["最新-单位净值"] / 1e8
    flow["资金流方向"] = flow["估算日度净流入/流出(亿元)"].apply(
        lambda x: "净流入" if pd.notna(x) and x > 0 else ("净流出" if pd.notna(x) and x < 0 else "持平/缺数据")
    )
    flow["计算公式"] = "(当日基金份额-上一交易日基金份额)×最新单位净值/1e8"
    flow["口径说明"] = "AkShare上交所ETF份额+同花顺ETF最新单位净值估算；不是同花顺资金模块原始增减金额"
    flow["当日份额查询参数"] = latest_query
    flow["上一交易日份额查询参数"] = prev_query
    flow = flow.sort_values("估算日度净流入/流出(亿元)", ascending=False, na_position="last")
    return flow, latest_date, prev_date


def build_szse_daily_flow():
    (latest_date, latest_query, latest), (prev_date, prev_query, prev) = latest_two_szse_scale_days()
    nav = ths_nav_snapshot()

    latest = latest.rename(
        columns={
            "日期": "统计日期",
            "基金简称": "基金简称_交易所",
            "基金份额": "当日基金份额",
        }
    )
    latest["ETF类型"] = "深交所ETF"
    prev = prev[["基金代码", "基金份额"]].rename(columns={"基金份额": "上一交易日基金份额"})
    flow = latest[["基金代码", "基金简称_交易所", "ETF类型", "统计日期", "当日基金份额"]].merge(
        prev, on="基金代码", how="left"
    )
    flow = flow.merge(nav, on="基金代码", how="left")
    flow["份额变化"] = flow["当日基金份额"] - flow["上一交易日基金份额"]
    flow["估算日度净流入/流出(亿元)"] = flow["份额变化"] * flow["最新-单位净值"] / 1e8
    flow["资金流方向"] = flow["估算日度净流入/流出(亿元)"].apply(
        lambda x: "净流入" if pd.notna(x) and x > 0 else ("净流出" if pd.notna(x) and x < 0 else "持平/缺数据")
    )
    flow["计算公式"] = "(当日基金份额-上一交易日基金份额)×最新单位净值/1e8"
    flow["口径说明"] = "AkShare深交所ETF份额日频+同花顺ETF最新单位净值估算；不是同花顺资金模块原始增减金额"
    flow["当日份额查询参数"] = latest_query
    flow["上一交易日份额查询参数"] = prev_query
    flow = flow.sort_values("估算日度净流入/流出(亿元)", ascending=False, na_position="last")
    return flow, latest_date, prev_date


def build_target_flow(all_flow):
    return all_flow[all_flow["基金代码"].isin(TARGET_CODES)].copy()


def main():
    sse_flow, latest_date, prev_date = build_sse_daily_flow()
    szse_flow, sz_latest_date, sz_prev_date = build_szse_daily_flow()
    all_flow = pd.concat([sse_flow, szse_flow], ignore_index=True, sort=False)
    target_flow = build_target_flow(all_flow)

    sse_path = OUT / "akshare_latest_sse_etf_daily_flow.csv"
    szse_path = OUT / "akshare_latest_szse_etf_daily_flow.csv"
    all_path = OUT / "akshare_latest_all_etf_daily_flow.csv"
    target_path = OUT / "akshare_target_latest_daily_flow.csv"
    sse_flow.to_csv(sse_path, index=False, encoding="utf-8-sig")
    szse_flow.to_csv(szse_path, index=False, encoding="utf-8-sig")
    all_flow.to_csv(all_path, index=False, encoding="utf-8-sig")
    target_flow.to_csv(target_path, index=False, encoding="utf-8-sig")

    print(f"上交所ETF日度资金流: {sse_path}")
    print(f"深交所ETF日度资金流: {szse_path}")
    print(f"全市场ETF日度资金流: {all_path}")
    print(f"目标ETF日度资金流: {target_path}")
    print(f"上交所当日: {latest_date.date()} 上一交易日: {prev_date.date()}")
    print(f"深交所当日: {sz_latest_date.date()} 上一交易日: {sz_prev_date.date()}")
    print(target_flow[["基金代码", "基金名称", "基金简称_交易所", "当日基金份额", "上一交易日基金份额", "份额变化", "最新-单位净值", "估算日度净流入/流出(亿元)", "资金流方向", "口径说明"]].to_string(index=False))


if __name__ == "__main__":
    main()
