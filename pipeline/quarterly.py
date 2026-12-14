"""누적(YTD) 재무 수치를 분기 단위로 바꾸는 공통 로직.

현금흐름표는 한국(DART)·미국(SEC) 모두 분기보고서에 '연초부터 누적'으로 나온다.
  Q1 = 3개월 누적 그대로
  Q2 = 6개월 누적 - 3개월 누적
  Q3 = 9개월 누적 - 6개월 누적
  Q4 = 연간 - 9개월 누적
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass
class Fact:
    start: date
    end: date
    val: float
    filed: str = ""

    @property
    def days(self) -> int:
        return (self.end - self.start).days


def quarter_label(end: date) -> str:
    """분기말 날짜 → 'YYYYQn' (달력 기준).

    회계연도가 1월 말에 끝나는 엔비디아 같은 회사도 가장 가까운 달력 분기로 맞춘다.
    (2023-07-30 → 2023Q2, 2024-01-28 → 2023Q4)
    """
    d = end - timedelta(days=45)
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


def is_quarter(days: int) -> bool:
    return 80 <= days <= 100


def facts_to_quarters(facts: list[Fact]) -> dict[date, float]:
    """기간이 섞인 사실값 목록 → {분기말: 분기값}.

    같은 (start, end)가 여러 번 나오면(정정공시) 가장 늦게 제출된 값을 쓴다.
    """
    by_period: dict[tuple[date, date], Fact] = {}
    for f in facts:
        key = (f.start, f.end)
        if key not in by_period or f.filed >= by_period[key].filed:
            by_period[key] = f

    out: dict[date, float] = {}
    # 1) 3개월짜리 값은 그대로 사용
    for (s, e), f in by_period.items():
        if is_quarter(f.days):
            out[e] = f.val

    # 2) 누적값끼리 빼서 나머지 분기 채우기
    by_start: dict[date, list[Fact]] = {}
    for f in by_period.values():
        by_start.setdefault(f.start, []).append(f)
    for start, group in by_start.items():
        group.sort(key=lambda x: x.end)
        for i, longer in enumerate(group):
            if longer.end in out or longer.days <= 100:
                continue
            for shorter in reversed(group[:i]):
                if is_quarter((longer.end - shorter.end).days):
                    out[longer.end] = longer.val - shorter.val
                    break
    return dict(sorted(out.items()))
