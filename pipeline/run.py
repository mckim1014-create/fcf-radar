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
from datetime import date
from pathlib import Path

from .build_site import ROOT, build, load_yaml

DATA = ROOT / "data"
COMPANIES = DATA / "companies"
CACHE = DATA / "cache"


def _config() -> dict:
    return load_yaml(ROOT / "config.yaml")


def _narratives() -> list[dict]:
    return load_yaml(ROOT / "narratives.yaml") or []


def fetch(cfg: dict) -> None:
    COMPANIES.mkdir(parents=True, exist_ok=True)
    this_year = date.today().year
    start = int(cfg["data"].get("start_year", 2015))
    years = list(range(max(start, 2015), this_year + 1))
    uni = cfg["universe"]
    # 네러티브에 들어간 종목은 universe에 없어도 자동 포함
    extra_kr, extra_us = set(), set()
    for n in _narratives():
        for sid in n.get("stocks", []) or []:
            mk, _, code = sid.partition("-")
            (extra_kr if mk == "KR" else extra_us).add(code)

    key = os.environ.get("DART_API_KEY", "")
    if key:
        from .dart import DartClient

        dc = DartClient(key, CACHE / "dart", cfg["data"].get("kr_include_intangibles", True))
        codes = list(dc.corp_codes()) if uni.get("kr_all") else list(dict.fromkeys(list(uni.get("kr", [])) + sorted(extra_kr)))
        print(f"[KR] {len(codes)}종목")
        for i, code in enumerate(codes, 1):
            try:
                c = dc.company(str(code).zfill(6), years)
            except RuntimeError as e:  # 호출 한도
                print(f"  중단: {e}")
                break
            except Exception as e:  # noqa: BLE001 — 한 종목 실패로 전체를 멈추지 않음
                print(f"  {code} 실패: {e}")
                continue
            if c:
                (COMPANIES / f"{c['id']}.json").write_text(json.dumps(c, ensure_ascii=False))
            if i % 50 == 0:
                print(f"  {i}/{len(codes)} (DART 호출 {dc.calls}회)")
    else:
        print("[KR] DART_API_KEY 없음 — 한국 종목 건너뜀")

    ua = os.environ.get("SEC_USER_AGENT", "")
    if ua:
        from .sec import SecClient

        sc = SecClient(ua, CACHE / "sec")
        tickers = list(dict.fromkeys([t.upper() for t in uni.get("us", [])] + sorted(extra_us)))
        print(f"[US] {len(tickers)}종목")
        for t in tickers:
            try:
                c = sc.company(t)
            except Exception as e:  # noqa: BLE001
                print(f"  {t} 실패: {e}")
                continue
            if c:
                (COMPANIES / f"{c['id']}.json").write_text(json.dumps(c, ensure_ascii=False))
    else:
        print("[US] SEC_USER_AGENT 없음 — 미국 종목 건너뜀")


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
        print(build(comps, ROOT / "public", cfg, _narratives(), pretty_urls=pretty))
    if cmd == "demo":
        from .demo import demo_companies, demo_narratives

        comps = demo_companies()
        print(build(comps, ROOT / "public", cfg, demo_narratives(_narratives(), comps), pretty_urls=pretty, demo=True,
                    today=date(2026, 12, 14)))


if __name__ == "__main__":
    main(sys.argv)
