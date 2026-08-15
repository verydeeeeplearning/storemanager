"""Langfuse 실험에 실리는 데이터셋 아이템의 형태 (PLAN_46 Phase 8.3).

## 이 파일이 있는 이유

`run_experiment(data=...)`는 **실제 아이템**을 싣는다(8.0a 정정, 설치본 실측).
그러니 "아이템이 무엇일 수 있는가"가 곧 국외이전·PII 노출 표면이다.

이 레포는 이미 답을 갖고 있었다 — 평가 데이터는 **참조만** 든다:

- `GoldenTrajectoryCase`: `input_ref`·`expected_output_ref`가 `sha256:...`
- `eval_promotion._dataset_item`: *"Metadata only: eval examples and the redacted
  snapshot never leave storage"*
- `eval_golden_cases` 스키마: `CHECK (input_ref LIKE '%:%' AND input_ref !~ '[[:space:]]')`

채점은 **서버가 저장소에서 원문을 꺼내** 한다. 원문은 경계를 넘지 않는다.
여기서 하는 일은 그 형태를 어댑터 입구에서 **강제**하는 것뿐이다.

## 왜 `Sequence[Any]`로는 부족했나

`DatasetLoader`의 원래 계약은 `Callable[[str], Sequence[Any]]`였고,
"redaction 통과분만 돌려줘야 한다"는 약속은 docstring에만 있었다.
`Any`는 무엇이든 통과시킨다 — 이 세션에서 반복해 만난 결함 형태다
(`AlwaysGrounded`·`ConsoleNotifier`·`InMemoryStore`). **자리가 있으면 언젠가 채워진다.**

그래서 키 집합을 닫는다. 자유 텍스트를 담을 자리가 없으면 원문이 실릴 수 없다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, Final

from src.domain.errors import InvalidValue
from src.domain.services.observability import REQUIRED_SPAN_NAMES

_ITEM_KEYS: Final = frozenset({"case_key", "input_ref", "expected_output_ref", "required_events"})
"""닫힌 키 집합. 여기 없는 키는 거절한다 — 내용이 탈 자리를 만들지 않는다."""

_REF_KEYS: Final = ("input_ref", "expected_output_ref")

_CASE_KEY = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
"""식별자 형태. 문장이 들어오면 그건 식별자가 아니라 내용이다."""

_SPAN_VOCABULARY: Final = frozenset(REQUIRED_SPAN_NAMES)


def _require_ref(value: Any, *, field: str, case_key: str) -> str:
    """`eval_golden_cases`의 CHECK 제약과 같은 규칙 — ':' 포함, 공백 없음."""
    if not isinstance(value, str) or ":" not in value or any(ch.isspace() for ch in value):
        raise InvalidValue(
            f"golden item {case_key!r} field {field!r} must be an opaque reference "
            "(예: 'sha256:<digest>') — 원문은 경계를 넘지 않는다"
        )
    return value


def _require_events(value: Any, *, case_key: str) -> list[str]:
    if not isinstance(value, (tuple, list)) or not value:
        raise InvalidValue(
            f"golden item {case_key!r} required_events must be a non-empty sequence — "
            "요구 이벤트가 없으면 어떤 궤적이든 '완주'로 읽힌다"
        )
    unknown = [event for event in value if event not in _SPAN_VOCABULARY]
    if unknown:
        raise InvalidValue(
            f"golden item {case_key!r} has unknown span names {unknown!r} — "
            "required_events는 REQUIRED_SPAN_NAMES 어휘이지 자유 문자열이 아니다"
        )
    return [str(event) for event in value]


def _require_case_key(raw: Any) -> str:
    if not isinstance(raw, str) or not _CASE_KEY.match(raw):
        raise InvalidValue(
            f"golden item case_key {raw!r} must be a slug matching {_CASE_KEY.pattern} — "
            "문장이 들어오면 그것은 식별자가 아니라 내용이다"
        )
    return raw


def require_ref_only(items: Sequence[Any]) -> tuple[dict[str, Any], ...]:
    """실험에 실을 아이템을 검증하고 SDK가 직렬화할 수 있는 형태로 정규화한다.

    🔒 이 함수를 지나지 않은 아이템은 경계를 넘지 못한다(`LangfuseExperimentClient`가
    항상 호출한다). 통과 조건은 셋이다 — 닫힌 키 집합·참조 형태·관측 어휘.
    """
    if not items:
        raise InvalidValue(
            "golden dataset produced no items — "
            "빈 데이터셋으로 돌린 실험이 '통과'로 읽히면 게이트가 무의미해진다"
        )
    normalized: list[dict[str, Any]] = []
    for index, raw in enumerate(items):
        if not isinstance(raw, Mapping):
            raise InvalidValue(
                f"golden item #{index} must be a mapping, got {type(raw).__name__} — "
                "형태가 열려 있으면 무엇이든 실린다"
            )
        keys = set(raw)
        if extra := sorted(keys - _ITEM_KEYS):
            raise InvalidValue(
                f"golden item #{index} has unexpected keys {extra!r} — "
                "자유 텍스트를 담을 자리를 열지 않는다(PLAN_46 Phase 8.3)"
            )
        if missing := sorted(_ITEM_KEYS - keys):
            raise InvalidValue(
                f"golden item #{index} is missing {missing!r} — "
                "반쪽 아이템은 무엇을 비교했는지 말해주지 못한다"
            )
        case_key = _require_case_key(raw["case_key"])
        item: dict[str, Any] = {"case_key": case_key}
        for field in _REF_KEYS:
            item[field] = _require_ref(raw[field], field=field, case_key=case_key)
        item["required_events"] = _require_events(raw["required_events"], case_key=case_key)
        normalized.append(item)
    return tuple(normalized)


def to_experiment_items(items: Sequence[Any]) -> tuple[dict[str, Any], ...]:
    """검증된 ref-only 아이템 → Langfuse `LocalExperimentItem` 형태.

    ## 왜 매핑이 필요한가 (2026-08-15 실 인스턴스 실측)

    SDK의 `LocalExperimentItem`은 키가 `input`·`expected_output`·`metadata`로 **고정**돼
    있다. 우리 형태(`case_key`·`input_ref`·…)를 그대로 넣으면 SDK가 조용히 버린다:

        Item 0 failed: Experiment Item is missing input. Skipping item.
        item_results: 0   ← **예외 없이** 빈 결과

    이건 이 세션 내내 쫓던 결함 형태다 — 실험이 "성공"했는데 아무것도 안 돌았고,
    점수가 0건이면 "실패가 없다"로 읽힌다. 형태를 맞춰 보내고,
    보낸 개수와 돌아온 개수가 다르면 `LangfuseExperimentClient`가 **거절**한다.

    🔒 참조-only 성질은 그대로다: `input`·`expected_output`에는 `sha256:` 참조만 들어가고,
    `metadata`에는 슬러그(`case_key`)와 관측 어휘(`required_events`)만 들어간다.
    원문이 실릴 자리는 여전히 없다.
    """
    return tuple(
        {
            "input": item["input_ref"],
            "expected_output": item["expected_output_ref"],
            "metadata": {
                "case_key": item["case_key"],
                "required_events": item["required_events"],
            },
        }
        for item in require_ref_only(items)
    )
