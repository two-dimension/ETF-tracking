from pathlib import Path

import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
OUT = ROOT / "outputs"

TECH_GROUPS = ["宽基科技", "半导体与电子", "AI算力通信软件", "机器人与自动化"]
HUJIN_KEYWORDS = ["300", "500", "1000", "50ETF", "上证50", "科创50", "创业板", "A500", "A50"]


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


def classify_tech(name):
    text = str(name).upper()
    if any(k in text for k in ["半导体", "芯片", "电子", "集成电路", "半导体设备"]):
        return "半导体与电子"
    if any(k.upper() in text for k in ["人工智能", "AI", "算力", "云计算", "通信", "软件", "计算机", "数据"]):
        return "AI算力通信软件"
    if any(k in text for k in ["机器人", "自动化", "智能制造", "工业母机"]):
        return "机器人与自动化"
    if any(k in text for k in ["科创50", "科创100", "科创创业", "创业板", "双创", "科创板"]):
        return "宽基科技"
    return "其他"


def is_huijin_related(row):
    text = f"{row.get('基金名称', '')}{row.get('基金简称_交易所', '')}".upper()
    return any(k.upper() in text for k in HUJIN_KEYWORDS)


def normalize_flow():
    source = OUT / "akshare_latest_all_etf_daily_flow.csv"
    if not source.exists():
        raise FileNotFoundError(f"缺少 {source}，请先运行 calc_latest_etf_daily_flow.py")
    df = pd.read_csv(source)
    df["date"] = pd.to_datetime(df["统计日期"], errors="coerce")
    df["code"] = df["基金代码"].astype(str).str.zfill(6)
    df["symbol"] = df["code"].where(~df["code"].str.startswith("5"), df["code"] + ".SH")
    df.loc[~df["code"].str.startswith("5"), "symbol"] = df.loc[~df["code"].str.startswith("5"), "code"] + ".SZ"
    df["name"] = df["基金名称"].fillna(df["基金简称_交易所"])
    df["category"] = df["基金简称_交易所"].fillna(df["name"])
    df["net_flow_100m"] = pd.to_numeric(df["估算日度净流入/流出(亿元)"], errors="coerce")
    df["avg_return_pct"] = pd.to_numeric(df.get("增长率"), errors="coerce")
    df["latest_nav"] = pd.to_numeric(df.get("最新-单位净值"), errors="coerce")
    df["current_shares"] = pd.to_numeric(df.get("当日基金份额"), errors="coerce")
    df["previous_shares"] = pd.to_numeric(df.get("上一交易日基金份额"), errors="coerce")
    df["share_change"] = pd.to_numeric(df.get("份额变化"), errors="coerce")
    df["total_mktcap_100m"] = df["current_shares"] * df["latest_nav"] / 1e8
    df["tech_group"] = df["name"].apply(classify_tech)
    df["huijin_visible_pool"] = df.apply(is_huijin_related, axis=1)
    df["flow_strength_pct"] = df["net_flow_100m"] / df["total_mktcap_100m"] * 100
    df["source"] = "AkShare交易所ETF份额日频+同花顺ETF最新单位净值估算"
    return df


def write_csv(df, name):
    df.to_csv(WORK / name, index=False, encoding="utf-8-sig")


def build_tables(flow):
    raw_cols = [
        "date",
        "code",
        "symbol",
        "name",
        "category",
        "tech_group",
        "huijin_visible_pool",
        "current_shares",
        "previous_shares",
        "share_change",
        "latest_nav",
        "avg_return_pct",
        "total_mktcap_100m",
        "net_flow_100m",
        "flow_strength_pct",
        "source",
    ]
    write_csv(flow[raw_cols].sort_values(["date", "net_flow_100m"], ascending=[True, False]), "pdf_flow_raw.csv")

    huijin_rows = flow[flow["huijin_visible_pool"]].copy()
    huijin_daily = (
        huijin_rows.groupby("date", as_index=False)
        .agg(
            net_flow_100m=("net_flow_100m", "sum"),
            total_mktcap_100m=("total_mktcap_100m", "sum"),
            avg_return_pct=("avg_return_pct", "mean"),
            etf_count=("code", "nunique"),
        )
        .sort_values("date")
    )
    huijin_daily["cum_net_flow_100m"] = huijin_daily["net_flow_100m"].cumsum()
    huijin_daily["flow_strength_pct"] = huijin_daily["net_flow_100m"] / huijin_daily["total_mktcap_100m"] * 100
    huijin_daily["market_flow_relation"] = huijin_daily.apply(
        lambda r: "上涨申购/追涨" if r["avg_return_pct"] > 0 and r["net_flow_100m"] > 0 else (
            "上涨赎回/止盈" if r["avg_return_pct"] > 0 and r["net_flow_100m"] < 0 else (
                "下跌申购/逆势承接" if r["avg_return_pct"] < 0 and r["net_flow_100m"] > 0 else (
                    "下跌赎回/风险收缩" if r["avg_return_pct"] < 0 and r["net_flow_100m"] < 0 else "其他"
                )
            )
        ),
        axis=1,
    )
    write_csv(huijin_daily, "huijin_daily.csv")
    write_csv(huijin_daily, "huijin_framework_daily.csv")

    windows = []
    for window in [1, 5, 10, 20, 60]:
        available = len(huijin_daily)
        cumulative = huijin_daily.tail(min(window, available))["net_flow_100m"].sum() if available else None
        windows.append(
            {
                "window_days": window,
                "available_visible_days": available,
                "cumulative_net_flow_100m": cumulative if available >= 1 else None,
                "note": "最新日AkShare份额变化估算；当前仅有最新交易日/交易所最新日，窗口累计暂按可得日数计算",
            }
        )
    write_csv(pd.DataFrame(windows), "huijin_framework_window.csv")

    contribution = (
        huijin_rows.groupby(["category", "tech_group"], as_index=False)
        .agg(
            observations=("date", "count"),
            cumulative_net_flow_100m=("net_flow_100m", "sum"),
            avg_flow_strength_pct=("flow_strength_pct", "mean"),
        )
        .sort_values("cumulative_net_flow_100m")
    )
    total_outflow = contribution.loc[contribution["cumulative_net_flow_100m"] < 0, "cumulative_net_flow_100m"].sum()
    contribution["outflow_contribution_pct"] = contribution["cumulative_net_flow_100m"].apply(
        lambda x: x / total_outflow * 100 if x < 0 and total_outflow else 0
    )
    write_csv(contribution, "huijin_framework_contribution.csv")

    if huijin_daily.empty:
        streak = pd.DataFrame(columns=["metric", "value", "detail"])
    else:
        neg = huijin_daily["net_flow_100m"].lt(0).tolist()
        current = longest = 0
        for flag in neg:
            current = current + 1 if flag else 0
            longest = max(longest, current)
        worst = huijin_daily.loc[huijin_daily["net_flow_100m"].idxmin()]
        streak = pd.DataFrame(
            [
                {"metric": "连续净流出天数", "value": longest, "detail": "按可得交易所最新日统计"},
                {"metric": "最大单日净流出", "value": worst["net_flow_100m"], "detail": pd.Timestamp(worst["date"]).strftime("%Y-%m-%d")},
                {"metric": "异常大额日期", "value": pd.Timestamp(worst["date"]).strftime("%Y-%m-%d"), "detail": "当前仅按最小净流入/流出日标记"},
            ]
        )
    write_csv(streak, "huijin_framework_streak_anomaly.csv")

    tech = flow[flow["tech_group"].isin(TECH_GROUPS)].copy()
    tech_daily = (
        tech.groupby(["date", "tech_group"], as_index=False)
        .agg(
            net_flow_100m=("net_flow_100m", "sum"),
            avg_return_pct=("avg_return_pct", "mean"),
            total_mktcap_100m=("total_mktcap_100m", "sum"),
            etf_count=("code", "nunique"),
        )
        .sort_values(["date", "tech_group"])
    )
    tech_daily["cum_net_flow_100m"] = tech_daily.groupby("tech_group")["net_flow_100m"].cumsum()
    tech_daily["flow_strength_pct"] = tech_daily["net_flow_100m"] / tech_daily["total_mktcap_100m"] * 100
    write_csv(tech_daily, "tech_group_daily.csv")
    write_csv(tech_daily, "tech_framework_daily.csv")

    summary_rows = []
    for group in TECH_GROUPS:
        rows = tech[tech["tech_group"].eq(group)]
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
                }
            )
            continue
        grouped = rows.groupby("category", as_index=False)["net_flow_100m"].sum().sort_values("net_flow_100m")
        total = rows["net_flow_100m"].sum()
        top = grouped.iloc[0] if total < 0 else grouped.iloc[-1]
        summary_rows.append(
            {
                "tech_group": group,
                "cumulative_net_flow_100m": total,
                "flow_direction": "吸金" if total > 0 else "失血",
                "flow_strength_pct": total / rows["total_mktcap_100m"].sum() * 100 if rows["total_mktcap_100m"].sum() else None,
                "top_category": top["category"],
                "top_category_share_pct": abs(top["net_flow_100m"]) / abs(total) * 100 if total else None,
                "divergence_count": rows[(rows["avg_return_pct"] > 0) & (rows["net_flow_100m"] < 0)].shape[0],
            }
        )
    write_csv(pd.DataFrame(summary_rows), "tech_framework_summary.csv")

    category_summary = (
        flow.groupby(["category", "tech_group", "huijin_visible_pool"], as_index=False)
        .agg(
            observations=("date", "count"),
            cumulative_net_flow_100m=("net_flow_100m", "sum"),
            avg_return_pct=("avg_return_pct", "mean"),
            avg_flow_strength_pct=("flow_strength_pct", "mean"),
            total_mktcap_100m=("total_mktcap_100m", "sum"),
        )
        .sort_values("cumulative_net_flow_100m")
    )
    write_csv(category_summary, "category_summary.csv")
    write_csv(
        flow[["category", "tech_group", "huijin_visible_pool"]].drop_duplicates().sort_values("category"),
        "etf_classification.csv",
    )

    checklist = pd.DataFrame(
        [
            {"framework": "汇金 ETF 日度复盘", "requirement": "每日合计净流入/流出", "status": "已替换", "location_or_note": "使用AkShare交易所ETF份额变化估算"},
            {"framework": "汇金 ETF 日度复盘", "requirement": "各ETF对总流量贡献", "status": "已替换", "location_or_note": "汇金框架-贡献"},
            {"framework": "科技 ETF 横向比较", "requirement": "四大类日度与累计资金流", "status": "已替换", "location_or_note": "科技框架-日度累计"},
            {"framework": "数据源", "requirement": "PDF资金流数据", "status": "已剔除", "location_or_note": "PDF仅保留为文章参考，不进入资金流计算"},
        ]
    )
    write_csv(checklist, "framework_checklist.csv")


def make_charts(flow):
    configure_font()
    huijin = pd.read_csv(WORK / "huijin_daily.csv")
    huijin["date"] = pd.to_datetime(huijin["date"])

    fig, ax1 = plt.subplots(figsize=(8.5, 4.6))
    labels = huijin["date"].dt.strftime("%m-%d")
    ax1.bar(labels, huijin["net_flow_100m"], color=["#D65245" if x < 0 else "#2E8B57" for x in huijin["net_flow_100m"]])
    ax1.axhline(0, color="#333333", lw=0.8)
    ax1.set_ylabel("日度净流入/流出(亿元)")
    ax2 = ax1.twinx()
    ax2.plot(labels, huijin["cum_net_flow_100m"], color="#174A7E", marker="o")
    ax2.set_ylabel("累计净流入/流出(亿元)")
    ax1.set_title("AkShare份额变化口径：汇金/宽基相关ETF资金流")
    fig.tight_layout()
    fig.savefig(OUT / "huijin_daily_cum.png", dpi=180)
    plt.close(fig)

    top = flow.sort_values("net_flow_100m").head(30)
    pivot = top.pivot_table(index="category", columns=top["date"].dt.strftime("%m-%d"), values="net_flow_100m", aggfunc="sum").fillna(0)
    fig, ax = plt.subplots(figsize=(9.2, max(4.8, 0.28 * len(pivot))))
    im = ax.imshow(pivot.values, cmap="RdYlGn", aspect="auto", vmin=min(-10, pivot.values.min()), vmax=max(10, pivot.values.max()))
    ax.set_xticks(range(len(pivot.columns)), pivot.columns)
    ax.set_yticks(range(len(pivot.index)), pivot.index)
    ax.set_title("AkShare ETF资金流热力图：净流出Top样本")
    fig.colorbar(im, ax=ax, label="净流入/流出(亿元)")
    fig.tight_layout()
    fig.savefig(OUT / "flow_heatmap.png", dpi=180)
    plt.close(fig)

    tech_daily = pd.read_csv(WORK / "tech_framework_daily.csv")
    tech_daily["date"] = pd.to_datetime(tech_daily["date"])
    fig, ax = plt.subplots(figsize=(8.5, 4.8))
    for group, rows in tech_daily.groupby("tech_group"):
        rows = rows.sort_values("date")
        ax.plot(rows["date"].dt.strftime("%m-%d"), rows["cum_net_flow_100m"], marker="o", label=group)
    ax.axhline(0, color="#333333", lw=0.8)
    ax.set_title("科技四大类累计资金流：AkShare份额变化口径")
    ax.set_ylabel("累计净流入/流出(亿元)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "tech_group_cum.png", dpi=180)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8.5, 4.8))
    plot_df = flow.dropna(subset=["avg_return_pct", "net_flow_100m"]).copy()
    colors = plot_df["tech_group"].astype("category").cat.codes
    ax.scatter(plot_df["avg_return_pct"], plot_df["net_flow_100m"], c=colors, cmap="tab10", alpha=0.75, s=38)
    ax.axhline(0, color="#333333", lw=0.8)
    ax.axvline(0, color="#333333", lw=0.8)
    ax.set_xlabel("最新涨跌幅(%)")
    ax.set_ylabel("估算日度净流入/流出(亿元)")
    ax.set_title("资金流与行情背离：AkShare份额变化口径")
    for _, row in plot_df.nsmallest(8, "net_flow_100m").iterrows():
        ax.annotate(row["category"], (row["avg_return_pct"], row["net_flow_100m"]), fontsize=8, xytext=(4, 3), textcoords="offset points")
    fig.tight_layout()
    fig.savefig(OUT / "flow_return_divergence.png", dpi=180)
    plt.close(fig)


def main():
    flow = normalize_flow()
    build_tables(flow)
    make_charts(flow)
    print(f"replaced PDF-derived flow tables with {len(flow)} AkShare ETF daily flow rows")


if __name__ == "__main__":
    main()
