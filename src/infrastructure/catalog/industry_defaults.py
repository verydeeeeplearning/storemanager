"""업종 기본값 카탈로그 어댑터 — JSON 파일을 읽는다 (PLAN_61 Phase 6.8).

🔒 **카탈로그가 여기 있는 이유.** 도메인은 `IndustryDefaultsPort` 만 알고, 값이 어디에
어떤 형식으로 있는지는 이 어댑터가 안다. 값이 파이썬 리터럴이면 업종을 늘릴 때마다
코드를 고쳐야 하고, 그러면 도메인 지식을 바꿀 수 있는 사람이 개발자뿐이 된다.

⚠️ **파일은 `src/` 안에 있고 그래서 실행체 digest 에 들어간다**(2026-08-31 확인).
그것이 옳다 — 카탈로그가 바뀌면 판정이 바뀌므로 실행체가 달라진 것이 맞다. 다만 로컬
데모·리허설은 핀을 갱신해야 한다(`reset_demo_runs.py`·`reset_live_e2e.py` 가 이미 한다).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from src.domain.value_objects.industry_default import IndustryDefault

_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "industry_defaults"


@lru_cache(maxsize=1)
def _catalog() -> dict[str, tuple[IndustryDefault, ...]]:
    """디스크를 한 번만 읽는다. 🔒 파일은 배포 시점에 고정이라 재읽을 이유가 없다."""
    out: dict[str, tuple[IndustryDefault, ...]] = {}
    for path in sorted(_DATA_DIR.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        industry = str(raw["industry"])
        if industry != path.stem:
            # 🔴 파일명과 내용이 어긋나면 **둘 중 무엇이 진짜인지** 아무도 모른다.
            #    조용히 한쪽을 고르지 않는다.
            raise ValueError(f"카탈로그 파일명과 industry 가 다르다: {path.name} vs {industry!r}")
        items: list[IndustryDefault] = []
        for plan in raw["plans"]:
            operation_kind = str(plan["operation_kind"])
            for item in plan["items"]:
                items.append(
                    IndustryDefault(
                        industry=industry,
                        operation_kind=operation_kind,
                        item_id=str(item["item_id"]),
                        label=str(item["label"]),
                        required_role=str(item["required_role"]),
                        due_offset_minutes=int(item["due_offset_minutes"]),
                        severity_on_miss=str(item["severity_on_miss"]),
                        allowed_evidence_kinds=tuple(item["allowed_evidence_kinds"]),
                        minimum_evidence_count=int(item["minimum_evidence_count"]),
                        privacy_class=str(item["privacy_class"]),
                    )
                )
        out[industry] = tuple(items)
    return out


class JsonIndustryDefaults:
    """`IndustryDefaultsPort` 구현. 데이터 파일 하나가 업종 하나다."""

    def supported_industries(self) -> tuple[str, ...]:
        return tuple(sorted(_catalog()))

    def load(self, industry: str) -> tuple[IndustryDefault, ...]:
        """🔴 모르는 업종은 **빈 튜플**이다 — 예외가 아니다.

        기준이 0인 것이 이 제품의 정상 상태(M0)이므로, 여기서 예외를 던지면 아직
        카탈로그가 없는 업종의 매장 등록이 통째로 fail-closed 된다.
        """
        return _catalog().get(industry, ())
