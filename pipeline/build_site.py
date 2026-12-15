"""data/companies/*.json + narratives.yaml → public/ (정적 사이트)."""
from __future__ import annotations

import json
import os
import shutil
from datetime import date, datetime, timezone
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .chart import breadth_chart, fcf_chart, sparkline
from .themes import FLOW_META, build_themes, price_links
from .radar import attach_prices, build_radar, encrypt
from .signals import SIGNAL_META, analyze

ROOT = Path(__file__).resolve().parent.parent
STATUS_ORDER = ["증명", "검증", "비약", "가능성", "소멸"]
FEATURED = 200  # 메인 표에 미리 그려두는 종목 수 (나머지는 검색으로)


def load_yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None


def year_grid(quarters: list[dict]) -> dict:
    """연도 × 분기 표 (10년 흐름 한눈에). 칸 색 진하기 = 전체 기간 최대 절댓값 대비."""
    by = {}
    for q in quarters:
        y, n = int(q["period"][:4]), int(q["period"][-1])
        by.setdefault(y, [None] * 4)[n - 1] = q["fcf"]
    peak = max((abs(q["fcf"]) for q in quarters), default=1) or 1
    rows = []
    for y in sorted(by, reverse=True):
        cells = [{"v": v, "a": round(min(1, abs(v) / peak) * 0.85 + 0.08, 2) if v is not None else 0} for v in by[y]]
        full = all(v is not None for v in by[y])
        total = sum(v for v in by[y] if v is not None)
        rows.append({"year": y, "cells": cells, "total": total if full else None, "partial": total if not full else None})
    for i, r in enumerate(rows):  # 전년 대비
        prev = rows[i + 1]["total"] if i + 1 < len(rows) else None
        r["yoy"] = (r["total"] - prev) if (r["total"] is not None and prev is not None) else None
    pos_years = sum(1 for r in rows if r["total"] is not None and r["total"] > 0)
    full_years = sum(1 for r in rows if r["total"] is not None)
    return {"rows": rows, "pos_years": pos_years, "full_years": full_years}


def fmt_num(v, digits=0):
    if v is None:
        return "–"
    return f"{v:,.{digits}f}"


def build(
    companies: list[dict],
    out_dir: Path,
    config: dict,
    narratives: list[dict],
    *,
    pretty_urls: bool = True,
    demo: bool = False,
    today: date | None = None,
    prices_dir: Path | None = None,
) -> dict:
    today = today or date.today()
    site = config["site"]
    sig_cfg = config.get("signals", {})

    # 네러티브 ↔ 종목 연결
    by_id = {c["id"]: c for c in companies}
    for c in companies:
        c.setdefault("narratives", [])
        c.setdefault("narrative_notes", {})
    for n in narratives:
        n["members"] = []
        for sid in n.get("stocks", []) or []:
            c = by_id.get(sid)
            if not c:
                continue
            if n["id"] not in c["narratives"]:
                c["narratives"].append(n["id"])
            note = (n.get("notes") or {}).get(sid)
            if note:
                c["narrative_notes"][n["id"]] = note
            n["members"].append(c)
    nar_by_id = {n["id"]: n for n in narratives}

    for c in companies:
        analyze(c, sig_cfg, today)
        c["chart"] = fcf_chart(c["quarters"], c["unit"])
        c["grid"] = year_grid(c["quarters"])
        c["spark"] = sparkline(c["quarters"])

    for c in companies:
        lt = c.get("latest") or {}
        rev = lt.get("revenue")
        c["margin"] = (lt["fcf"] / rev) if (lt and rev and rev > 0) else 0.0
    # 테마 레이더 (주가 × FCF)
    rcfg = config.get("radar") or {}
    radar_public = bool(rcfg.get("public"))
    asof = attach_prices(companies, prices_dir) if prices_dir else {"n": 0}
    radar = build_radar(companies, narratives, rcfg.get("thresholds"), {"kr": asof.get("kr"), "us": asof.get("us")}) if asof.get("n") else None
    admin = config.get("admin") or {}
    admin_path = (admin.get("path") or "admin").strip("/")

    for c in companies:
        c["links"] = price_links(c)
    themes = build_themes(companies, narratives)
    for g in themes:
        g["bchart"] = breadth_chart(g["periods"], g["breadth"])
    theme_by_nar = {g["slug"]: g for g in themes if g["type"] == "narrative"}

    ranked = sorted(companies, key=lambda c: (-c["score"], -c["margin"], c["name"]))
    hot = [c for c in ranked if c["current_signals"]]
    combo = [c for c in hot if c["narratives"]]
    featured = hot[:FEATURED]
    sig_counts = {k: sum(1 for c in hot if k in c["current_signals"]) for k in SIGNAL_META}
    for n in narratives:
        n["members"].sort(key=lambda c: -c["score"])
        n["hits"] = sum(1 for c in n["members"] if c["current_signals"])
    narratives_sorted = sorted(
        narratives, key=lambda n: (STATUS_ORDER.index(n.get("status", "가능성")) if n.get("status") in STATUS_ORDER else 9, -n["hits"])
    )

    # 출력 준비
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    shutil.copytree(ROOT / "static", out_dir / "static")

    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html", "xml"]))
    env.filters["num"] = fmt_num
    env.filters["signed"] = lambda v: "–" if v is None else (f"+{v:,.0f}" if v > 0 else f"{v:,.0f}")
    generated = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")
    pages: list[str] = []

    def render(tpl: str, path: str, **ctx):
        depth = path.count("/")
        root = "../" * depth if depth else "./"

        def url(p: str = "") -> str:
            if p.endswith((".xml", ".txt", ".css", ".js", ".json")) or p.startswith("static/"):
                return root + p
            if not p:
                return root if pretty_urls else root + "index.html"
            return root + p + ("" if pretty_urls else "index.html")

        canonical = site["url"].rstrip("/") + "/" + path.replace("index.html", "")
        html = env.get_template(tpl).render(
            site=site, ads=config.get("adsense", {}), url=url, root=root, canonical=canonical,
            SIG=SIGNAL_META, nar_by_id=nar_by_id, generated=generated, demo=demo, today=today,
            radar_public=radar_public, admin_path=admin_path, **ctx,
        )
        f = out_dir / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(html, encoding="utf-8")
        pages.append(path.replace("index.html", ""))

    markets = sorted({c["market"] for c in companies})
    render("index.html", "index.html", themes_top=[g for g in themes if g["flow"] == "숫자 확산"][:6], companies=featured, total=len(companies), hot=hot, combo=combo[:24],
           combo_total=len(combo), sig_counts=sig_counts, narratives=narratives_sorted, markets=markets)
    for c in companies:
        render("stock.html", f"stock/{c['id']}/index.html", c=c)
    render("narratives.html", "narrative/index.html", narratives=narratives_sorted)
    for n in narratives:
        render("narrative.html", f"narrative/{n['id']}/index.html", n=n, g=theme_by_nar.get(n["id"]), flow_meta=FLOW_META)
    views = [("all", "전체", "themes/index.html", themes),
             ("narrative", "내 네러티브", "themes/narratives/index.html", [g for g in themes if g["type"] == "narrative"]),
             ("KR", "한국 업종", "themes/kr/index.html", [g for g in themes if g["type"] == "industry" and g["market"] == "KR"]),
             ("US", "미국 업종", "themes/us/index.html", [g for g in themes if g["type"] == "industry" and g["market"] == "US"])]
    for view, label, path, gs in views:
        render("themes.html", path, groups=gs, view=view, view_label=label)
    for g in themes:
        if g["type"] == "industry":
            render("theme.html", f"themes/{g['slug']}/index.html", g=g, flow_meta=FLOW_META)
    render("about.html", "about/index.html")
    render("privacy.html", "privacy/index.html")
    render("404.html", "404.html")
    render("admin.html", f"{admin_path}/index.html", admin=admin)
    pages.pop()  # 관리자 페이지는 sitemap에서 제외

    radar_note = "없음 (주가 데이터 없음)"
    if radar_public:
        if radar:
            (out_dir / "radar").mkdir(exist_ok=True)
            (out_dir / "radar" / "radar.json").write_text(json.dumps(radar, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            radar_note = "공개"
        render("radar.html", "radar/index.html", private=False, src="radar.json")
    else:
        pw = os.environ.get("RADAR_PASSWORD", "")
        rdir = out_dir / admin_path / "radar"
        rdir.mkdir(parents=True, exist_ok=True)
        if radar and pw:
            (rdir / "radar.enc.json").write_text(json.dumps(encrypt(radar, pw)), encoding="utf-8")
            radar_note = "나만 보기(암호화)"
        elif radar:
            radar_note = "RADAR_PASSWORD 없음 → 레이더 미생성"
        render("radar.html", f"{admin_path}/radar/index.html", private=True, src="radar.enc.json")
        pages.pop()

    # SEO / 광고 부속 파일
    base = site["url"].rstrip("/")
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for p in pages:
        if p == "404.html":
            continue
        sm.append(f"  <url><loc>{base}/{p}</loc><lastmod>{today.isoformat()}</lastmod></url>")
    sm.append("</urlset>")
    (out_dir / "sitemap.xml").write_text("\n".join(sm), encoding="utf-8")
    (out_dir / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n")
    ads = config.get("adsense", {})
    if ads.get("enabled") and ads.get("client", "").startswith("ca-pub-"):
        pub = ads["client"].replace("ca-", "")
        (out_dir / "ads.txt").write_text(f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n")
    # 다른 용도(앱·API)로 쓰도록 요약 JSON도 내보냄
    summary = [
        {
            "id": c["id"], "name": c["name"], "market": c["market"], "score": c["score"],
            "signals": c["current_signals"], "narratives": c["narratives"],
            "latest": {k: c["latest"].get(k) for k in ("period", "ocf", "capex", "fcf")} if c["latest"] else None,
        }
        for c in hot
    ]
    (out_dir / "signals.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    # 메인 검색·필터용 (전 종목, 짧은 배열 형식)
    rows = []
    for c in ranked:
        qs = c["quarters"]
        lt = c["latest"] or {}
        rows.append([
            c["id"], c["name"], c["ticker"], c["market"], c["current_signals"], c["narratives"],
            lt.get("fcf"), qs[-2]["fcf"] if len(qs) > 1 else None, c["unit"], lt.get("period"),
            c["score"], [q["fcf"] for q in qs[-8:]], 1 if c["fresh"] else 0,
        ])
    (out_dir / "search.json").write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {"pages": len(pages), "companies": len(companies), "hot": len(hot), "combo": len(combo),
            "radar": radar_note, "priced": asof.get("n", 0)}
