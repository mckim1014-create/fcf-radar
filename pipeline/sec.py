"""미국 주식: SEC EDGAR companyfacts API (무료, 키 불필요).

- User-Agent에 이메일을 넣어야 한다 (SEC 정책). 예: "FCF Radar you@example.com"
- 초당 10회 이하로 호출한다.
"""
from __future__ import annotations

import json
import time
import zipfile
from datetime import date
from pathlib import Path

import requests

from .quarterly import Fact, facts_to_quarters, quarter_label

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
EXCHANGE_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
BULK_URL = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"

# 회사마다 쓰는 태그가 달라서 후보를 순서대로 시도하고, 기간별로 합친다.
TAGS = {
    "ocf": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsForCapitalImprovements",
    ],
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ],
    "op_income": ["OperatingIncomeLoss"],
}

SCALE = 1_000_000  # 달러 → 백만 달러


class SecClient:
    def __init__(self, user_agent: str, cache_dir: Path, max_age_hours: float = 20):
        if "@" not in user_agent:
            raise ValueError("SEC_USER_AGENT에 이메일을 포함하세요. 예: 'FCF Radar me@mail.com'")
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"})
        self.cache = cache_dir
        self.cache.mkdir(parents=True, exist_ok=True)
        self.max_age = max_age_hours * 3600
        self._last = 0.0

    def _get_json(self, url: str, cache_name: str) -> dict:
        path = self.cache / cache_name
        if path.exists() and time.time() - path.stat().st_mtime < self.max_age:
            return json.loads(path.read_text())
        wait = 0.15 - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        r = self.s.get(url, timeout=30)
        self._last = time.time()
        r.raise_for_status()
        path.write_text(r.text)
        return r.json()

    def ticker_map(self) -> dict[str, dict]:
        raw = self._get_json(TICKERS_URL, "company_tickers.json")
        return {v["ticker"].upper(): v for v in raw.values()}

    def listed(self, exchanges: tuple[str, ...] = ("Nasdaq", "NYSE")) -> dict[int, dict]:
        """거래소 상장 종목: CIK → {ticker, name, exchange} (한 회사에 티커가 여러 개면 첫 번째)"""
        raw = self._get_json(EXCHANGE_URL, "company_tickers_exchange.json")
        fields = raw["fields"]
        out: dict[int, dict] = {}
        for row in raw["data"]:
            r = dict(zip(fields, row))
            if r.get("exchange") in exchanges and r.get("ticker") and int(r["cik"]) not in out:
                out[int(r["cik"])] = {"ticker": r["ticker"].upper(), "name": r["name"], "exchange": r["exchange"]}
        return out

    def bulk(self, ciks: dict[int, dict], tmp_dir: Path, on_company) -> tuple[int, int]:
        """SEC 전체 기업 일괄 파일(companyfacts.zip, 약 1GB)을 한 번 받아서 필요한 회사만 파싱.

        종목마다 따로 부르는 것보다 훨씬 빠르고 SEC 호출 제한에도 안 걸린다.
        """
        tmp_dir.mkdir(parents=True, exist_ok=True)
        zpath = tmp_dir / "companyfacts.zip"
        print("  [SEC] 일괄 파일 다운로드 중…")
        with self.s.get(BULK_URL, stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(zpath, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
        print(f"  [SEC] {zpath.stat().st_size / 1e6:,.0f}MB 받음, 파싱 시작")
        ok = fail = 0
        with zipfile.ZipFile(zpath) as z:
            names = set(z.namelist())
            for cik, meta in ciks.items():
                member = f"CIK{cik:010d}.json"
                if member not in names:
                    continue
                try:
                    facts = json.loads(z.read(member))
                    c = parse_companyfacts(meta["ticker"], meta["name"], facts)
                except Exception as e:  # noqa: BLE001
                    fail += 1
                    if fail <= 5:
                        print(f"  [SEC] {meta['ticker']} 파싱 실패: {e}")
                    continue
                if c:
                    c["exchange"] = meta.get("exchange", "")
                    on_company(c)
                    ok += 1
        zpath.unlink(missing_ok=True)
        return ok, fail

    def sic_map(self, ciks: list[int], deadline: float) -> dict[str, list]:
        """CIK → [SIC코드, 업종설명]. 한 번 받으면 영구 캐시 (업종은 거의 안 바뀜)."""
        path = self.cache / "sic.json"
        m: dict[str, list] = json.loads(path.read_text()) if path.exists() else {}
        todo = [c for c in ciks if str(c) not in m]
        n = 0
        for cik in todo:
            if time.time() > deadline:
                break
            wait = 0.12 - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            try:
                r = self.s.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", timeout=30)
                self._last = time.time()
                if r.ok:
                    d = r.json()
                    m[str(cik)] = [d.get("sic") or "", d.get("sicDescription") or ""]
                    n += 1
            except requests.RequestException:
                continue
            if n % 500 == 0:
                path.write_text(json.dumps(m))
        path.write_text(json.dumps(m))
        return m

    def company(self, ticker: str) -> dict | None:
        info = self.ticker_map().get(ticker.upper())
        if not info:
            print(f"  [SEC] 티커 없음: {ticker}")
            return None
        cik = int(info["cik_str"])
        try:
            facts = self._get_json(FACTS_URL.format(cik=cik), f"facts_{cik}.json")
        except requests.HTTPError as e:
            print(f"  [SEC] {ticker} 실패: {e}")
            return None
        return parse_companyfacts(ticker.upper(), info.get("title", ticker), facts)


def _collect(gaap: dict, tags: list[str]) -> dict[date, float]:
    merged: dict[date, float] = {}
    for tag in tags:
        node = gaap.get(tag)
        if not node:
            continue
        units = node.get("units", {}).get("USD", [])
        facts = [
            Fact(date.fromisoformat(u["start"]), date.fromisoformat(u["end"]), float(u["val"]), u.get("filed", ""))
            for u in units
            if u.get("start") and u.get("form", "").startswith(("10-Q", "10-K", "20-F", "40-F"))
        ]
        for end, v in facts_to_quarters(facts).items():
            merged.setdefault(end, v)  # 앞 순위 태그 우선
    return merged


def _first_filed(gaap: dict, tags: list[str]) -> dict[date, str]:
    """분기말별 최초 공시일 (시그널이 '언제' 시장에 알려졌는지 표시용)."""
    out: dict[date, str] = {}
    for tag in tags:
        for u in gaap.get(tag, {}).get("units", {}).get("USD", []):
            e = date.fromisoformat(u["end"])
            f = u.get("filed", "")
            if f and (e not in out or f < out[e]):
                out[e] = f
    return out


def parse_companyfacts(ticker: str, name: str, facts: dict) -> dict | None:
    gaap = facts.get("facts", {}).get("us-gaap", {})
    series = {k: _collect(gaap, tags) for k, tags in TAGS.items()}
    filed = _first_filed(gaap, TAGS["ocf"])
    ends = sorted(set(series["ocf"]) & set(series["capex"]))
    if not ends:
        return None
    quarters = []
    for e in ends:
        ocf = series["ocf"][e] / SCALE
        capex = abs(series["capex"][e]) / SCALE
        q = {
            "period": quarter_label(e),
            "end": e.isoformat(),
            "filed": filed.get(e, ""),
            "ocf": round(ocf, 1),
            "capex": round(capex, 1),
            "fcf": round(ocf - capex, 1),
        }
        for k in ("revenue", "op_income"):
            if e in series[k]:
                q[k] = round(series[k][e] / SCALE, 1)
        quarters.append(q)
    # 같은 라벨 중복(회계연도 변경 등) 시 마지막 것만
    dedup = {q["period"]: q for q in quarters}
    shares = None
    for u in facts.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", []):
        if shares is None or u.get("end", "") >= shares[0]:
            shares = (u.get("end", ""), u.get("val"))
    return {
        "cik": facts.get("cik"),
        "shares": shares[1] if shares else None,
        "id": f"US-{ticker}",
        "market": "US",
        "ticker": ticker,
        "name": name,
        "currency": "USD",
        "unit": "$M",
        "quarters": list(dedup.values()),
    }
