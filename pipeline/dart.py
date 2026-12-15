"""한국 주식: 금융감독원 OpenDART API (무료, 인증키 필요 — https://opendart.fss.or.kr).

- 하루 호출 한도 약 20,000건. 공시가 끝난 분기는 캐시에서 재사용하므로 두 번째 실행부터는 호출이 적다.
- 연결재무제표(CFS)를 우선 쓰고, 없으면 별도(OFS)를 쓴다.
"""
from __future__ import annotations

import calendar
import threading
import io
import json
import time
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

import requests

from .quarterly import Fact, facts_to_quarters, quarter_label

BASE = "https://opendart.fss.or.kr/api"
# 보고서 코드 → 회계연도 시작부터 몇 개월 누적인지
REPORTS = {"11013": 3, "11012": 6, "11014": 9, "11011": 12}
SCALE = 100_000_000  # 원 → 억원

OCF_IDS = {"ifrs-full_CashFlowsFromUsedInOperatingActivities", "ifrs_CashFlowsFromUsedInOperatingActivities"}
CAPEX_IDS = {"ifrs-full_PurchaseOfPropertyPlantAndEquipment", "ifrs_PurchaseOfPropertyPlantAndEquipment"}
INTANG_IDS = {"ifrs-full_PurchaseOfIntangibleAssets", "ifrs_PurchaseOfIntangibleAssets"}
REV_IDS = {"ifrs-full_Revenue", "ifrs_Revenue"}
OPI_IDS = {"dart_OperatingIncomeLoss"}


def _num(s: str | None) -> float | None:
    if s is None:
        return None
    s = str(s).replace(",", "").strip()
    if s in ("", "-"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _norm(name: str) -> str:
    return name.replace(" ", "").replace("　", "")


def _add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _month_end(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


class BudgetExceeded(RuntimeError):
    pass


class DartClient:
    """스레드 여러 개가 동시에 써도 되는 DART 클라이언트.

    - max_calls: 이번 실행에서 쓸 최대 호출 수 (DART 하루 한도 약 2만 회)
    - 공시가 없던 보고서(아직 안 나온 분기 등)는 '최근 정기공시 목록'에 그 회사가 뜰 때만 다시 조회
    """

    def __init__(self, api_key: str, cache_dir: Path, include_intangibles: bool = True, max_calls: int = 19000):
        if not api_key:
            raise ValueError("DART_API_KEY가 비어 있습니다.")
        self.key = api_key
        self.cache = cache_dir
        self.cache.mkdir(parents=True, exist_ok=True)
        self.include_intangibles = include_intangibles
        self.max_calls = max_calls
        self.calls = 0
        self._lock = threading.Lock()
        self._local = threading.local()
        self.refresh_corps: set[str] = set()   # 최근 정기공시를 낸 회사 → 빈 캐시 무시
        self.stopped = False

    def _session(self) -> requests.Session:
        if not hasattr(self._local, "s"):
            self._local.s = requests.Session()
        return self._local.s

    # ---- 공통 ----
    def _get(self, endpoint: str, params: dict) -> dict:
        with self._lock:
            if self.stopped:
                raise BudgetExceeded("중단됨")
            if self.calls >= self.max_calls:
                self.stopped = True
                raise BudgetExceeded(f"이번 실행 호출 한도({self.max_calls}) 도달")
            self.calls += 1
        for attempt in range(3):
            try:
                r = self._session().get(f"{BASE}/{endpoint}", params={"crtfc_key": self.key, **params}, timeout=30)
                r.raise_for_status()
                data = r.json()
                break
            except (requests.RequestException, ValueError):
                if attempt == 2:
                    raise
                time.sleep(2 * (attempt + 1))
        if data.get("status") == "020":
            self.stopped = True
            raise BudgetExceeded("DART 일일 호출 한도 초과 — 다음 실행에서 이어서 받음")
        return data

    def corp_codes(self) -> dict[str, dict]:
        """종목코드(6자리) → {corp_code, corp_name}"""
        path = self.cache / "corp_codes.json"
        if path.exists() and time.time() - path.stat().st_mtime < 7 * 86400:
            return json.loads(path.read_text())
        r = requests.get(f"{BASE}/corpCode.xml", params={"crtfc_key": self.key}, timeout=120)
        r.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            root = ET.fromstring(z.read(z.namelist()[0]))
        out = {}
        for el in root.iter("list"):
            stock = (el.findtext("stock_code") or "").strip()
            if stock:
                out[stock] = {"corp_code": el.findtext("corp_code"), "corp_name": (el.findtext("corp_name") or "").strip()}
        path.write_text(json.dumps(out, ensure_ascii=False))
        return out

    def company_info(self, corp_code: str) -> dict:
        """기업개황: acc_mt(결산월), corp_cls(Y=코스피, K=코스닥, N=코넥스, E=기타), induty_code(업종)"""
        path = self.cache / f"company_{corp_code}.json"
        if path.exists():
            return json.loads(path.read_text())
        info = self._get("company.json", {"corp_code": corp_code})
        keep = {k: info.get(k) for k in ("status", "corp_name", "stock_name", "corp_cls", "acc_mt", "induty_code")}
        path.write_text(json.dumps(keep, ensure_ascii=False))
        return keep

    def fiscal_month(self, corp_code: str) -> int:
        try:
            return int(self.company_info(corp_code).get("acc_mt") or 12)
        except ValueError:
            return 12

    def load_recent_filings(self, days: int = 10) -> int:
        """최근 N일 정기공시(분기·반기·사업보고서)를 낸 회사 목록 → 그 회사의 '빈 캐시'만 다시 조회."""
        end = date.today()
        start = end - timedelta(days=days)
        page = 1
        while True:
            d = self._get("list.json", {
                "bgn_de": start.strftime("%Y%m%d"), "end_de": end.strftime("%Y%m%d"),
                "pblntf_ty": "A", "page_no": str(page), "page_count": "100",
            })
            if d.get("status") != "000":
                break
            for it in d.get("list", []):
                self.refresh_corps.add(it.get("corp_code"))
            if page >= int(d.get("total_page") or 1):
                break
            page += 1
        return len(self.refresh_corps)

    def statements(self, corp_code: str, year: int, reprt: str) -> list[dict]:
        path = self.cache / f"fs_{corp_code}_{year}_{reprt}.json"
        if path.exists():
            cached = json.loads(path.read_text())
            if cached.get("list"):
                return cached["list"]            # 공시된 보고서는 영구 캐시
            if corp_code not in self.refresh_corps and not cached.get("_retry"):
                return []                        # 아직 안 나온 보고서: 새 공시가 있을 때만 재조회
        pref_path = self.cache / f"fsdiv_{corp_code}.txt"
        order = ("OFS", "CFS") if pref_path.exists() and pref_path.read_text() == "OFS" else ("CFS", "OFS")
        data = {}
        for fs_div in order:
            data = self._get(
                "fnlttSinglAcntAll.json",
                {"corp_code": corp_code, "bsns_year": str(year), "reprt_code": reprt, "fs_div": fs_div},
            )
            if data.get("status") == "000" and data.get("list"):
                data["fs_div"] = fs_div
                if fs_div == "OFS":
                    pref_path.write_text("OFS")    # 연결재무제표가 없는 회사: 다음부터 별도 먼저
                break
        if data.get("status") == "000":
            # 필요한 계정만 남겨 캐시 용량을 줄인다
            data = {"status": "000", "fs_div": data.get("fs_div"), "list": [_slim(r) for r in data["list"] if _wanted(r)]}
        elif data.get("status") not in ("013",):
            data = {"status": data.get("status"), "list": [], "_retry": True}   # 일시 오류는 다음에 재시도
        path.write_text(json.dumps(data, ensure_ascii=False))
        return data.get("list", [])

    # ---- 회사 하나 ----
    def company(self, stock_code: str, years: list[int]) -> dict | None:
        codes = self.corp_codes()
        info = codes.get(stock_code)
        if not info:
            print(f"  [DART] 종목코드 없음: {stock_code}")
            return None
        corp = info["corp_code"]
        cinfo = self.company_info(corp)
        if cinfo.get("corp_cls") not in ("Y", "K"):
            return None  # 코넥스·기타 제외
        fm = self.fiscal_month(corp)
        found_later = False

        series: dict[str, list[Fact]] = {k: [] for k in ("ocf", "capex", "intang", "revenue", "op_income")}
        this_year = date.today().year
        for y in sorted(years, reverse=True):   # 최근 연도부터 — 상장 전 연도는 빨리 끊는다
            year_found = False
            fy_end = _month_end(y, fm)
            fy_start = _add_months(fy_end, -12)
            fy_start = date(fy_start.year, fy_start.month, calendar.monthrange(fy_start.year, fy_start.month)[1])
            for reprt, months in REPORTS.items():
                rows = self.statements(corp, y, reprt)
                if not rows:
                    continue
                year_found = True
                end = _month_end(*(_add_months(fy_end, months - 12).timetuple()[:2]))
                q_start = _add_months(end, -3)
                pick = lambda ids, names, sj: _pick(rows, ids, names, sj)  # noqa: E731
                # 현금흐름표: thstrm_amount가 누적값
                for key, ids, names in (
                    ("ocf", OCF_IDS, ("영업활동현금흐름", "영업활동으로인한현금흐름", "영업활동순현금흐름")),
                    ("capex", CAPEX_IDS, ("유형자산의취득", "유형자산취득")),
                    ("intang", INTANG_IDS, ("무형자산의취득", "무형자산취득")),
                ):
                    row = pick(ids, names, ("CF",))
                    v = _num(row.get("thstrm_amount")) if row else None
                    if v is not None:
                        series[key].append(Fact(fy_start, end, v))
                # 손익계산서: Q2/Q3는 thstrm_amount=3개월, thstrm_add_amount=누적
                for key, ids, names in (
                    ("revenue", REV_IDS, ("매출액", "수익(매출액)", "영업수익", "매출")),
                    ("op_income", OPI_IDS, ("영업이익", "영업이익(손실)", "영업손실")),
                ):
                    row = pick(ids, names, ("IS", "CIS"))
                    if not row:
                        continue
                    v = _num(row.get("thstrm_amount"))
                    add = _num(row.get("thstrm_add_amount"))
                    if reprt in ("11012", "11014"):
                        if v is not None:
                            series[key].append(Fact(q_start, end, v))
                        if add is not None:
                            series[key].append(Fact(fy_start, end, add))
                    elif v is not None:
                        series[key].append(Fact(fy_start, end, v))
            if year_found:
                found_later = True
            elif found_later and y < this_year - 1:
                break   # 이 해에 보고서가 하나도 없음 = 상장 전 → 더 과거는 안 본다

        q = {k: facts_to_quarters(v) for k, v in series.items()}
        ends = sorted(set(q["ocf"]) & set(q["capex"]))
        if not ends:
            return None
        quarters = []
        for e in ends:
            capex = abs(q["capex"][e]) + (abs(q["intang"].get(e, 0)) if self.include_intangibles else 0)
            ocf = q["ocf"][e]
            row = {
                "period": quarter_label(e),
                "end": e.isoformat(),
                "ocf": round(ocf / SCALE, 1),
                "capex": round(capex / SCALE, 1),
                "fcf": round((ocf - capex) / SCALE, 1),
            }
            for k in ("revenue", "op_income"):
                if e in q[k]:
                    row[k] = round(q[k][e] / SCALE, 1)
            quarters.append(row)
        return {
            "id": f"KR-{stock_code}",
            "market": "KR",
            "exchange": "KOSPI" if cinfo.get("corp_cls") == "Y" else "KOSDAQ",
            "industry": cinfo.get("induty_code") or "",
            "ticker": stock_code,
            "name": info["corp_name"],
            "currency": "KRW",
            "unit": "억원",
            "quarters": quarters,
        }


_ALL_IDS = OCF_IDS | CAPEX_IDS | INTANG_IDS | REV_IDS | OPI_IDS
_NAME_PREFIXES = ("영업활동", "유형자산", "무형자산의취득", "무형자산취득", "매출", "수익(매출액)", "영업수익", "영업이익", "영업손실")
_KEEP = ("sj_div", "account_id", "account_nm", "thstrm_amount", "thstrm_add_amount")


def _wanted(r: dict) -> bool:
    if r.get("sj_div") not in ("CF", "IS", "CIS"):
        return False
    return r.get("account_id") in _ALL_IDS or _norm(r.get("account_nm", "")).startswith(_NAME_PREFIXES)


def _slim(r: dict) -> dict:
    return {k: r.get(k) for k in _KEEP}


def _pick(rows: list[dict], ids: set[str], names: tuple[str, ...], sj_divs: tuple[str, ...]) -> dict | None:
    cands = [r for r in rows if r.get("sj_div") in sj_divs]
    for r in cands:
        if r.get("account_id") in ids:
            return r
    norm_names = tuple(_norm(n) for n in names)
    for r in cands:
        nm = _norm(r.get("account_nm", ""))
        if any(nm == n for n in norm_names):
            return r
    for r in cands:
        nm = _norm(r.get("account_nm", ""))
        if any(nm.startswith(n) for n in norm_names):
            return r
    return None
