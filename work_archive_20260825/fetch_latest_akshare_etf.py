from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

try:
    import akshare as ak
except Exception as exc:
    raise SystemExit(f"AkShare import failed: {exc}")


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
OUT = ROOT / "outputs"
WORK.mkdir(exist_ok=True)
OUT.mkdir(exist_ok=True)

TARGET_CODES = ["159915", "510300", "513310", "588000"]


def normalize_code(series):
    return series.astype(str).str.extract(r"(\d{6})", expand=False).str.zfill(6)


def latest_sse_scale():
    last_error = None
    for offset in range(0, 12):
        day = datetime.now() - timedelta(days=offset)
        date_str = day.strftime("%Y%m%d")
        try:
            df = ak.fund_etf_scale_sse(date=date_str)
        except Exception as exc:
            last_error = exc
            continue
        if df is not None and not df.empty:
            df = df.copy()
            df["数据查询日期"] = date_str
            return df
    raise RuntimeError(f"未能获取上交所 ETF 份额，最后错误: {last_error}")


def fetch_all():
    ths_spot = ak.fund_etf_spot_ths()
    ths_spot = ths_spot.copy()
    if "基金代码" in ths_spot.columns:
        ths_spot["基金代码"] = normalize_code(ths_spot["基金代码"])
    ths_spot["数据抓取时间"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    sse_scale = latest_sse_scale()
    if "基金代码" in sse_scale.columns:
        sse_scale["基金代码"] = normalize_code(sse_scale["基金代码"])

    szse_scale = ak.fund_etf_scale_szse()
    szse_scale = szse_scale.copy()
    if "基金代码" in szse_scale.columns:
        szse_scale["基金代码"] = normalize_code(szse_scale["基金代码"])
    szse_scale["数据抓取时间"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    target_ths = ths_spot[ths_spot.get("基金代码", pd.Series(dtype=str)).isin(TARGET_CODES)].copy()
    target_sse = sse_scale[sse_scale.get("基金代码", pd.Series(dtype=str)).isin(TARGET_CODES)].copy()
    target_szse = szse_scale[szse_scale.get("基金代码", pd.Series(dtype=str)).isin(TARGET_CODES)].copy()
    target_latest = pd.concat(
        [
            target_ths.assign(来源表="同花顺ETF快照"),
            target_sse.assign(来源表="上交所ETF份额"),
            target_szse.assign(来源表="深交所ETF份额"),
        ],
        ignore_index=True,
        sort=False,
    )

    files = {
        "akshare_ths_etf_spot_latest.csv": ths_spot,
        "akshare_sse_etf_scale_latest.csv": sse_scale,
        "akshare_szse_etf_scale_latest.csv": szse_scale,
        "akshare_target_etf_latest.csv": target_latest,
    }
    for name, df in files.items():
        df.to_csv(OUT / name, index=False, encoding="utf-8-sig")

    manifest = pd.DataFrame(
        [
            {
                "文件名": name,
                "行数": len(df),
                "列数": len(df.columns),
                "列名": "、".join(map(str, df.columns)),
            }
            for name, df in files.items()
        ]
    )
    manifest.to_csv(OUT / "akshare_latest_manifest.csv", index=False, encoding="utf-8-sig")

    print(manifest.to_string(index=False))


if __name__ == "__main__":
    fetch_all()
