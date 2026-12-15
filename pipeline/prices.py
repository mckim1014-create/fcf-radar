"""일별 주가 (테마 레이더용).

한국: 공공데이터포털 '금융위원회_주식시세정보' (DATA_GO_KR_KEY) — 하루 한 번 호출로 전 종목 시세·시가총액
      ※ 이용조건 공공누리 4유형(상업적 이용 금지·변경 금지). 광고 사이트에 공개하려면 KRX 유료 데이터가 필요.
미국: yfinance (야후 파이낸스, 비공식) — 개인 용도로만.

저장 형식 (data/cache/prices/):
  kr/YYYYMMDD.json : {종목코드: [종가, 거래량, 시가총액(억원)]}
  us.json          : {티커: {"YYYY-MM-DD": [종가, 거래량]}}
"""
from __future__ import annotations

import json
import time
from datetime import date, timedelta
from pathlib import Path
from statistics import mean

import requests

KR_URL = "https://apis.data.go.kr/1160100/GetStockSecuritiesInfoService_V2/getStockPriceInfo_V2"
KEEP_DAYS = 140  # 거래일 기준 보관 (3개월 수익률 + 여유)


def _f(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


# ---------------- 한국 ----------------
def fetch_kr(key: str, cache: Path, lookback_days: int = 200, max_calls: int = 300) -> dict:
    """빠진 영업일만 받아온다. 반환: {'calls': n, 'latest': 'YYYYMMDD' or None}"""
    d_dir = cache / "kr"
    d_dir.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    calls = 0
    today = date.today()
    day = today - timedelta(days=1)
    stop = today - timedelta(days=lookback_days)
    while day >= stop and calls < max_calls:
        if day.weekday() < 5:
            path = d_dir / f"{day:%Y%m%d}.json"
            recent = (today - day).days <= 4      # 최근 며칠은 아직 안 올라왔을 수 있어 재시도
            if not path.exists() or (recent and path.stat().st_size < 10):
                rows, total, page = {}, None, 1
                while True:
                    r = s.get(KR_URL, params={
                        "serviceKey": key, "resultType": "json", "basDt": f"{day:%Y%m%d}",
                        "numOfRows": "4000", "pageNo": str(page),
                    }, timeout=60)
                    calls += 1
                    r.raise_for_status()
                    try:
                        body = r.json()["response"]["body"]
                    except (ValueError, KeyError):
                        raise RuntimeError(f"공공데이터포털 응답 이상: {r.text[:200]}")
                    total = int(body.get("totalCount") or 0)
                    items = (body.get("items") or {}).get("item") or []
                    if isinstance(items, dict):
                        items = [items]
                    for it in items:
                        if it.get("mrktCtg") not in ("KOSPI", "KOSDAQ"):
                            continue
                        code = str(it.get("srtnCd", "")).lstrip("A")[-6:]
                        close, vol, cap = _f(it.get("clpr")), _f(it.get("trqu")), _f(it.get("mrktTotAmt"))
                        if code and close:
                            rows[code] = [close, vol or 0, round((cap or 0) / 1e8, 1)]
                    if page * 4000 >= total or not items:
                        break
                    page += 1
                if rows or not recent:
                    path.write_text(json.dumps(rows))   # 휴장일은 빈 파일로 표시
                time.sleep(0.2)
        day -= timedelta(days=1)
    files = sorted(p.stem for p in d_dir.glob("*.json") if p.stat().st_size > 10)
    for old in files[:-KEEP_DAYS]:
        (d_dir / f"{old}.json").unlink(missing_ok=True)
    return {"calls": calls, "latest": files[-1] if files else None}


def load_kr(cache: Path) -> tuple[dict[str, list], str | None]:
    """{종목코드: [(날짜, 종가, 거래량, 시총), ...]} 날짜 오름차순"""
    d_dir = cache / "kr"
    series: dict[str, list] = {}
    files = sorted(d_dir.glob("*.json")) if d_dir.exists() else []
    latest = None
    for p in files:
        rows = json.loads(p.read_text() or "{}")
        if not rows:
            continue
        latest = p.stem
        for code, (c, v, cap) in rows.items():
            series.setdefault(code, []).append((p.stem, c, v, cap))
    return series, latest


# ---------------- 미국 ----------------
def fetch_us(tickers: list[str], cache: Path, batch: int = 200) -> dict:
    import yfinance as yf  # 필요할 때만

    cache.mkdir(parents=True, exist_ok=True)
    path = cache / "us.json"
    store: dict[str, dict] = json.loads(path.read_text()) if path.exists() else {}
    ok = fail = 0
    yt = {t: t.replace(".", "-") for t in tickers}           # BRK.B → BRK-B
    for i in range(0, len(tickers), batch):
        chunk = tickers[i : i + batch]
        fresh = all(t in store for t in chunk)
        try:
            df = yf.download([yt[t] for t in chunk], period="1mo" if fresh else "9mo", interval="1d",
                             group_by="ticker", auto_adjust=True, threads=True, progress=False)
        except Exception as e:  # noqa: BLE001
            print(f"  [US 주가] 묶음 {i // batch + 1} 실패: {e}")
            fail += len(chunk)
            time.sleep(5)
            continue
        for t in chunk:
            try:
                sub = df[yt[t]] if len(chunk) > 1 else df
                sub = sub.dropna(subset=["Close"])
            except Exception:  # noqa: BLE001
                fail += 1
                continue
            if sub.empty:
                fail += 1
                continue
            d = store.setdefault(t, {})
            for idx, row in sub.iterrows():
                d[idx.strftime("%Y-%m-%d")] = [round(float(row["Close"]), 4), float(row.get("Volume") or 0)]
            for k in sorted(d)[:-KEEP_DAYS]:
                del d[k]
            ok += 1
        time.sleep(1.5)
    path.write_text(json.dumps(store, separators=(",", ":")))
    latest = max((max(v) for v in store.values() if v), default=None)
    return {"ok": ok, "fail": fail, "latest": latest}


def load_us(cache: Path) -> tuple[dict[str, list], str | None]:
    path = cache / "us.json"
    if not path.exists():
        return {}, None
    store = json.loads(path.read_text())
    series, latest = {}, None
    for t, d in store.items():
        rows = [(k, v[0], v[1], None) for k, v in sorted(d.items())]
        if rows:
            series[t] = rows
            latest = max(latest or "", rows[-1][0])
    return series, latest


# ---------------- 지표 ----------------
def metrics(rows: list) -> dict | None:
    """rows: [(날짜, 종가, 거래량, 시총)] → 수익률·거래량 지표"""
    if len(rows) < 6:
        return None
    closes = [r[1] for r in rows]
    vols = [r[2] or 0 for r in rows]

    def ret(n):
        return round(closes[-1] / closes[-1 - n] - 1, 4) if len(closes) > n and closes[-1 - n] else None

    base = vols[-65:-5] if len(vols) > 10 else vols[:-5]
    vr = round(mean(vols[-5:]) / mean(base), 2) if base and mean(base) > 0 else None
    low = min(closes[-126:])
    return {
        "asof": rows[-1][0], "close": closes[-1],
        "r1d": ret(1), "r1w": ret(5), "r1m": ret(21), "r3m": ret(63),
        "vr": vr, "from_low": round(closes[-1] / low - 1, 4) if low else None,
        "cap": rows[-1][3],
    }
