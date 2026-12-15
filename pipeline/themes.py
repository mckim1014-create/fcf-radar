"""공개용 테마 보드 — 주가 없이 공시 데이터(FCF)만으로 묶음별 '숫자 흐름'을 보여준다.

묶음: 내 네러티브 + 업종(한국 KSIC 중분류, 미국 SIC)
지표:
  - 숫자 확인 비율: TTM FCF 플러스 + 최근 분기 플러스인 종목 비율
  - 숫자 개선 비율: 이번 분기 흑자전환·적자급감·TTM전환·퀀텀점프가 뜬 종목 비율
  - FCF 플러스 비율 추이: 최근 12분기 동안 묶음 안에서 FCF가 플러스였던 종목 비율 (업종 전체의 숫자 흐름)
숫자 흐름 판정 (FCF만으로):
  숫자 확산 · 숫자 확인 · 숫자 둔화 · 보합
"""
from __future__ import annotations

import hashlib
from collections import Counter

from .radar import IMPROVING, numbers_of

FLOW_META = {
    "숫자 확산": "개선 시그널이 몰리거나 FCF 플러스 종목이 빠르게 늘어나는 중",
    "숫자 확인": "대부분 종목이 이미 FCF를 꾸준히 내는 중",
    "숫자 둔화": "FCF 플러스 종목이 줄어드는 중",
    "보합": "뚜렷한 변화 없음",
}


def slug(market: str, name: str) -> str:
    return f"{market.lower()}-{hashlib.md5(name.encode()).hexdigest()[:8]}"


def _periods(members: list[dict], n: int = 12) -> list[str]:
    latest = Counter(m["quarters"][-1]["period"] for m in members if m.get("quarters"))
    if not latest:
        return []
    end = latest.most_common(1)[0][0]
    y, q = int(end[:4]), int(end[-1])
    out = []
    for _ in range(n):
        out.append(f"{y}Q{q}")
        q -= 1
        if q == 0:
            y, q = y - 1, 4
    return out[::-1]


def breadth_series(members: list[dict], periods: list[str]) -> list[float | None]:
    out = []
    for p in periods:
        vals = [q["fcf"] for m in members for q in m["quarters"] if q["period"] == p]
        out.append(round(sum(1 for v in vals if v > 0) / len(vals), 3) if len(vals) >= 2 else None)
    return out


def group_stats(gid: str, gtype: str, name: str, market: str, members: list[dict]) -> dict | None:
    mem = [m for m in members if m.get("quarters")]
    if not mem:
        return None
    fresh = [m for m in mem if m.get("fresh")]
    nums = Counter(numbers_of(m) for m in mem)
    base = max(1, len(fresh))
    proven = nums["확인"] / base
    improving = sum(1 for m in fresh if IMPROVING & set(m.get("current_signals") or [])) / base
    periods = _periods(mem)
    breadth = breadth_series(mem, periods)
    recent = [b for b in breadth[-4:] if b is not None]
    prior = [b for b in breadth[-8:-4] if b is not None]
    trend = (sum(recent) / len(recent) - sum(prior) / len(prior)) if recent and prior else 0.0
    if improving >= 0.25 or trend >= 0.15:
        flow = "숫자 확산"
    elif trend <= -0.15:
        flow = "숫자 둔화"
    elif proven >= 0.6:
        flow = "숫자 확인"
    else:
        flow = "보합"
    sig_members = sorted([m for m in fresh if m.get("current_signals")], key=lambda m: -m["score"])
    return {
        "id": gid, "type": gtype, "name": name, "market": market, "n": len(mem), "fresh": len(fresh),
        "proven": round(proven, 3), "improving": round(improving, 3), "trend": round(trend, 3),
        "flow": flow, "periods": periods, "breadth": breadth,
        "now_breadth": recent[-1] if recent else None,
        "members": sorted(mem, key=lambda m: (-m["score"], -(m.get("margin") or 0))),
        "sig_members": sig_members, "n_sig": len(sig_members),
    }


def build_themes(companies: list[dict], narratives: list[dict], min_industry: int = 5) -> list[dict]:
    by_id = {c["id"]: c for c in companies}
    out = []
    for n in narratives:
        g = group_stats("n-" + n["id"], "narrative", n["name"], "ALL",
                        [by_id[s] for s in (n.get("stocks") or []) if s in by_id])
        if g:
            g["slug"] = n["id"]
            g["status"] = n.get("status")
            out.append(g)
    inds: dict[tuple, list] = {}
    for c in companies:
        if c.get("industry_name"):
            inds.setdefault((c["market"], c["industry_name"]), []).append(c)
    for (mk, name), mem in inds.items():
        if len(mem) < min_industry:
            continue
        g = group_stats(f"i-{mk}-{name}", "industry", name, mk, mem)
        if g:
            g["slug"] = slug(mk, name)
            out.append(g)
    order = {"숫자 확산": 0, "숫자 확인": 1, "보합": 2, "숫자 둔화": 3}
    out.sort(key=lambda g: (order[g["flow"]], -g["improving"], -g["trend"]))
    return out


def price_links(c: dict) -> list[tuple[str, str]]:
    """주가는 직접 싣지 않고 외부 사이트로 연결."""
    t = c["ticker"]
    if c["market"] == "KR":
        return [("네이버 증권", f"https://finance.naver.com/item/main.naver?code={t}"),
                ("다음 금융", f"https://finance.daum.net/quotes/A{t}")]
    return [("Yahoo Finance", f"https://finance.yahoo.com/quote/{t.replace('.', '-')}"),
            ("SEC 공시", f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={c.get('cik') or t}&type=10-Q")]
