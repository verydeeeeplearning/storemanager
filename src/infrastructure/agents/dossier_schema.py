"""조사 초안의 구조화 출력 스키마 — **도메인에서 파생한다** (PLAN_60 P1.3).

`schemas.py`(판정 후보)와 같은 규칙이다: 손으로 적으면 도메인이 바뀔 때 조용히 어긋난다.

## 🔒 왜 `DossierArtifact` 전체가 아닌가

모델이 채우는 것과 **권위가 채우는 것**을 가른다. `policy_snapshot_ref`·`content_ref`
같은 필드를 모델에게 맡기면 그것은 *"모델이 자기 권위를 서술한다"* 는 뜻이 된다 —
`content_ref` 는 우리가 Storage 에 넣고 나서야 정해지고, `policy_snapshot_ref` 는 job 에
얼어붙은 핀이다. 모델이 낸 값을 그 자리에 쓰면 감사 근거가 모델 산출물이 된다.

## ⚠️ 이 분류는 스스로를 셀 수 없다

`DossierArtifact` 에 필드가 하나 늘면 두 목록 중 어디에도 없게 되고, **그것을 아무도
알려 주지 않는다**(`[[sync-list-cannot-count-itself]]`). 그래서 아래 두 튜플의 합집합이
엔티티의 필수 필드와 **정확히 같은지**를 `test_dossier_schema.py` 가 고정한다 — 필드를
더하면 분류를 강제로 하게 된다.
"""

from __future__ import annotations

from dataclasses import MISSING, fields
from typing import Any

from src.domain.entities.grant_dossier import DossierArtifact

EVIDENCE_PREFIXES: tuple[str, ...] = ("safe-fact:", "document:approved:")
"""근거 참조로 허용되는 접두사. `DossierArtifact.__post_init__` 가 강제하는 것과 같은 값.

⚠️ 여기서 이 값을 **파생시키지 못한다** — 엔티티가 `_ref(..., prefixes=(...))` 호출
인자로 들고 있어 읽을 수 있는 표면이 없다. 그래서 스키마 테스트가 실제 엔티티 생성으로
두 값이 같은 뜻인지를 확인한다(문자열 대조가 아니라 **행동 대조**).
"""

MODEL_AUTHORED: tuple[str, ...] = (
    "field_evidence_map",
    "citations",
    "unresolved_conflicts",
)
"""모델이 채우는 것 — 요건 항목↔근거 매핑, 공식 인용, 미해소 충돌."""

AUTHORITY_OWNED: tuple[str, ...] = (
    "version",
    "content_ref",
    "schema_version",
    "policy_snapshot_ref",
)
"""권위가 채우는 것 — 케이스 버전·Storage 참조·스키마 버전·정책 스냅샷 핀.

🔒 모델에게 묻지 않는다. `content_ref` 는 저장 **후에** 정해지고 나머지 셋은 job row 에
이미 얼어붙어 있다.
"""


def _required_field_names(entity: type) -> tuple[str, ...]:
    """기본값이 없는 필드 = 필수 필드 (`schemas.py` 와 같은 규칙)."""
    return tuple(
        f.name for f in fields(entity) if f.default is MISSING and f.default_factory is MISSING
    )


DOSSIER_REQUIRED_FIELDS: tuple[str, ...] = _required_field_names(DossierArtifact)


def build_dossier_draft_schema() -> dict[str, Any]:
    """조사 초안의 `response_format` 스키마.

    🥇 **빈 배열을 허용한다 — `unresolved_conflicts` 만.** 근거 매핑과 인용은 비면 초안이
    아니므로 `minItems: 1` 이고, 충돌은 없는 것이 정상이다. 이 비대칭이 곧
    *"근거 없이 통과하지 못한다"* 는 도메인 규칙의 스키마 표현이다.
    """
    return {
        "type": "object",
        "title": "MON03DossierDraft",
        "description": (
            "공고 요건 항목마다 admitted 된 근거를 매핑한 신청서류 초안. "
            "주어진 사실과 참조만 사용하고, 근거가 없는 항목은 비워 두고 미해소로 남긴다."
        ),
        "properties": {
            "field_evidence_map": {
                "type": "array",
                "minItems": 1,
                "description": "요건 항목마다 근거 하나. 항목 이름은 중복될 수 없다.",
                "items": {
                    "type": "object",
                    "properties": {
                        "field": {
                            "type": "string",
                            "description": (
                                "공고 요건 항목의 식별자. 근거 fact.text가 JSON 객체이면 "
                                "그 객체의 키를 그대로 쓴다(예: employee_count). "
                                "한국어 표시명으로 번역하거나 키를 바꾸지 않는다."
                            ),
                        },
                        "evidence_ref": {
                            "type": "string",
                            "description": (
                                "그 항목을 뒷받침하는 근거 참조. "
                                f"{' 또는 '.join(EVIDENCE_PREFIXES)} 로 시작해야 한다. "
                                "주어진 참조 중에서만 고르고 지어내지 않는다."
                            ),
                        },
                    },
                    "required": ["field", "evidence_ref"],
                    "additionalProperties": False,
                },
            },
            "citations": {
                "type": "array",
                "minItems": 1,
                "description": "공식 출처 URL. 절대 http(s) 주소만.",
                "items": {"type": "string", "description": "공식 출처의 절대 URL."},
            },
            "unresolved_conflicts": {
                "type": "array",
                "description": (
                    "근거끼리 어긋나거나 요건을 채우지 못한 항목. "
                    "숨기지 말고 남긴다 — 빈 배열이 정상일 수 있다."
                ),
                "items": {"type": "string", "maxLength": 500},
            },
        },
        "required": list(MODEL_AUTHORED),
        "additionalProperties": False,
    }


DOSSIER_DRAFT_SCHEMA: dict[str, Any] = build_dossier_draft_schema()
