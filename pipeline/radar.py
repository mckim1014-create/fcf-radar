"""테마 레이더: 주가 흐름 × FCF 숫자 → 네러티브 단계 판정.

종목 단계
  주가 급등/상승 + 숫자 없음        → 비약   (기대만으로 오르는 중)
  주가 급등/상승 + 숫자 개선 중     → 검증   (숫자가 나오기 시작)
  주가 급등/상승 + 숫자 확인        → 증명   (TTM FCF 플러스 + 최근 분기 플러스)
  주가 보합/하락 + 숫자 개선·확인   → 숫자 선행 (시장이 아직 반영 안 함 — 숨은 후보)

묶음(네러티브·업종) 단계: 묶음 안 종목들의 주가 열기와 숫자 비율로 판정.
"""
from __future__ import annotations

import base64
import json
import os
from statistics import median

from .prices import load_kr, load_us, metrics

IMPROVING = {"turn_positive", "narrowing", "ttm_turn", "quantum"}
DEFAULTS = {
    "hot_1m": 0.25, "hot_1w": 0.12,      # 급등 기준
    "up_1m": 0.08,                        # 상승 기준
    "group_hot_median_1m": 0.10, "group_hot_breadth": 0.40,
    "min_group": 4,
}


def heat_of(px: dict, cfg: dict) -> str:
    r1m, r1w, vr = px.get("r1m"), px.get("r1w"), px.get("vr")
    if (r1m is not None and r1m >= cfg["hot_1m"]) or (r1w is not None and r1w >= cfg["hot_1w"]) or \
       (r1m is not None and r1m >= 0.15 and vr and vr >= 2):
        return "급등"
    if r1m is not None and r1m >= cfg["up_1m"]:
        return "상승"
    if r1m is not None and r1m <= -0.10:
        return "약세"
    return "보합"


def numbers_of(c: dict) -> str:
    lt = c.get("latest") or {}
    ttm = lt.get("ttm_fcf")
    if not c.get("fresh") or not lt:
        return "미확인"
    if ttm is not None and ttm > 0 and lt.get("fcf", 0) > 0:
        return "확인"
    if IMPROVING & set(c.get("current_signals") or []):
        return "개선"
    return "없음"


def stage_of(heat: str, num: str) -> str:
    if heat in ("급등", "상승"):
        return {"없음": "비약", "미확인": "비약", "개선": "검증", "확인": "증명"}[num]
    if num in ("개선", "확인") and heat != "약세":
        return "숫자 선행" if num == "개선" else ""
    return ""


def attach_prices(companies: list[dict], cache_dir) -> dict:
    kr, kr_asof = load_kr(cache_dir)
    us, us_asof = load_us(cache_dir)
    n = 0
    for c in companies:
        rows = (kr if c["market"] == "KR" else us).get(c["ticker"])
        px = metrics(rows) if rows else None
        if px and c["market"] == "US" and c.get("shares"):
            px["cap"] = round(px["close"] * c["shares"] / 1e6, 1)     # $M
        c["px"] = px
        n += bool(px)
    return {"kr": kr_asof, "us": us_asof, "n": n}


def build_radar(companies: list[dict], narratives: list[dict], cfg: dict | None = None, asof: dict | None = None) -> dict:
    cfg = {**DEFAULTS, **(cfg or {})}
    stocks = {}
    for c in companies:
        px = c.get("px")
        if not px:
            continue
        heat, num = heat_of(px, cfg), numbers_of(c)
        c["radar_stage"] = stage_of(heat, num)
        lt = c.get("latest") or {}
        stocks[c["id"]] = [
            c["name"], c["market"], px.get("r1d"), px.get("r1w"), px.get("r1m"), px.get("r3m"), px.get("vr"),
            px.get("cap"), c["radar_stage"], heat, num, c.get("current_signals") or [], lt.get("ttm_fcf"),
            lt.get("fcf"), c.get("unit"), c.get("industry_name") or "", c.get("narratives") or [], c["ticker"],
            [q["fcf"] for q in c["quarters"][-12:]],
        ]

    groups = []

    def add_group(gid, gtype, name, market, members):
        mem = [m for m in members if m.get("px")]
        if len(mem) < (2 if gtype == "narrative" else cfg["min_group"]):
            return
        r1m = [m["px"]["r1m"] for m in mem if m["px"].get("r1m") is not None]
        r1w = [m["px"]["r1w"] for m in mem if m["px"].get("r1w") is not None]
        r3m = [m["px"]["r3m"] for m in mem if m["px"].get("r3m") is not None]
        if not r1m:
            return
        breadth = sum(1 for v in r1m if v >= 0.10) / len(r1m)
        nums = [numbers_of(m) for m in mem]
        proven = nums.count("확인") / len(nums)
        improving = nums.count("개선") / len(nums)
        hot = median(r1m) >= cfg["group_hot_median_1m"] or breadth >= cfg["group_hot_breadth"]
        if hot:
            stage = "증명" if proven >= 0.5 else ("검증" if proven + improving >= 0.4 else "비약")
        else:
            stage = "숫자 선행" if improving >= 0.3 else "잠잠"
        top = sorted(mem, key=lambda m: -(m["px"].get("r1m") or -9))[:12]
        groups.append({
            "id": gid, "type": gtype, "name": name, "market": market, "n": len(mem),
            "r1w": round(median(r1w), 4) if r1w else None, "r1m": round(median(r1m), 4),
            "r3m": round(median(r3m), 4) if r3m else None, "breadth": round(breadth, 3),
            "proven": round(proven, 3), "improving": round(improving, 3), "hot": hot, "stage": stage,
            "members": [m["id"] for m in sorted(mem, key=lambda m: -(m["px"].get("r1m") or -9))],
            "top": [m["id"] for m in top],
        })

    by_id = {c["id"]: c for c in companies}
    for n in narratives:
        add_group("n:" + n["id"], "narrative", n["name"], "ALL",
                  [by_id[s] for s in (n.get("stocks") or []) if s in by_id])
    inds: dict[tuple, list] = {}
    for c in companies:
        if c.get("industry_name"):
            inds.setdefault((c["market"], c["industry_name"]), []).append(c)
    for (mk, name), mem in inds.items():
        add_group(f"i:{mk}:{name}", "industry", name, mk, mem)
    groups.sort(key=lambda g: (-g["hot"], -(g["r1m"] or 0)))
    return {"asof": asof or {}, "groups": groups, "stocks": stocks,
            "fields": ["name", "market", "r1d", "r1w", "r1m", "r3m", "vr", "cap", "stage", "heat", "num",
                       "signals", "ttm", "fcf", "unit", "industry", "narratives", "ticker", "last12"]}


# ---------------- 암호화 (나만 보기) ----------------
def encrypt(payload: dict, password: str) -> dict:
    """AES-256-GCM, 키는 PBKDF2-SHA256(20만 회). 브라우저 WebCrypto로 복호화."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=200_000).derive(password.encode())
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    ct = AESGCM(key).encrypt(iv, data, None)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": 200_000, "salt": b64(salt), "iv": b64(iv), "data": b64(ct)}
