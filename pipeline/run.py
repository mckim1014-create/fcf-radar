"""실행 진입점.

  python -m pipeline.run fetch     # DART·SEC에서 데이터 받아 data/companies/ 에 저장
  python -m pipeline.run build     # data/companies/ → public/ 사이트 생성
  python -m pipeline.run all       # fetch + build
  python -m pipeline.run demo      # API 키 없이 데모 데이터로 사이트 미리보기 생성

환경변수:
  DART_API_KEY     OpenDART 인증키
  SEC_USER_AGENT   예) "FCF Radar me@mail.com"
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

from .build_site import ROOT, build, load_yaml

DATA = ROOT / "data"
COMPANIES = DATA / "companies"
CACHE = DATA / "cache"


def _config() -> dict:
    return load_yaml(ROOT / "config.yaml")


def _narratives() -> list[dict]:
    return load_yaml(ROOT / "narratives.yaml") or []


def _save(c: dict) -> None:
    (COMPANIES / f"{c['id']}.json").write_text(json.dumps(c, ensure_ascii=False))


def _alive(c: dict, max_age_days: int = 550) -> bool:
    """최근 1년 반 안에 분기 데이터가 있는 회사만 (상장폐지·장기 미제출 제외)"""
    q = c.get("quarters") or []
    return bool(q) and date.fromisoformat(q[-1]["end"]) >= date.today() - timedelta(days=max_age_days)


def _summary(lines: list[str]) -> None:
    """GitHub Actions 실행 화면 맨 위에 요약 표시."""
    print("\n".join(lines))
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def fetch(cfg: dict) -> None:
    COMPANIES.mkdir(parents=True, exist_ok=True)
    this_year = date.today().year
    start = int(cfg["data"].get("start_year", 2015))
    years = list(range(max(start, 2015), this_year + 1))
    uni = cfg["universe"]
    budget_min = float(os.environ.get("FETCH_MINUTES", cfg["data"].get("fetch_minutes", 300)))
    deadline = time.time() + budget_min * 60
    report = ["## 데이터 갱신 결과", ""]

    # ---------- 주가 (테마 레이더용) ----------
    from . import prices

    pkey = os.environ.get("DATA_GO_KR_KEY", "")
    if pkey:
        try:
            r = prices.fetch_kr(pkey, CACHE / "prices")
            report.append(f"- **한국 주가**: 최신 {r['latest']} · 호출 {r['calls']}회")
        except Exception as e:  # noqa: BLE001
            report.append(f"- ❌ **한국 주가 실패**: `{type(e).__name__}: {e}`")
    else:
        report.append("- ⚠️ **한국 주가**: `DATA_GO_KR_KEY` 시크릿이 없어 테마 레이더(한국)를 건너뜀")
    # 네러티브에 들어간 종목은 우선 처리
    extra_kr, extra_us = [], []
    for n in _narratives():
        for sid in n.get("stocks", []) or []:
            mk, _, code = sid.partition("-")
            (extra_kr if mk == "KR" else extra_us).append(code)

    # ---------- 미국 ----------
    ua = os.environ.get("SEC_USER_AGENT", "")
    if not ua:
        report.append("- ⚠️ **미국**: `SEC_USER_AGENT` 시크릿이 없어 건너뜀")
    else:
        from .sec import SecClient

        try:
            sc = SecClient(ua, CACHE / "sec")
            if uni.get("us_all", True):
                listed = sc.listed(tuple(uni.get("us_exchanges", ["Nasdaq", "NYSE"])))
                n_alive = [0]

                def keep(c):
                    if _alive(c):
                        _save(c)
                        n_alive[0] += 1

                ok, fail = sc.bulk(listed, DATA / "tmp", keep)
                report.append(f"- **미국**: 상장 {len(listed):,}곳 중 {n_alive[0]:,}종목 갱신 (파싱 실패 {fail})")
                # 업종(SIC): 없는 것만 조금씩 받아 영구 캐시
                from .industry import us_industry_name

                us_files = list(COMPANIES.glob("US-*.json"))
                ciks = []
                for f in us_files:
                    cik = json.loads(f.read_text()).get("cik")
                    if cik:
                        ciks.append(int(cik))
                sic = sc.sic_map(ciks, min(deadline, time.time() + 20 * 60))
                for f in us_files:
                    c = json.loads(f.read_text())
                    name = us_industry_name((sic.get(str(c.get("cik"))) or ["", ""])[1])
                    if name and c.get("industry_name") != name:
                        c["industry_name"] = name
                        f.write_text(json.dumps(c, ensure_ascii=False))
                report.append(f"  - 업종 정보 {len(sic):,}/{len(ciks):,}곳 확보")
            else:
                tickers = list(dict.fromkeys([t.upper() for t in uni.get("us", [])] + [t.upper() for t in extra_us]))
                ok = 0
                for t in tickers:
                    c = sc.company(t)
                    if c:
                        _save(c)
                        ok += 1
                report.append(f"- **미국**: {ok}/{len(tickers)}종목 갱신")
        except Exception as e:  # noqa: BLE001
            report.append(f"- ❌ **미국 실패**: `{type(e).__name__}: {e}`")
            traceback.print_exc()

    if cfg.get("radar", {}).get("us_prices", True):
        us_tickers = sorted(p.stem[3:] for p in COMPANIES.glob("US-*.json"))
        if us_tickers:
            try:
                r = prices.fetch_us(us_tickers, CACHE / "prices")
                report.append(f"- **미국 주가**: {r['ok']:,}종목 (실패 {r['fail']:,}) · 최신 {r['latest']}")
            except Exception as e:  # noqa: BLE001
                report.append(f"- ❌ **미국 주가 실패**: `{type(e).__name__}: {e}`")


    # ---------- 한국 ----------
    key = os.environ.get("DART_API_KEY", "")
    if not key:
        report.append("- ⚠️ **한국**: `DART_API_KEY` 시크릿이 없어 건너뜀")
    else:
        from .dart import BudgetExceeded, DartClient
        from .industry import kr_industry_name

        try:
            dc = DartClient(key, CACHE / "dart", cfg["data"].get("kr_include_intangibles", False),
                            max_calls=int(cfg["data"].get("dart_daily_calls", 19000)))
            codes = dc.corp_codes()
            n_recent = dc.load_recent_filings(days=10)
            priority = [str(c).zfill(6) for c in list(uni.get("kr", [])) + extra_kr]
            if uni.get("kr_all", True):
                have = {p.stem[3:] for p in COMPANIES.glob("KR-*.json")}
                rest = sorted(codes)
                # 순서: 관심·네러티브 종목 → 아직 없는 종목(첫 채우기) → 이미 있는 종목(새 공시 확인)
                todo = list(dict.fromkeys(priority + [c for c in rest if c not in have] + [c for c in rest if c in have]))
            else:
                todo = list(dict.fromkeys(priority))
            done = skipped = failed = 0
            stopped_reason = ""

            def work(code: str):
                if time.time() > deadline:
                    raise BudgetExceeded("시간 예산 소진")
                return dc.company(code, years)

            with ThreadPoolExecutor(max_workers=int(cfg["data"].get("dart_threads", 4))) as ex:
                futs = {ex.submit(work, c): c for c in todo}
                for i, fut in enumerate(as_completed(futs), 1):
                    try:
                        c = fut.result()
                    except BudgetExceeded as e:
                        stopped_reason = stopped_reason or str(e)
                        dc.stopped = True
                        continue
                    except Exception as e:  # noqa: BLE001
                        failed += 1
                        if failed <= 10:
                            print(f"  {futs[fut]} 실패: {e}")
                        continue
                    if c and _alive(c):
                        c["industry_name"] = kr_industry_name(c.get("industry", ""))
                        _save(c)
                        done += 1
                    else:
                        skipped += 1
                    if i % 200 == 0:
                        print(f"  [KR] {i}/{len(todo)} · DART 호출 {dc.calls:,}회")
            have_now = len(list(COMPANIES.glob("KR-*.json")))
            report.append(
                f"- **한국**: 이번에 {done:,}종목 갱신 · 누적 {have_now:,}종목 · DART 호출 {dc.calls:,}회"
                f" · 최근 정기공시 회사 {n_recent:,}곳 · 실패 {failed}"
            )
            if stopped_reason:
                report.append(f"  - ⏸ {stopped_reason} → 다음 실행에서 이어서 받습니다 (처음 전체 채우기는 며칠 걸려요)")
        except Exception as e:  # noqa: BLE001
            report.append(f"- ❌ **한국 실패**: `{type(e).__name__}: {e}`")
            traceback.print_exc()

    _summary(report)


def load_companies() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(COMPANIES.glob("*.json"))]


def main(argv: list[str]) -> None:
    cmd = argv[1] if len(argv) > 1 else "all"
    cfg = _config()
    pretty = "--no-pretty" not in argv
    if cmd in ("fetch", "all"):
        fetch(cfg)
    if cmd in ("build", "all"):
        comps = load_companies()
        if not comps:
            sys.exit("data/companies/ 가 비어 있습니다. 먼저 fetch를 실행하거나 demo로 확인하세요.")
        print(build(comps, ROOT / "public", cfg, _narratives(), pretty_urls=pretty, prices_dir=CACHE / "prices"))
    if cmd == "demo":
        from .demo import demo_companies, demo_narratives

        comps = demo_companies()
        print(build(comps, ROOT / "public", cfg, demo_narratives(_narratives(), comps), pretty_urls=pretty, demo=True,
                    today=date(2026, 12, 14)))


if __name__ == "__main__":
    main(sys.argv)
