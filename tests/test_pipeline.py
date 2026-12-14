"""python -m pytest tests  (또는 python tests/test_pipeline.py)"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.quarterly import Fact, facts_to_quarters, quarter_label  # noqa: E402
from pipeline.sec import parse_companyfacts  # noqa: E402
from pipeline.signals import analyze  # noqa: E402
from pipeline.dart import _pick  # noqa: E402


def test_ytd_to_quarters_calendar():
    s = date(2025, 1, 1)
    facts = [
        Fact(s, date(2025, 3, 31), 100),
        Fact(s, date(2025, 6, 30), 250),
        Fact(s, date(2025, 9, 30), 330),
        Fact(s, date(2025, 12, 31), 500),
    ]
    q = facts_to_quarters(facts)
    assert list(q.values()) == [100, 150, 80, 170]


def test_restatement_uses_latest_filing():
    s = date(2025, 1, 1)
    facts = [Fact(s, date(2025, 3, 31), 100, "2025-05-01"), Fact(s, date(2025, 3, 31), 90, "2026-05-01")]
    assert facts_to_quarters(facts)[date(2025, 3, 31)] == 90


def test_quarter_label_offset_fiscal_year():
    assert quarter_label(date(2023, 7, 30)) == "2023Q2"   # 엔비디아 FY24 Q2
    assert quarter_label(date(2024, 1, 28)) == "2023Q4"
    assert quarter_label(date(2026, 9, 30)) == "2026Q3"


def test_sec_parse_ytd():
    def u(start, end, val, form="10-Q"):
        return {"start": start, "end": end, "val": val, "form": form, "filed": end}
    facts = {"facts": {"us-gaap": {
        "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
            u("2024-01-29", "2024-04-28", 15_345e6), u("2024-01-29", "2024-07-28", 29_833e6),
            u("2024-01-29", "2024-10-27", 47_462e6), u("2024-01-29", "2025-01-26", 64_089e6, "10-K"),
        ]}},
        "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [
            u("2024-01-29", "2024-04-28", 369e6), u("2024-01-29", "2024-07-28", 346e6 + 369e6),
            u("2024-01-29", "2024-10-27", 1_528e6), u("2024-01-29", "2025-01-26", 3_236e6, "10-K"),
        ]}},
    }}}
    c = parse_companyfacts("TEST", "Test", facts)
    ocf = [q["ocf"] for q in c["quarters"]]
    assert ocf == [15345.0, 14488.0, 17629.0, 16627.0]
    assert [q["period"] for q in c["quarters"]] == ["2024Q1", "2024Q2", "2024Q3", "2024Q4"]
    assert c["quarters"][1]["capex"] == 346.0


def _co(fcfs, ocfs=None, capex=None, opi=None):
    qs = []
    for i, f in enumerate(fcfs):
        o = ocfs[i] if ocfs else f + 100
        cx = capex[i] if capex else o - f
        q = {"period": f"P{i}", "end": f"2026-{(i % 4) * 3 + 3:02d}-28", "ocf": o, "capex": cx, "fcf": f}
        if opi:
            q["op_income"] = opi[i]
        qs.append(q)
    qs[-1]["end"] = "2026-09-30"
    return {"id": "X", "quarters": qs}


def test_signals_from_essay_cases():
    today = date(2026, 12, 14)
    # 삼성SDI 26Q3: -7804, -3242, -5062, -5103, +577
    sdi = analyze(_co([-7804, -3242, -5062, -5103, 577], ocfs=[-2414, 3322, 852, 242, 6634]), today=today)
    assert "turn_positive" in sdi["current_signals"]
    assert any("영업현금 주도" in n["text"] for n in sdi["quality"])
    # 하이닉스 23Q2: -51576 → -6223  (적자 급감)
    hy = analyze(_co([-30000, -51576, -6223]), today=today)
    assert hy["current_signals"] == ["narrowing"]
    # 엔비디아: 2663 → 6059 (퀀텀점프)
    nv = analyze(_co([900, 1200, 1800, 1500, 2663, 6059]), today=today)
    assert "quantum" in nv["current_signals"]


def test_capex_cut_warning():
    today = date(2026, 12, 14)
    c = analyze(_co([-200, -190, 15], ocfs=[40, 50, 45], capex=[240, 240, 30], opi=[-170, -160, -150]), today=today)
    kinds = [n["text"] for n in c["quality"]]
    assert any("CAPEX 축소" in t for t in kinds)
    assert any("영업이익 적자" in t for t in kinds)


def test_dart_pick_by_id_and_name():
    rows = [
        {"sj_div": "CF", "account_id": "-표준계정코드 미사용-", "account_nm": "영업활동으로 인한 현금흐름", "thstrm_amount": "663400000000"},
        {"sj_div": "CF", "account_id": "ifrs-full_PurchaseOfPropertyPlantAndEquipment", "account_nm": "유형자산의 취득", "thstrm_amount": "-605700000000"},
    ]
    assert _pick(rows, {"ifrs-full_CashFlowsFromUsedInOperatingActivities"}, ("영업활동으로인한현금흐름",), ("CF",)) is rows[0]
    assert _pick(rows, {"ifrs-full_PurchaseOfPropertyPlantAndEquipment"}, (), ("CF",)) is rows[1]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
