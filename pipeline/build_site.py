"""data/companies/*.json + narratives.yaml → public/ (정적 사이트)."""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime, timezone
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .chart import fcf_chart, sparkline
from .signals import SIGNAL_META, analyze

ROOT = Path(__file__).resolve().parent.parent
STATUS_ORDER = ["증명", "검증", "비약", "가능성", "소멸"]


def load_yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None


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
        c["chart"] = fcf_chart(c["quarters"], c["unit"], max_q=20)
        c["chart_all"] = fcf_chart(c["quarters"], c["unit"], max_q=200) if len(c["quarters"]) > 20 else ""
        c["spark"] = sparkline(c["quarters"])

    ranked = sorted(companies, key=lambda c: (-c["score"], c["name"]))
    hot = [c for c in ranked if c["current_signals"]]
    combo = [c for c in hot if c["narratives"]]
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
            SIG=SIGNAL_META, nar_by_id=nar_by_id, generated=generated, demo=demo, today=today, **ctx,
        )
        f = out_dir / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(html, encoding="utf-8")
        pages.append(path.replace("index.html", ""))

    markets = sorted({c["market"] for c in companies})
    render("index.html", "index.html", companies=ranked, hot=hot, combo=combo, narratives=narratives_sorted, markets=markets)
    for c in companies:
        render("stock.html", f"stock/{c['id']}/index.html", c=c)
    render("narratives.html", "narrative/index.html", narratives=narratives_sorted)
    for n in narratives:
        render("narrative.html", f"narrative/{n['id']}/index.html", n=n)
    render("about.html", "about/index.html")
    render("privacy.html", "privacy/index.html")
    render("404.html", "404.html")
    admin = config.get("admin") or {}
    admin_path = (admin.get("path") or "admin").strip("/")
    render("admin.html", f"{admin_path}/index.html", admin=admin)
    pages.pop()  # 관리자 페이지는 sitemap에서 제외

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
        for c in ranked
    ]
    (out_dir / "signals.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"pages": len(pages), "companies": len(companies), "hot": len(hot), "combo": len(combo)}
