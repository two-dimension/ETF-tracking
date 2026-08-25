# -*- coding: utf-8 -*-
from pathlib import Path

import pandas as pd

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
OUT = ROOT / "outputs"
SOURCE = OUT / "akshare_60d_all_etf_daily_flow.csv"

HUJIN_POOL = [
    ("沪深300系列", "159919", "沪深300ETF嘉实"),
    ("沪深300系列", "510300", "沪深300ETF华泰柏瑞"),
    ("沪深300系列", "510310", "沪深300ETF易方达"),
    ("沪深300系列", "510330", "沪深300ETF华夏"),
    ("上证50系列", "510050", "上证50ETF华夏"),
    ("中证500系列", "159922", "中证500ETF嘉实"),
    ("中证500系列", "510500", "中证500ETF南方"),
    ("中证500系列", "512500", "中证500ETF华夏"),
    ("中证1000系列", "159629", "中证1000ETF富国"),
    ("中证1000系列", "159845", "中证1000ETF华夏"),
    ("中证1000系列", "512100", "中证1000ETF南方"),
    ("中证1000系列", "560010", "广发中证1000ETF"),
    ("创业板系列", "159952", "创业板ETF广发"),
    ("创业板系列", "159915", "创业板ETF易方达"),
]
HUJIN_CODES = {code for _, code, _ in HUJIN_POOL}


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


def window_summary(daily, windows=(5, 10, 20, 60)):
    rows = []
    dates = sorted(daily["日期"].dropna().unique())
    for window in windows:
        available = len(dates)
        if available >= window:
            selected_dates = dates[-window:]
            selected = daily[daily["日期"].isin(selected_dates)]
            cumulative = selected["净流入/流出(亿元)"].sum()
            start_scale = selected.sort_values("日期").groupby("日期")["估算规模(亿元)"].sum().iloc[0]
            strength = cumulative / start_scale * 100 if start_scale else None
            note = f"近{window}个交易日，按同花顺汇金ETF固定名单+AkShare份额变化估算"
        else:
            cumulative = None
            start_scale = None
            strength = None
            note = f"可用交易日不足{window}日"
        rows.append(
            {
                "窗口天数": window,
                "可用交易日数": available,
                "累计净流入/流出(亿元)": cumulative,
                "期初估算规模(亿元)": start_scale,
                "资金流强度(%)": strength,
                "说明": note,
            }
        )
    return pd.DataFrame(rows)


def streak_metrics(daily):
    ordered = daily.sort_values("日期")

    def current_streak(sign):
        count = 0
        for x in reversed(ordered["净流入/流出(亿元)"].tolist()):
            if (x > 0 and sign > 0) or (x < 0 and sign < 0):
                count += 1
            else:
                break
        return count

    mean = ordered["净流入/流出(亿元)"].mean()
    std = ordered["净流入/流出(亿元)"].std(ddof=0)
    low_threshold = mean - 2 * std
    high_threshold = mean + 2 * std
    anomalies = ordered[
        ordered["净流入/流出(亿元)"].le(low_threshold)
        | ordered["净流入/流出(亿元)"].ge(high_threshold)
    ]
    if anomalies.empty:
        anomalies = pd.concat(
            [
                ordered.nsmallest(1, "净流入/流出(亿元)"),
                ordered.nlargest(1, "净流入/流出(亿元)"),
            ]
        ).drop_duplicates()
    worst = ordered.loc[ordered["净流入/流出(亿元)"].idxmin()]
    best = ordered.loc[ordered["净流入/流出(亿元)"].idxmax()]
    return pd.DataFrame(
        [
            {"指标": "最新连续净流入天数", "数值": current_streak(1), "明细": "从最新交易日向前连续统计"},
            {"指标": "最新连续净流出天数", "数值": current_streak(-1), "明细": "从最新交易日向前连续统计"},
            {"指标": "最大单日净流入", "数值": best["净流入/流出(亿元)"], "明细": best["日期"]},
            {"指标": "最大单日净流出", "数值": worst["净流入/流出(亿元)"], "明细": worst["日期"]},
            {
                "指标": "异常大额日期",
                "数值": "; ".join(pd.to_datetime(anomalies["日期"]).dt.strftime("%Y-%m-%d")),
                "明细": "按均值±2倍标准差；若无则取最大流入/流出日",
            },
        ]
    )


def make_huijin_charts(huijin, daily):
    configure_font()
    dates = daily["日期"].astype(str).str[5:]

    fig, ax1 = plt.subplots(figsize=(9, 4.8))
    ax1.bar(dates, daily["净流入/流出(亿元)"], color=["#D65245" if x < 0 else "#2E8B57" for x in daily["净流入/流出(亿元)"]])
    ax1.axhline(0, color="#333333", lw=0.8)
    ax1.set_ylabel("日度净流入/流出(亿元)")
    ax1.tick_params(axis="x", labelrotation=75, labelsize=7)
    ax2 = ax1.twinx()
    ax2.plot(dates, daily["累计净流入/流出(亿元)"], color="#174A7E", lw=1.6)
    ax2.set_ylabel("累计净流入/流出(亿元)")
    ax1.set_title("同花顺汇金ETF固定名单：日度资金流与累计")
    fig.tight_layout()
    fig.savefig(OUT / "huijin_daily_cum.png", dpi=180)
    plt.close(fig)

    pivot = (
        huijin.pivot_table(
            index="ETF名称",
            columns=pd.to_datetime(huijin["日期"]).dt.strftime("%m-%d"),
            values="净流入/流出(亿元)",
            aggfunc="sum",
        )
        .fillna(0)
        .loc[:, pd.to_datetime(sorted(huijin["日期"].unique())[-20:]).strftime("%m-%d")]
    )
    fig, ax = plt.subplots(figsize=(10, max(4.8, 0.32 * len(pivot))))
    vmax = max(10, abs(pivot.values).max())
    im = ax.imshow(pivot.values, cmap="RdYlGn", aspect="auto", vmin=-vmax, vmax=vmax)
    ax.set_xticks(range(len(pivot.columns)), pivot.columns, rotation=65, ha="right", fontsize=7)
    ax.set_yticks(range(len(pivot.index)), pivot.index, fontsize=8)
    ax.set_title("同花顺汇金ETF固定名单：近20日资金流热力图")
    fig.colorbar(im, ax=ax, label="净流入/流出(亿元)")
    fig.tight_layout()
    fig.savefig(OUT / "flow_heatmap.png", dpi=180)
    plt.close(fig)


def main():
    df = pd.read_csv(SOURCE, encoding="utf-8-sig")
    df["基金代码"] = df["基金代码"].astype(str).str.zfill(6)
    df["日期"] = pd.to_datetime(df["日期"]).dt.strftime("%Y-%m-%d")

    pool = pd.DataFrame(HUJIN_POOL, columns=["汇金系列", "基金代码", "同花顺ETF名称"])
    pool["证券代码"] = pool["基金代码"].map(lambda x: f"{x}.SH" if x.startswith("5") else f"{x}.SZ")
    available = (
        df[df["基金代码"].isin(HUJIN_CODES)]
        .groupby("基金代码")
        .agg(可用交易日数=("日期", "nunique"), 最新数据日期=("日期", "max"))
        .reset_index()
    )
    pool = pool.merge(available, on="基金代码", how="left")
    pool["覆盖状态"] = pool["可用交易日数"].fillna(0).map(lambda x: "已覆盖" if x >= 60 else "缺数据")
    pool.to_csv(WORK / "huijin_fixed_pool.csv", index=False, encoding="utf-8-sig")

    huijin = df[df["基金代码"].isin(HUJIN_CODES)].copy()
    huijin = huijin.merge(pool[["基金代码", "汇金系列", "同花顺ETF名称"]], on="基金代码", how="left")
    huijin["是否纳入汇金跟踪池替代口径"] = True

    daily = (
        huijin.groupby("日期", as_index=False)
        .agg(
            **{
                "净流入/流出(亿元)": ("净流入/流出(亿元)", "sum"),
                "估算规模(亿元)": ("估算规模(亿元)", "sum"),
                "ETF数量": ("基金代码", "nunique"),
            }
        )
        .sort_values("日期")
    )
    daily["累计净流入/流出(亿元)"] = daily["净流入/流出(亿元)"].cumsum()
    daily["资金流强度(%)"] = daily["净流入/流出(亿元)"] / daily["估算规模(亿元)"] * 100
    returns = pd.read_csv(WORK / "target_price_60d.csv", encoding="utf-8-sig")
    returns["基金代码"] = returns["基金代码"].astype(str).str.zfill(6)
    ret_510300 = returns[returns["基金代码"].eq("510300")][["日期", "日涨跌幅"]].copy()
    ret_510300["代表ETF涨跌幅(%)"] = ret_510300["日涨跌幅"] * 100
    daily = daily.merge(ret_510300[["日期", "代表ETF涨跌幅(%)"]], on="日期", how="left")
    daily["资金流与行情关系"] = daily.apply(lambda r: flow_relation(r["代表ETF涨跌幅(%)"], r["净流入/流出(亿元)"]), axis=1)

    daily.to_csv(WORK / "huijin_daily.csv", index=False, encoding="utf-8-sig")
    daily.to_csv(WORK / "huijin_framework_daily.csv", index=False, encoding="utf-8-sig")
    window = window_summary(daily)
    window.to_csv(WORK / "huijin_framework_window.csv", index=False, encoding="utf-8-sig")
    streak_metrics(daily).to_csv(WORK / "huijin_framework_streak_anomaly.csv", index=False, encoding="utf-8-sig")

    contribution = (
        huijin.groupby(["汇金系列", "基金代码", "证券代码", "ETF名称"], as_index=False)
        .agg(
            观察次数=("日期", "count"),
            **{
                "累计净流入/流出(亿元)": ("净流入/流出(亿元)", "sum"),
                "期初估算规模(亿元)": ("估算规模(亿元)", "first"),
                "平均资金流强度(%)": ("资金流强度(%)", "mean"),
            },
        )
        .sort_values("累计净流入/流出(亿元)")
    )
    total_abs = contribution["累计净流入/流出(亿元)"].abs().sum()
    contribution["总流量贡献占比(%)"] = contribution["累计净流入/流出(亿元)"].abs() / total_abs * 100 if total_abs else 0
    contribution.to_csv(WORK / "huijin_framework_contribution.csv", index=False, encoding="utf-8-sig")

    estimated = pd.read_csv(WORK / "estimated_flow_window.csv", encoding="utf-8-sig")
    estimated = estimated[~estimated["估算分组"].eq("汇金/宽基")].copy()
    window["估算分组"] = "汇金ETF固定名单"
    pd.concat([window, estimated], ignore_index=True).to_csv(WORK / "estimated_flow_window.csv", index=False, encoding="utf-8-sig")

    category = pd.read_csv(WORK / "category_summary.csv", encoding="utf-8-sig")
    category.loc[:, "是否纳入汇金跟踪池替代口径"] = False
    mask = category["ETF分类"].isin(huijin["ETF分类"].unique())
    category.loc[mask, "是否纳入汇金跟踪池替代口径"] = True
    category.to_csv(WORK / "category_summary.csv", index=False, encoding="utf-8-sig")

    universe_path = WORK / "estimated_flow_universe.csv"
    if universe_path.exists():
        universe = pd.read_csv(universe_path, encoding="utf-8-sig")
        universe["基金代码"] = universe["基金代码"].astype(str).str.zfill(6)
        universe.loc[:, "是否纳入汇金跟踪池替代口径"] = universe["基金代码"].isin(HUJIN_CODES)
        universe.to_csv(universe_path, index=False, encoding="utf-8-sig")

    classification_path = WORK / "etf_classification.csv"
    if classification_path.exists():
        classification = pd.read_csv(classification_path, encoding="utf-8-sig")
        classification.loc[:, "是否纳入汇金跟踪池替代口径"] = False
        classification.loc[classification["ETF分类"].isin(huijin["ETF分类"].unique()), "是否纳入汇金跟踪池替代口径"] = True
        classification.to_csv(classification_path, index=False, encoding="utf-8-sig")

    checklist = pd.read_csv(WORK / "framework_checklist.csv", encoding="utf-8-sig")
    checklist["位置/说明"] = checklist["位置/说明"].replace(
        {
            "以代表ETF 510300 涨跌幅判断关系": "以同花顺固定名单汇总资金流+代表ETF 510300 涨跌幅判断关系",
        }
    )
    checklist.to_csv(WORK / "framework_checklist.csv", index=False, encoding="utf-8-sig")

    make_huijin_charts(huijin, daily)
    print(f"fixed huijin pool rows={len(huijin)}, etfs={huijin['基金代码'].nunique()}, dates={daily['日期'].nunique()}")


if __name__ == "__main__":
    main()
