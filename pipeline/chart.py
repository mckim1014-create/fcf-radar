"""분기 FCF 막대 + 영업CF 선 — 서버에서 SVG로 그린다 (JS 없음, 빠르고 검색엔진 친화적)."""
from __future__ import annotations

from html import escape


def fcf_chart(quarters: list[dict], unit: str, width: int = 1000, height: int = 300, max_q: int = 200) -> str:
    qs = quarters[-max_q:]
    if not qs:
        return ""
    pad_l, pad_r, pad_t, pad_b = 56, 12, 16, 40
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    ttm = [q.get("ttm_fcf") for q in qs]
    ttm_q = [t / 4 if t is not None else None for t in ttm]   # 분기 평균으로 환산해 같은 축에
    vals = [q["fcf"] for q in qs] + [t for t in ttm_q if t is not None]
    vmax, vmin = max(vals + [0]), min(vals + [0])
    if vmax == vmin:
        vmax += 1
    span = vmax - vmin
    vmax += span * 0.08
    vmin -= span * 0.08 if vmin < 0 else 0
    span = vmax - vmin

    def y(v: float) -> float:
        return pad_t + (vmax - v) / span * h

    n = len(qs)
    step = w / n
    bw = max(4, step * 0.56)
    parts = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="분기별 FCF와 TTM 추세 ({escape(unit)})" xmlns="http://www.w3.org/2000/svg">'
    ]
    # 눈금
    for t in _ticks(vmin, vmax):
        yy = y(t)
        parts.append(f'<line x1="{pad_l}" x2="{width - pad_r}" y1="{yy:.1f}" y2="{yy:.1f}" class="grid{" zero" if t == 0 else ""}"/>')
        parts.append(f'<text x="{pad_l - 6}" y="{yy + 4:.1f}" class="tick" text-anchor="end">{_fmt(t, unit)}</text>')
    # 막대
    for i, q in enumerate(qs):
        cx = pad_l + step * i + step / 2
        y0, y1 = y(0), y(q["fcf"])
        top, hh = min(y0, y1), max(1, abs(y1 - y0))
        cls = "bar pos" if q["fcf"] > 0 else "bar neg"
        if q.get("signals"):
            cls += " hit"
        parts.append(
            f'<rect x="{cx - bw / 2:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{hh:.1f}" class="{cls}" rx="2">'
            f'<title>{q["period"]} FCF {q["fcf"]:,.0f} {escape(unit)}</title></rect>'
        )
        if q.get("signals"):
            my = top - 8 if q["fcf"] > 0 else top + hh + 12
            parts.append(f'<text x="{cx:.1f}" y="{my:.1f}" class="mark" text-anchor="middle">★</text>')
        if n > 20:
            if q["period"].endswith("Q1"):
                parts.append(f'<text x="{cx:.1f}" y="{height - pad_b + 16}" class="tick" text-anchor="middle">{q["period"][:4]}</text>')
        elif n <= 12 or i % 2 == (n - 1) % 2:
            parts.append(f'<text x="{cx:.1f}" y="{height - pad_b + 16}" class="tick" text-anchor="middle">{q["period"][2:]}</text>')
    # TTM FCF(최근 4분기 합 ÷ 4) 선 — 계절성을 걷어낸 추세
    seg, segs = [], []
    for i, t in enumerate(ttm_q):
        if t is None:
            if seg:
                segs.append(seg)
            seg = []
        else:
            seg.append(f"{pad_l + step * i + step / 2:.1f},{y(t):.1f}")
    if seg:
        segs.append(seg)
    for sg in segs:
        parts.append(f'<polyline points="{" ".join(sg)}" class="ttm-line"/>')
    parts.append("</svg>")
    return "".join(parts)


def sparkline(quarters: list[dict], width: int = 110, height: int = 28, max_q: int = 8) -> str:
    qs = quarters[-max_q:]
    if not qs:
        return ""
    vals = [q["fcf"] for q in qs]
    vmax, vmin = max(vals + [0]), min(vals + [0])
    span = (vmax - vmin) or 1
    step = width / len(qs)
    bw = step * 0.62
    z = height * vmax / span
    out = [f'<svg class="spark" viewBox="0 0 {width} {height}" aria-hidden="true">']
    for i, v in enumerate(vals):
        hh = max(1, abs(v) / span * height)
        yy = z - hh if v > 0 else z
        out.append(f'<rect x="{i * step + (step - bw) / 2:.1f}" y="{yy:.1f}" width="{bw:.1f}" height="{hh:.1f}" class="{"pos" if v > 0 else "neg"}"/>')
    out.append(f'<line x1="0" x2="{width}" y1="{z:.1f}" y2="{z:.1f}" class="zero"/></svg>')
    return "".join(out)


def _ticks(vmin: float, vmax: float, n: int = 5) -> list[float]:
    import math

    raw = (vmax - vmin) / n
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=mag * 10)
    start = math.ceil(vmin / step) * step
    out, t = [], start
    while t <= vmax:
        out.append(round(t, 6))
        t += step
    if 0 not in out and vmin < 0 < vmax:
        out.append(0)
    return out


def _fmt(v: float, unit: str = "") -> str:
    if unit == "억원" and abs(v) >= 10000:
        return f"{v / 10000:g}조"
    if unit == "$M" and abs(v) >= 1000:
        return f"{v / 1000:g}B"
    return f"{v:,.0f}"


def breadth_chart(periods: list[str], vals: list, width: int = 520, height: int = 120) -> str:
    """묶음 안 FCF 플러스 종목 비율(0~100%) 추이."""
    pts = [(i, v) for i, v in enumerate(vals) if v is not None]
    if len(pts) < 2:
        return ""
    pad_l, pad_r, pad_t, pad_b = 34, 8, 10, 22
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    n = len(vals)
    x = lambda i: pad_l + (w * i / (n - 1) if n > 1 else 0)  # noqa: E731
    y = lambda v: pad_t + (1 - v) * h  # noqa: E731
    out = [f'<svg class="bchart" viewBox="0 0 {width} {height}" role="img" aria-label="FCF 플러스 종목 비율 추이" xmlns="http://www.w3.org/2000/svg">']
    for t in (0, 0.5, 1):
        out.append(f'<line x1="{pad_l}" x2="{width - pad_r}" y1="{y(t):.1f}" y2="{y(t):.1f}" class="grid"/>'
                   f'<text x="{pad_l - 4}" y="{y(t) + 4:.1f}" class="tick" text-anchor="end">{int(t * 100)}%</text>')
    area = f"M{x(pts[0][0]):.1f},{y(0):.1f} " + " ".join(f"L{x(i):.1f},{y(v):.1f}" for i, v in pts) + f" L{x(pts[-1][0]):.1f},{y(0):.1f} Z"
    out.append(f'<path d="{area}" class="b-area"/>')
    out.append('<polyline points="' + " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in pts) + '" class="b-line"/>')
    for i, p in enumerate(periods):
        if i in (0, n - 1) or i == n // 2:
            anchor = "start" if i == 0 else ("end" if i == n - 1 else "middle")
            out.append(f'<text x="{x(i):.1f}" y="{height - 6}" class="tick" text-anchor="{anchor}">{p[2:]}</text>')
    out.append("</svg>")
    return "".join(out)
