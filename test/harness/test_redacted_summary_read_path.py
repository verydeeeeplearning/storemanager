"""정제 요약을 **읽는 경로**가 실제로 이어져 있는지 고정한다 (PLAN_54 C1 Phase 5).

🔴 **저장만 있고 읽기가 없었다.** `POST /api/redacted-summaries` 는 2026-08-17 에 생겼고
   백엔드에도 `GET /v1/redacted-summaries/{id}` 가 실재하는데, **BFF 에 GET 이 없었다.**
   그래서 점주 화면에 보이는 것은 유형 이름과 심각도뿐이었고, 직원이 쓴 문장은 저장돼
   있는데 아무도 못 읽었다.

🔒 이 레포는 *"배선이 있다 ≠ 배선이 돈다"* 를 기록한다 — BFF 60경로가 백엔드에 전부
   실재하는데 프록시 코드는 0회 실행이었다. 그래서 여기서는 **양쪽 끝을 각각** 본다:

     ① 백엔드에 읽기 엔드포인트가 있다
     ② BFF 에 그것을 부르는 라우트가 있다
     ③ 픽스처가 **실물과 같은 키**를 쓴다 — 다르면 E2E 는 초록인데 프로덕션 첫 요청이
        빈 화면이 된다(이 레포의 `feature-views.ts` 키 어긋남 다섯 건이 그 모양이었다)
     ④ 없는 요약이 **200 + resolved:false** 라는 계약이 유지된다
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_BACKEND = _ROOT / "src" / "infrastructure" / "api" / "redacted_summaries.py"
_BFF_READ = _ROOT / "web" / "app" / "api" / "redacted-summaries" / "[summaryId]" / "route.ts"
_BFF_WRITE = _ROOT / "web" / "app" / "api" / "redacted-summaries" / "route.ts"
_READER = _ROOT / "web" / "lib" / "redacted-summary.ts"


# ⚠️ 라우터가 서비스 응답 위에 얹는 키. `return {"status": "ok", **summary}` 이므로
#    실제 JSON 은 서비스 딕셔너리보다 한 칸 넓다. 서비스만 읽고 대조하면 픽스처가
#    `status` 를 빠뜨려도 통과한다.
_ROUTER_ENVELOPE = frozenset({"status"})


def _resolved_true_keys() -> set[str]:
    """`read()` 가 `resolved: True` 로 돌려주는 **딕셔너리 키 전부**를 AST 로 읽는다."""
    tree = ast.parse(_BACKEND.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != "read":
            continue
        for inner in ast.walk(node):
            if not isinstance(inner, ast.Dict):
                continue
            keys = {
                key.value
                for key in inner.keys
                if isinstance(key, ast.Constant) and isinstance(key.value, str)
            }
            # `resolved: True` 를 담은 딕셔너리가 성공 응답이다.
            for key, value in zip(inner.keys, inner.values, strict=True):
                if (
                    isinstance(key, ast.Constant)
                    and key.value == "resolved"
                    and isinstance(value, ast.Constant)
                    and value.value is True
                ):
                    return keys
    return set()


def test_the_backend_read_endpoint_exists() -> None:
    source = _BACKEND.read_text(encoding="utf-8")
    assert '@router.get("/v1/redacted-summaries/{summary_id}")' in source, (
        "백엔드 읽기 엔드포인트가 사라졌다 — BFF 라우트가 502 를 내기 시작한다."
    )


def test_the_bff_has_both_halves() -> None:
    """🔒 쓰기만 있고 읽기가 없던 것이 이 Phase 의 결함이었다."""
    assert _BFF_WRITE.exists(), "저장 라우트가 없다"
    assert _BFF_READ.exists(), (
        "읽기 라우트가 없다 — 저장된 문장을 아무도 못 읽는다. 그것이 이 Phase 이전의 상태다."
    )
    read_source = _BFF_READ.read_text(encoding="utf-8")
    assert "/v1/redacted-summaries/" in read_source, "BFF 가 상류를 부르지 않는다"
    assert "export async function GET" in read_source


def test_the_fixture_uses_the_same_keys_as_the_real_response() -> None:
    """🔴 픽스처가 실물과 다른 키를 쓰면 E2E 는 초록인데 프로덕션 첫 요청이 빈 화면이다."""
    backend_keys = _resolved_true_keys() | set(_ROUTER_ENVELOPE)
    assert backend_keys, "백엔드 성공 응답 키를 읽지 못했다 — 센서가 공허하다"

    source = _BFF_READ.read_text(encoding="utf-8")
    # ⚠️ 정규식으로 `NextResponse.json({ … })` 를 찾으면 **파일의 첫 번째** 호출부터
    #    긁어 422 응답의 `detail` 까지 섞여 들어온다(실제로 그랬다). `resolved: true` 가
    #    있는 자리에서 **뒤로 되짚어** 그 객체만 잡는다.
    marker = source.index("resolved: true")
    open_brace = source.rindex("NextResponse.json({", 0, marker) + len("NextResponse.json({")
    close_brace = source.index("});", marker)
    fixture_keys = set(
        re.findall(
            r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:", source[open_brace:close_brace], re.MULTILINE
        )
    )
    assert "resolved" in fixture_keys, "픽스처 키 추출이 죽었다 — 센서가 공허하다"

    missing = backend_keys - fixture_keys
    assert not missing, (
        f"픽스처에 없는 실제 응답 키: {sorted(missing)}. 화면이 그 키를 읽기 시작하면 "
        f"E2E 에서는 보이는데 실물에서는 안 보이거나, 그 반대가 된다."
    )
    invented = fixture_keys - backend_keys
    assert not invented, f"픽스처가 실물에 없는 키를 만든다: {sorted(invented)}"


def test_absent_is_two_hundred_not_four_oh_four() -> None:
    """🔒 계약이 바뀌면 화면의 3상태 판별이 통째로 틀어진다.

    없는 요약을 404 로 주면 존재 여부가 상태코드로 새어 나가고(PLAN_50 D-4), 화면은
    "요약 없음"과 "읽기 실패"를 구별하지 못한다 — 저장소가 생기기 전 에이전트가 만든
    참조가 **전부** dangling 이라, 그때 정상 사고가 통째로 고장으로 보인다.
    """
    backend = _BACKEND.read_text(encoding="utf-8")
    # 자리는 **둘**이다 — id 가 UUID 가 아닐 때, 행이 없을 때. 역할 위반은 여기로
    # 떨어지지 않고 `PermissionDenied` 로 나간다(403). 그 셋을 뭉뚱그려 세면 인가가
    # 사라져도 이 검사가 통과한다.
    assert backend.count('{"resolved": False, "id": summary_id}') == 2, (
        f"미해결 응답 자리가 2곳(UUID 아님·행 없음)이 아니라 "
        f"{backend.count('{"resolved": False, "id": summary_id}')}곳이다 — 계약이 "
        f"바뀌었으면 `parseRedactedSummary` 의 3상태 판별을 함께 확인하라."
    )
    assert "raise PermissionDenied" in backend, (
        "역할 위반이 더 이상 403 이 아니다 — 인가가 `resolved:false` 뒤로 숨었는지 확인하라."
    )

    reader = _READER.read_text(encoding="utf-8")
    # 🔒 `status !== 200` 만 보고 갈라면 `resolved:false` 가 성공으로 떨어진다.
    assert "data.resolved !== true" in reader, (
        "웹이 본문의 `resolved` 를 보지 않는다 — 없는 요약이 빈 인용구로 그려진다."
    )
