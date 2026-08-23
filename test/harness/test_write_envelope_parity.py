"""화면이 **성공을 성공으로 읽는가** — 쓰기 응답 봉투 대조 (PLAN_54 x1).

## 왜 이 센서인가

`test_bff_backend_path_parity.py` 는 첫 줄부터 자기 한계를 적어 뒀다 — *"경로 **존재**만
본다. 스키마·권한·**응답 형태는 보지 않는다**."* 그 틈으로 결함이 하나 빠져나갔다.

이 레포의 쓰기 응답은 봉투가 **두 종류**다.

- 대부분(`IncidentMutationDTO`·`CustomerCaseMutationDTO` …)은 `{"item": …}`
- 기능 봉투(`FeatureEnvelopeDTO` 파생 — 준비실 7경로·점검 세션 8경로)는 `{"data": …}`

그런데 성공 판정 함수는 **하나**였고 그것이 `item` 만 봤다. 준비실 화면 두 장이 그것을
그대로 재사용하면서, 백엔드가 201 로 만들어 놓은 준비실을 화면은 *"기록하지 못했습니다.
잠시 후 다시 시도해 주세요"* 로 표시했다. 그리고 그 "잠시 후" 는 오지 않는다 — 생성은
`request_hash` 로 멱등이라 다시 눌러도 같은 200 이 온다. **만들어지는데 아무도 들어갈 수
없는 방**이 됐다(실측 2026-08-23).

## 이 센서가 고정하는 사실

1. `{data}` 봉투를 쓰는 백엔드 쓰기 라우트의 **모델 목록**(등재). 새 기능 봉투 쓰기가
   생기면 여기서 실패하고, 실패 메시지가 웹 쪽에 서술자를 선언하라고 말한다.
2. 웹이 선언한 서술자(`DOSSIER_ENVELOPE`·`INCIDENT_ENVELOPE`)가 **그 백엔드 사실과 같은가.**
3. 준비실 화면이 `{item}` 판정기를 **다시 쓰지 않는가**(재발 가드).
4. `writeOutcome` 의 `envelope` 에 **기본값이 없는가** — 기본값이 있으면 새 호출자는
   고르지 않고도 컴파일되고, 고르지 않은 것과 맞게 고른 것이 코드에서 구별되지 않는다
   ([[hard-fail-default-needs-a-supplier]]).

## 이 센서가 대신하지 못하는 것

`response_model`/반환 애노테이션에서 **정적으로** 읽는다. `dict[str, object]` 를 반환하고
본문에서 `{"status": …, "item": …}` 를 만드는 라우트(`/v1/control/consents` 가 그렇다)는
여기서 `unknown` 이다 — 모른다는 뜻이지 봉투가 없다는 뜻이 아니다. 그 자리는 웹 유닛
테스트가 실제 모양으로 stub 해서 지킨다(`GrantDossierStart.test.tsx`).
"""

from __future__ import annotations

import ast
import re
from functools import lru_cache
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_API = _ROOT / "src" / "infrastructure" / "api"
_WEB = _ROOT / "web"

_WRITE_METHODS = frozenset({"post", "put", "patch"})

#: `{data}` 봉투로 응답하는 쓰기 라우트의 모델 → 그 계열의 상류 경로 접두사.
#:
#: 🔒 목록이 아니라 **모델 이름**으로 등재한다. 라우트 단위로 적으면 15줄이 되고 경로가
#:    하나 늘 때마다 머지 소음이 되어 목록이 죽는다. 모델은 봉투를 정하는 그 자리이고,
#:    새 기능 봉투가 생길 때만 늘어난다.
_DATA_ENVELOPE_MODELS = {
    "GrantDossierFeatureEnvelopeDTO": "/v1/grants/",
    "OperationSessionFeatureEnvelopeDTO": "/v1/operations/sessions",
    "OperationTemplateFeatureEnvelopeDTO": "/v1/operations/templates",
    "OperationNotificationPreviewFeatureEnvelopeDTO": "/v1/operations/sessions/",
    "VacancyEnvelopeDTO": "/v1/vacancies/",
}

#: 웹이 선언한 서술자 → (파일, 상수명, 그 계열의 상류 경로 접두사).
_WEB_DESCRIPTORS = {
    "dossier": (_WEB / "lib" / "dossier-actions.ts", "DOSSIER_ENVELOPE", "/v1/grants/dossiers"),
    "incident": (_WEB / "lib" / "incident-closure.ts", "INCIDENT_ENVELOPE", "/v1/incidents/"),
}

#: 점검 세션 화면이 읽는 lib. 🔒 이름을 틀리면 아래 열거가 **비어서** 대조가 공허해진다 —
#:    처음에 `operation-routes`(BFF 쪽 모듈)로 적었다가 0장이 나왔다.
_OPERATION_SESSION_LIB = "operation-session"

_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"^\s*//.*$", re.M)


def _ts_source(path: Path) -> str:
    """🔒 주석을 걷어낸 소스. 이 레포의 주석 밀도에서 문자열 검사는 **주석에 헛맞는다**."""

    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", path.read_text(encoding="utf-8")))


# ── 백엔드: 쓰기 라우트 → 응답 모델 → 봉투 ─────────────────────────────────────


@lru_cache(maxsize=1)
def _api_classes() -> dict[str, tuple[tuple[str, ...], frozenset[str]]]:
    """api 모듈 전체의 `class 이름 → (기반 클래스, 선언한 필드)`."""

    table: dict[str, tuple[tuple[str, ...], frozenset[str]]] = {}
    for module in sorted(_API.rglob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            bases = tuple(
                base.id if isinstance(base, ast.Name) else ast.unparse(base) for base in node.bases
            )
            fields = frozenset(
                statement.target.id
                for statement in node.body
                if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name)
            )
            table[node.name] = (bases, fields)
    return table


def _envelope(model: str | None) -> str:
    """모델 이름 → `'item'` · `'data'` · `'unknown'`. 기반 클래스를 따라 올라간다."""

    if model is None:
        return "unknown"
    seen: set[str] = set()
    queue = [model]
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        entry = _api_classes().get(name)
        if entry is None:
            continue
        bases, fields = entry
        if "item" in fields:
            return "item"
        if "data" in fields:
            return "data"
        queue.extend(bases)
    return "unknown"


@lru_cache(maxsize=1)
def _write_routes() -> tuple[tuple[str, str, str], ...]:
    """`(HTTP 메서드, 상류 경로, 응답 모델 이름 또는 '')`.

    ⚠️ `response_model=` 이 없으면 **함수 반환 애노테이션**을 본다 — 이 레포의 라우트
       절반이 그 형태다. 하나만 보면 재고가 반토막 나고, 그 상태에서도 아래 대조는
       조용히 통과한다([[grep-shaped-conclusions]]).
    """

    routes: list[tuple[str, str, str]] = []
    for module in sorted(_API.rglob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call):
                    continue
                function = decorator.func
                method = function.attr if isinstance(function, ast.Attribute) else None
                if method not in _WRITE_METHODS:
                    continue
                if not decorator.args or not isinstance(decorator.args[0], ast.Constant):
                    continue
                path = str(decorator.args[0].value)
                model = next(
                    (
                        ast.unparse(keyword.value)
                        for keyword in decorator.keywords
                        if keyword.arg == "response_model"
                    ),
                    None,
                )
                if model is None and node.returns is not None:
                    model = ast.unparse(node.returns)
                routes.append((method, path, model or ""))
    return tuple(routes)


def _routes_with_envelope(kind: str) -> tuple[tuple[str, str, str], ...]:
    return tuple(route for route in _write_routes() if _envelope(route[2] or None) == kind)


def _backend_envelope_for(prefix: str) -> set[str]:
    """상류 경로 접두사에 걸리는 쓰기 라우트들의 봉투 집합."""

    return {
        _envelope(model or None) for _, path, model in _write_routes() if path.startswith(prefix)
    }


# ── 양성 대조 ─────────────────────────────────────────────────────────────────


def test_the_route_inventory_is_not_empty() -> None:
    """🔒 열거가 비면 아래 대조가 전부 **공허하게** 통과한다."""

    routes = _write_routes()
    assert len(routes) >= 100, f"쓰기 라우트 열거가 {len(routes)}건으로 줄었다 — 스캐너를 의심하라"
    assert len(_api_classes()) >= 200, "api 클래스 표가 비었다"


def test_the_resolver_distinguishes_the_two_envelopes() -> None:
    """🔒 판정기가 한 값만 돌려주면 대조는 통과하면서 아무것도 검사하지 않는다."""

    assert _envelope("IncidentMutationDTO") == "item"
    assert _envelope("GrantDossierFeatureEnvelopeDTO") == "data"
    # 상속으로만 `data` 를 받는 경우도 따라 올라가야 한다.
    assert _envelope("OperationSessionFeatureEnvelopeDTO") == "data"
    assert _envelope("StoreDTO") == "unknown"
    assert len(_routes_with_envelope("item")) >= 15, "`item` 라우트가 사라졌다면 스캐너가 틀렸다"


# ── 1. 백엔드 사실: `{data}` 봉투 계열은 등재돼 있다 ───────────────────────────


def test_every_data_envelope_write_route_is_registered() -> None:
    """새 기능 봉투 쓰기가 생기면 **여기서 멈춘다.**

    🔒 멈추는 것이 목적이다. 화면 쪽 서술자를 안 고르면 그 화면은 성공을 실패로 읽는데,
       그 실패는 200 위에서 일어나므로 어떤 로그에도 남지 않는다.
    """

    found = {model for _, _, model in _routes_with_envelope("data")}
    assert found == set(_DATA_ENVELOPE_MODELS), (
        f"`{{data}}` 봉투 쓰기 모델이 바뀌었다: {sorted(found)} != "
        f"{sorted(_DATA_ENVELOPE_MODELS)}. 이 표를 갱신하고, 그 계열을 부르는 웹 화면이 "
        "`writeOutcome(..., 'data')` 를 쓰는지 확인하라."
    )
    for _, path, model in _routes_with_envelope("data"):
        prefix = _DATA_ENVELOPE_MODELS[model]
        assert path.startswith(prefix), f"{model} 이 등재된 계열({prefix}) 밖의 {path} 에 붙었다"


# ── 2. 웹이 선언한 서술자가 백엔드와 같은가 ───────────────────────────────────


def _declared(path: Path, name: str) -> str | None:
    match = re.search(
        rf"const\s+{re.escape(name)}\s*:\s*WriteEnvelope\s*=\s*'(?P<kind>item|data)'",
        _ts_source(path),
    )
    return match.group("kind") if match else None


def test_the_web_declares_the_envelope_the_backend_actually_sends() -> None:
    for family, (path, name, prefix) in _WEB_DESCRIPTORS.items():
        declared = _declared(path, name)
        assert declared is not None, f"{family}: {path.name} 에 `{name}: WriteEnvelope` 선언이 없다"
        backend = _backend_envelope_for(prefix)
        assert backend, f"{family}: 백엔드에 {prefix} 쓰기 라우트가 없다 — 접두사를 확인하라"
        # ⚠️ `unknown` 은 **모른다**는 뜻이지 봉투가 없다는 뜻이 아니다(모듈 머리말).
        #    그래서 정확 일치를 요구하지 않는다 — 대신 **반대 봉투가 섞여 있지 않은가**를
        #    묻는다. 그것이 이 대조가 실제로 지키려는 사실이다.
        other = "data" if declared == "item" else "item"
        assert declared in backend, (
            f"{family}: 웹은 '{declared}' 라고 적었는데 백엔드 {prefix} 에 그 봉투가 없다"
            f"(실제 {sorted(backend)})."
        )
        assert other not in backend, (
            f"{family}: 백엔드 {prefix} 에 '{other}' 봉투 라우트가 섞였다(실제 {sorted(backend)}). "
            "한 서술자로 계열 전체를 읽을 수 없다 — 화면별로 골라야 한다."
        )


# ── 3. 재발 가드: 준비실 화면은 `{item}` 판정기를 쓰지 않는다 ─────────────────


def _components_importing(module: str) -> tuple[Path, ...]:
    return tuple(
        path
        for path in sorted((_WEB / "components").glob("*.tsx"))
        if not path.name.endswith(".test.tsx") and f"from '@/lib/{module}'" in _ts_source(path)
    )


def test_the_dossier_screens_do_not_reuse_the_item_judge() -> None:
    screens = _components_importing("dossier-actions")
    assert len(screens) >= 2, f"준비실 화면 열거가 {len(screens)}장이다 — 대조가 공허하다"
    for screen in screens:
        source = _ts_source(screen)
        assert "incidentActionOutcome" not in source, (
            f"{screen.name} 이 `{{item}}` 판정기를 쓴다. 준비실은 `{{data}}` 봉투다 — "
            "`writeOutcome(..., DOSSIER_ENVELOPE)` 를 쓰라."
        )
        assert "DOSSIER_ENVELOPE" in source, f"{screen.name} 이 봉투 서술자를 고르지 않았다"


# ── 4. 서술자에 기본값이 없다 ─────────────────────────────────────────────────


def test_write_outcome_requires_an_explicit_envelope() -> None:
    """🔒 기본값을 주면 **고르지 않은 것**과 **맞게 고른 것**이 코드에서 구별되지 않는다."""

    source = _ts_source(_WEB / "lib" / "write-action.ts")
    assert "envelope: WriteEnvelope,\n" in source, "`writeOutcome` 에서 envelope 인자가 사라졌다"
    assert not re.search(r"envelope\s*:\s*WriteEnvelope\s*=", source), (
        "`envelope` 에 기본값이 생겼다 — 새 호출자가 아무것도 고르지 않고 통과한다."
    )


# ── 5. 주어 서술자는 등록부 밖에서 만들어지지 않는다 ──────────────────────────

#: `WriteSubject` 리터럴을 알아보는 표지. 🔒 등록부에만 있어야 한다.
_SUBJECT_MARKER = "failedVerb"
#: 문장 자체가 코드에 다시 나타나는 것을 잡는 표지(한 조각이면 충분하다).
_SENTENCE_MARKER = "기다린다고 열리지는 않습니다"


def _web_sources() -> tuple[Path, ...]:
    return tuple(
        path
        for path in sorted((_WEB / "lib").glob("*.ts"))
        + sorted((_WEB / "components").glob("*.tsx"))
        if ".test." not in path.name
    )


def test_write_subjects_live_only_in_the_registry() -> None:
    """등록부를 우회해 서술자를 만들면 "잠시 후" 규칙 검사가 그 문장을 **못 본다.**

    🔴 이것이 실제로 일어난 모양이다. 규칙은 `incident-closure.test.ts` 와
       `inventory-entry.test.ts` 가 각각 자기 함수에 대해서만 확인했고, 나중에 생긴
       문장 4벌은 아무도 확인하지 않았다([[register-gaps-as-sensors]] 의 크기 맞추기).
    """

    sources = _web_sources()
    assert len(sources) >= 100, f"웹 소스 열거가 {len(sources)}건이다 — 대조가 공허하다"
    for path in sources:
        if path.name == "write-action.ts":
            continue
        source = _ts_source(path)
        assert _SUBJECT_MARKER not in source, (
            f"{path.name} 이 `WriteSubject` 를 직접 만든다. `WRITE_SUBJECTS` 에 등재하라 — "
            "등록부 밖의 문장은 write-action.test.ts 의 규칙 검사를 받지 않는다."
        )
        assert _SENTENCE_MARKER not in source, (
            f"{path.name} 이 차단 문장을 손으로 다시 쓴다. `writeCopy` 를 쓰라."
        )


def test_the_feature_copy_functions_delegate() -> None:
    """세 개의 옛 copy 함수는 이제 껍데기다 — 자기 switch 를 되살리면 규칙이 갈라진다."""

    for name, subject in (
        ("incident-closure.ts", "incident"),
        ("order-actions.ts", "order"),
        ("inventory-entry.ts", "inventory"),
    ):
        source = _ts_source(_WEB / "lib" / name)
        assert f"writeCopy(outcome, WRITE_SUBJECTS.{subject})" in source, (
            f"{name} 이 `writeCopy` 로 위임하지 않는다"
        )


# ── 6. 등재된 공백: 아직 공용 판정기를 쓰지 않는 표면 ─────────────────────────


def test_the_operation_session_screens_have_not_adopted_the_shared_judge_yet() -> None:
    """점검 세션(`{data}` 봉투)은 지금 `response.ok` 로 직접 읽는다 — 그래서 무사하다.

    🔒 공백을 문장이 아니라 **단언**으로 적어 둔다. 누군가 이 화면들을 공용 판정기로
       옮기는 순간 이 테스트가 실패하고, 실패 메시지가 어느 봉투를 골라야 하는지 말한다.
       [[register-gaps-as-sensors]] — 옮기는 것 자체는 옳은 방향이므로 막는 것이 아니라
       **서술자를 고르게** 하는 것이 목적이다.
    """

    screens = _components_importing(_OPERATION_SESSION_LIB)
    assert screens, "점검 세션 화면 열거가 비었다 — 대조가 공허하다"
    for screen in screens:
        source = _ts_source(screen)
        if "writeOutcome" not in source and "incidentActionOutcome" not in source:
            continue
        assert "'data'" in source or "OPERATION_ENVELOPE" in source, (
            f"{screen.name} 이 공용 판정기를 쓰기 시작했다. 점검 세션은 "
            "`OperationSessionFeatureEnvelopeDTO` — `{data}` 봉투다. 서술자를 명시하라."
        )
