"""FCF 턴어라운드 시그널.

주식늘보 글의 사례를 규칙으로 옮긴 것:
  - 흑자전환      : 삼성SDI 26Q3 (−5,103 → +577)
  - 퀀텀점프      : 엔비디아 FY24 Q2 (2,663 → 6,059), 하이닉스 26Q1 (89,912 → 186,727)
  - 적자 급감      : 하이닉스 23Q2 (−51,576 → −6,223) — 흑자전환보다 먼저 오는 선행 신호
  - TTM 흑자전환  : 최근 4분기 합계가 플러스로 — 한 분기 반짝인지 거르는 용도
그리고 '어떻게' 좋아졌는지(질)를 같이 본다:
  - 영업현금 주도 vs CAPEX 축소 주도
  - 본업(영업이익)은 적자인데 FCF만 플러스 → 운전자본·선수금 효과 의심 (한화에어로 22Q4 선수금 사례)
"""
from __future__ import annotations

from datetime import date, timedelta

DEFAULTS = {
    "min_negative_quarters": 2,   # 흑자전환 인정에 필요한 직전 연속 적자 분기 수
    "quantum_multiple": 2.0,      # 퀀텀점프 배수
    "narrowing_ratio": 0.3,       # 적자 급감: 이번 적자 ≤ 직전 적자의 30%
    "fresh_days": 200,            # 최신 분기가 이보다 오래되면 '현재 시그널'에서 제외
}

SIGNAL_META = {
    "turn_positive": {"label": "FCF 흑자전환", "weight": 40, "cls": "sig-turn"},
    "quantum": {"label": "퀀텀점프", "weight": 35, "cls": "sig-quantum"},
    "narrowing": {"label": "적자 급감 (선행)", "weight": 20, "cls": "sig-narrow"},
    "ttm_turn": {"label": "TTM 흑자전환", "weight": 25, "cls": "sig-ttm"},
}


def _ttm(qs: list[dict], i: int) -> float | None:
    if i < 3:
        return None
    return sum(q["fcf"] for q in qs[i - 3 : i + 1])


def signals_at(qs: list[dict], i: int, cfg: dict) -> list[str]:
    """i번째 분기에 뜬 시그널 목록."""
    if i < 1:
        return []
    cur, prev = qs[i]["fcf"], qs[i - 1]["fcf"]
    out = []
    n = cfg["min_negative_quarters"]
    if cur > 0 and i >= n and all(qs[j]["fcf"] <= 0 for j in range(i - n, i)):
        out.append("turn_positive")
    if i >= 4 and cur > 0 and prev > 0 and cur >= cfg["quantum_multiple"] * prev:
        prior_max = max(q["fcf"] for q in qs[max(0, i - 4) : i])
        if cur > prior_max:
            out.append("quantum")
    if cur < 0 and prev < 0 and abs(cur) <= cfg["narrowing_ratio"] * abs(prev):
        out.append("narrowing")
    t, tp = _ttm(qs, i), _ttm(qs, i - 1)
    if t is not None and tp is not None and t > 0 and tp <= 0:
        out.append("ttm_turn")
    return out


def quality(qs: list[dict], i: int) -> list[dict]:
    """시그널의 '질' 메모."""
    if i < 1:
        return []
    cur, prev = qs[i], qs[i - 1]
    notes = []
    d_fcf = cur["fcf"] - prev["fcf"]
    d_ocf = cur["ocf"] - prev["ocf"]
    d_capex_cut = prev["capex"] - cur["capex"]  # CAPEX가 줄어든 만큼 (+면 축소)
    if d_fcf > 0:
        if d_ocf >= max(d_capex_cut, 0):
            notes.append({"kind": "good", "text": f"영업현금 주도 개선 (영업CF {prev['ocf']:,.0f} → {cur['ocf']:,.0f})"})
        else:
            notes.append({"kind": "warn", "text": f"CAPEX 축소 주도 (CAPEX {prev['capex']:,.0f} → {cur['capex']:,.0f}) — 투자를 줄여 만든 FCF인지 확인"})
    opi = cur.get("op_income")
    if opi is not None and opi <= 0 and cur["fcf"] > 0:
        notes.append({"kind": "warn", "text": "영업이익 적자인데 FCF 플러스 — 운전자본·선수금 등 일회성 여부 확인"})
    if opi is not None and opi > 0 and prev.get("op_income") is not None and prev["op_income"] <= 0:
        notes.append({"kind": "good", "text": "영업이익도 같은 분기 흑자전환"})
    if cur["capex"] > 0 and cur["ocf"] > 0 and cur["fcf"] > 0 and cur["fcf"] / cur["ocf"] < 0.15:
        notes.append({"kind": "info", "text": "FCF가 영업CF의 15% 미만 — 아슬아슬한 흑자"})
    return notes


def analyze(company: dict, cfg: dict | None = None, today: date | None = None) -> dict:
    """회사 dict에 시그널·점수를 붙여서 돌려준다."""
    cfg = {**DEFAULTS, **(cfg or {})}
    today = today or date.today()
    qs = company["quarters"]
    for i, q in enumerate(qs):
        q["signals"] = signals_at(qs, i, cfg)
        q["ttm_fcf"] = _ttm(qs, i)
    latest = qs[-1] if qs else None
    fresh = bool(latest) and date.fromisoformat(latest["end"]) >= today - timedelta(days=cfg["fresh_days"])
    current = latest["signals"] if (latest and fresh) else []
    company["latest"] = latest
    company["fresh"] = fresh
    company["current_signals"] = current
    company["quality"] = quality(qs, len(qs) - 1) if (fresh and current) else []
    score = sum(SIGNAL_META[s]["weight"] for s in current)
    if company.get("narratives") and current:
        score += 30  # 네러티브 × 숫자
    score += sum(5 for n in company["quality"] if n["kind"] == "good")
    score -= sum(10 for n in company["quality"] if n["kind"] == "warn")
    company["score"] = score
    # 최근 8분기 FCF 연속 흐름
    company["streak"] = _streak(qs)
    return company


def _streak(qs: list[dict]) -> str:
    if not qs:
        return ""
    sign = qs[-1]["fcf"] > 0
    n = 0
    for q in reversed(qs):
        if (q["fcf"] > 0) == sign:
            n += 1
        else:
            break
    return f"{n}분기 연속 {'플러스' if sign else '마이너스'}"
