"""사고 쓰기 화면의 역할 판정이 백엔드 권한과 같은 집합을 쓰는지 고정한다 (P71-F017).

🔴 **화면의 능력과 백엔드의 권한은 다른 판정이다.** 감사(`auditor`) 역할은 사고를 읽을 수
   있지만(`_READ_ROLES`) 쓸 수 없다(`_MANAGE_ROLES`). 화면이 읽기 권한으로 버튼을 열면
   감사 계정이 누르는 모든 조치가 403 이 된다. 웹이 `INCIDENT_MANAGE_ROLES` 를 따로 적어
   두면 백엔드가 역할을 더하거나 뺄 때 화면만 조용히 낡는다.

🔒 대조 대상을 센서가 재구성하지 않는다. 백엔드 집합은 모듈에서 읽고, 웹 집합은 소스에서
   읽는다. 웹이 읽기 역할로 쓰기 버튼을 열지 않는지도 함께 본다.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.infrastructure.api import incidents

_ROOT = Path(__file__).resolve().parents[2]
_CLOSURE_TS = _ROOT / "web" / "lib" / "incident-closure.ts"
_FACT_TAKEOVER_TSX = _ROOT / "web" / "components" / "IncidentFactTakeover.tsx"
_CLOSE_FORM_TSX = _ROOT / "web" / "components" / "IncidentCloseForm.tsx"


def _code(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", source)


def _web_manage_roles() -> set[str]:
    match = re.search(
        r"export const INCIDENT_MANAGE_ROLES[^=]*=\s*\[(?P<body>[^\]]*)\]", _code(_CLOSURE_TS)
    )
    assert match, "INCIDENT_MANAGE_ROLES 를 못 찾았다 — 이름이 바뀌었으면 이 센서도 옮겨라"
    return set(re.findall(r"'([a-z_]+)'", match.group("body")))


def test_web_manage_roles_equal_the_backend_manage_roles() -> None:
    web = _web_manage_roles()
    assert web, "웹 쓰기 역할을 하나도 읽지 못했다 — 추출이 어긋났다"
    assert web == set(incidents._MANAGE_ROLES), (
        f"웹 {sorted(web)} 와 백엔드 {sorted(incidents._MANAGE_ROLES)} 가 갈렸다. "
        "갈리면 화면이 열어 둔 버튼이 403 이거나 닫아 둔 버튼이 쓸 수 있는 사람을 막는다."
    )


def test_the_read_only_role_is_not_a_manage_role() -> None:
    """양성 대조 — 감사는 읽기 집합에만 있다. 이 차이가 있어야 위 대조가 의미가 있다."""
    read_only = set(incidents._READ_ROLES) - set(incidents._MANAGE_ROLES)
    assert read_only == {"auditor"}
    assert read_only.isdisjoint(_web_manage_roles())


def test_both_incident_write_screens_use_the_role_gate_not_their_own_list() -> None:
    """두 쓰기 컴포넌트가 같은 함수를 부른다 — 역할 목록을 파일마다 적지 않는다."""
    for path in (_FACT_TAKEOVER_TSX, _CLOSE_FORM_TSX):
        source = _code(path)
        assert "canManageIncident(" in source, f"{path.name} 이 역할 판정을 부르지 않는다"
        assert not re.search(r"'(owner|store_manager|hq_admin)'", source), (
            f"{path.name} 이 역할 이름을 직접 적는다 — `canManageIncident` 하나만 쓴다"
        )
