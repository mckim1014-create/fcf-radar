"""분기 FCF 막대 + 영업CF 선 — 서버에서 SVG로 그린다 (JS 없음, 빠르고 검색엔진 친화적)."""
from __future__ import annotations

from html import escape


def fcf_chart(quarters: list[dict], unit: str, width: int = 760, height: int = 280, max_q: int = 16) -> str:
    qs = quarters[-max_q:]
    if not qs:
        return ""
    pad_l, pad_r, pad_t, pad_b = 56, 12, 16, 40
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    vals = [q["fcf"] for q in qs] + [q["ocf"] for q in qs]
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
        f'aria-label="분기별 FCF와 영업현금흐름 ({escape(unit)})" xmlns="http://www.w3.org/2000/svg">'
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
    # 영업CF 선
    pts = " ".join(f'{pad_l + step * i + step / 2:.1f},{y(q["ocf"]):.1f}' for i, q in enumerate(qs))
    parts.append(f'<polyline points="{pts}" class="ocf-line"/>')
    for i, q in enumerate(qs):
        parts.append(f'<circle cx="{pad_l + step * i + step / 2:.1f}" cy="{y(q["ocf"]):.1f}" r="2.6" class="ocf-dot"/>')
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
