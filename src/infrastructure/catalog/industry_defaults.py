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
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from src.domain.value_objects.industry_default import IndustryDefault

_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "industry_defaults"


def _key(value: str) -> str:
    """조회 키. 🔒 `stores.biz_type` 은 사람이 넣은 값이라 공백·대소문자가 흔들린다."""
    return value.strip().casefold()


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


@lru_cache(maxsize=1)
def _alias_index() -> dict[str, str]:
    """별칭 -> 정본. 🔴 **제품이 쓰는 값이 정본과 다르다.**

    `stores.biz_type` 에 실제로 들어가는 값은 한글(`'카페'`)이고 카탈로그 파일명은
    `cafe.json` 이다. 이어 주지 않으면 부트스트랩이 **조용히 아무것도 안 심고**, 그
    증상은 오류가 아니라 *"기준이 아직 없습니다"* 라 정상 저하와 구별되지 않는다
    ([[zero-firings-looks-like-idle]]).

    🔒 별칭은 **데이터 파일**이 소유한다 — 코드에 박으면 업종을 늘릴 때 개발자가 필요하다.
    """
    index: dict[str, str] = {}
    for path in sorted(_DATA_DIR.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        industry = str(raw["industry"])
        for name in (industry, *(str(a) for a in raw.get("aliases", ()))):
            owner = index.setdefault(_key(name), industry)
            if owner != industry:
                # 🔴 두 업종이 같은 별칭을 주장하면 **어느 쪽이 이기는지 아무도 모른다.**
                raise ValueError(f"업종 별칭이 겹친다: {name!r} <- {owner!r}, {industry!r}")
    return index


@dataclass(frozen=True)
class IndustryOption:
    """등록 화면이 고를 수 있는 업종 하나 (P71-F052).

    🔒 `value` 는 카탈로그의 정본 이름이고 `label` 은 화면에 적는 한국어 이름이다. 화면이
    업종 목록을 따로 들고 있으면 카탈로그에 업종이 늘어도 화면은 알지 못한다.
    """

    value: str
    label: str


@lru_cache(maxsize=1)
def _options() -> tuple[IndustryOption, ...]:
    """업종 파일마다 선택지 하나. 🔒 라벨은 데이터 파일이 소유한다.

    `label` 이 없으면 첫 별칭, 그것도 없으면 정본 이름을 쓴다. 라벨이 비어 화면에 빈 선택지가
    나오는 일은 없어야 한다.
    """
    options: list[IndustryOption] = []
    for path in sorted(_DATA_DIR.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        industry = str(raw["industry"])
        aliases = [str(alias) for alias in raw.get("aliases", ())]
        label = str(raw.get("label") or (aliases[0] if aliases else industry))
        options.append(IndustryOption(value=industry, label=label))
    return tuple(options)


class JsonIndustryDefaults:
    """`IndustryDefaultsPort` 구현. 데이터 파일 하나가 업종 하나다."""

    def supported_industries(self) -> tuple[str, ...]:
        return tuple(sorted(_catalog()))

    def options(self) -> tuple[IndustryOption, ...]:
        """등록 화면의 업종 선택지. 🔒 `supported_industries()` 와 같은 파일에서 나온다."""
        return _options()

    def load(self, industry: str) -> tuple[IndustryDefault, ...]:
        """🔴 모르는 업종은 **빈 튜플**이다 — 예외가 아니다.

        기준이 0인 것이 이 제품의 정상 상태(M0)이므로, 여기서 예외를 던지면 아직
        카탈로그가 없는 업종의 매장 등록이 통째로 fail-closed 된다.
        """
        canonical = _alias_index().get(_key(industry))
        return _catalog().get(canonical, ()) if canonical else ()
