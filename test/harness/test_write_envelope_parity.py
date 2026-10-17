"""화면이 **성공을 성공으로 읽는가** — 쓰기 응답 봉투 대조 (PLAN_54 x1).

## 왜 이 센서인가

`test_bff_backend_path_parity.py` 는 첫 줄부터 자기 한계를 적어 뒀다 — *"경로 **존재**만
본다. 스키마·권한·**응답 형태는 보지 않는다**."* 그 틈으로 결함이 하나 빠져나갔다.

이 레포의 쓰기 응답은 봉투가 **세 종류**다.

- 대부분(`IncidentMutationDTO`·`CustomerCaseMutationDTO` …)은 `{"item": …}`
- 기능 봉투(`FeatureEnvelopeDTO` 파생 — 준비실 7경로·점검 세션 8경로)는 `{"data": …}`
- **칸이 없는 것**(`CampaignPlanDTO`·`FactResponseMutationDTO`)은 DTO 가 곧 응답이다

그런데 성공 판정 함수는 **하나**였고 그것이 `item` 만 봤다. 세 화면이 걸렸다(실측 2026-08-23).

- **준비실 2장** — 백엔드가 201 로 만들어 놓은 준비실을 화면은 *"기록하지 못했습니다.
  잠시 후 다시 시도해 주세요"* 로 표시했다. 그 "잠시 후" 는 오지 않는다 — 생성은
  `request_hash` 로 멱등이라 다시 눌러도 같은 200 이 온다. **만들어지는데 아무도 들어갈 수
  없는 방**이 됐다.
- **사실 확인 답변** — 같은 모양인데 우회도 없어서, 답변이 저장될 때마다 실패라고 말했다.
- **발송안** — `|| response.status === 201` 로 판정을 건너뛰고 있었다. 증상은 없었지만
  그 한 줄이 *"여기 봉투가 다르다"* 는 사실을 코드에서 지웠다.

## 이 센서가 고정하는 사실

1. `{data}` 봉투를 쓰는 백엔드 쓰기 라우트의 **모델 목록**(등재). 새 기능 봉투 쓰기가
   생기면 여기서 실패하고, 실패 메시지가 웹 쪽에 서술자를 선언하라고 말한다.
2. 웹이 선언한 서술자 5종이 **그 백엔드 사실과 같은가**, 그리고 한 서술자가 덮는 계열에
   **다른 봉투가 섞여 있지 않은가**(섞이면 화면별로 골라야 한다는 뜻이다).
3. 준비실 화면이 `{item}` 판정기를 **다시 쓰지 않는가**(재발 가드).
4. `writeOutcome` 의 `envelope` 에 **기본값이 없는가** — 기본값이 있으면 새 호출자는
   고르지 않고도 컴파일되고, 고르지 않은 것과 맞게 고른 것이 코드에서 구별되지 않는다
   ([[hard-fail-default-needs-a-supplier]]).
5. 계열 안에서 혼자 다른 봉투인 라우트(`_ODD_ONE_OUT`)에 **아직 호출자가 없는가.**

## 이 센서가 대신하지 못하는 것

정적으로 읽는다. 세 가지 출처를 본다 — `response_model=`, 함수 반환 애노테이션, 그리고
**반환문의 dict 리터럴 키**(`return {"status": …, "item": …}` 꼴이 이 레포에 20건 넘는다).
그래도 셋 다 아닌 라우트는 `unknown` 이고, 그것은 *모른다*는 뜻이지 봉투가 없다는 뜻이
아니다. 그 자리는 웹 유닛 테스트가 실제 모양으로 stub 해서 지킨다
(`GrantDossierStart.test.tsx`·`CustomerFactCheck.test.tsx`).

⚠️ **`APIRouter(prefix=…)` 를 펴서 본다.** 안 펴면 `/v1/growth/*` 15경로가 상대 경로로
   기록돼 계열 조회가 **조용히 0건**이 된다 — 처음에 그 상태였다.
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
    # 원문 수집도 준비실의 data 서술자를 따릅니다. 수집은 서식 완성이 아닙니다.
    "GrantApplicationSourceFeatureEnvelopeDTO": "/v1/grants/dossiers/",
    # 요건 확인 기록(P71-F030 후보 3)은 공고 상세 봉투를 그대로 돌려준다.
    "GrantOpportunityFeatureEnvelopeDTO": "/v1/grants/",
    "OperationSessionFeatureEnvelopeDTO": "/v1/operations/sessions",
    "OperationTemplateFeatureEnvelopeDTO": "/v1/operations/templates",
    "OperationNotificationPreviewFeatureEnvelopeDTO": "/v1/operations/sessions/",
    "VacancyEnvelopeDTO": "/v1/vacancies/",
}

#: 웹이 선언한 서술자 → (파일, 상수명, 그 계열의 상류 경로 접두사).
_WEB_DESCRIPTORS = {
    "dossier": (_WEB / "lib" / "dossier-actions.ts", "DOSSIER_ENVELOPE", "/v1/grants/dossiers"),
    "requirementConfirm": (
        _WEB / "lib" / "grant-requirement-confirmation.ts",
        "REQUIREMENT_CONFIRM_ENVELOPE",
        "/v1/grants/{opportunity_id}/requirement-confirmations",
    ),
    "incident": (_WEB / "lib" / "incident-closure.ts", "INCIDENT_ENVELOPE", "/v1/incidents/"),
    "customerCase": (
        _WEB / "lib" / "customer-intake.ts",
        "CUSTOMER_CASE_ENVELOPE",
        "/v1/customer-cases/{case_id}/fact-requests",
    ),
    "factResponse": (
        _WEB / "lib" / "customer-intake.ts",
        "FACT_RESPONSE_ENVELOPE",
        "/v1/customer-cases/{case_id}/fact-responses",
    ),
    "campaignPlan": (
        _WEB / "lib" / "campaign-plan.ts",
        "CAMPAIGN_PLAN_ENVELOPE",
        "/v1/growth/campaign-opportunities/",
    ),
    "campaignDraft": (
        _WEB / "lib" / "campaign-plan.ts",
        "CAMPAIGN_DRAFT_ENVELOPE",
        "/v1/growth/campaigns$",
    ),
    "order": (_WEB / "lib" / "order-actions.ts", "ORDER_ENVELOPE", "/v1/order-proposals/"),
    "inventory": (_WEB / "lib" / "inventory-entry.ts", "INVENTORY_ENVELOPE", "/v1/inventory/"),
}

#: 계열 안에 **혼자 다른 봉투**인 라우트 → (그 계열의 lib, 화면에서 알아볼 조각).
#:
#: 🔴 사고 계열 하나가 그렇다. `approval-request` 만 `IncidentContactPreviewDTO`(칸 없음)이고
#:    나머지 아홉은 `IncidentMutationDTO`(`{item}`)다. 지금은 **부르는 화면이 0장**이라
#:    무사하다 — 그 사실을 문장이 아니라 아래 단언으로 적어 둔다. 화면이 생기는 순간
#:    실패하고, 실패 메시지가 어느 봉투를 골라야 하는지 말한다([[register-gaps-as-sensors]]).
_ODD_ONE_OUT = {
    "/v1/incidents/{incident_id}/approval-request": ("incident-closure", "approval-request"),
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
    """모델 이름 → `'item'` · `'data'` · `'bare'` · `'unknown'`.

    기반 클래스를 따라 올라간다. 표에 있는데 두 칸 다 없으면 **`bare`** — DTO 가 곧
    응답이다. 표에 아예 없으면(`dict[str, Any]`·`None` 등) `unknown`.
    """

    if model is None:
        return "unknown"
    seen: set[str] = set()
    queue = [model]
    known = False
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        entry = _api_classes().get(name)
        if entry is None:
            continue
        known = True
        bases, fields = entry
        if "item" in fields:
            return "item"
        if "data" in fields:
            return "data"
        queue.extend(bases)
    return "bare" if known else "unknown"


def _returned_dict_keys(node: ast.AST) -> frozenset[str]:
    """함수 본문의 `return {"…": …}` 리터럴 키.

    🔴 이 레포의 쓰기 라우트 20건 넘게가 `dict[str, Any]` 를 애노테이션하고 본문에서
       봉투를 만든다. 애노테이션만 보면 그 전부가 `unknown` 이 되고, 그러면 아래 계열
       대조가 **아무것도 검사하지 않으면서 통과**한다.
    """

    keys: set[str] = set()
    for sub_node in ast.walk(node):
        if isinstance(sub_node, ast.Return) and isinstance(sub_node.value, ast.Dict):
            keys |= {
                key.value
                for key in sub_node.value.keys
                if isinstance(key, ast.Constant) and isinstance(key.value, str)
            }
    return frozenset(keys)


def _router_prefixes(tree: ast.AST) -> dict[str, str]:
    """`router = APIRouter(prefix="/v1/…")` → 변수명별 접두사."""

    prefixes: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            continue
        function = node.value.func
        name = getattr(function, "id", None) or getattr(function, "attr", None)
        if name != "APIRouter":
            continue
        prefix = next(
            (
                keyword.value.value
                for keyword in node.value.keywords
                if keyword.arg == "prefix" and isinstance(keyword.value, ast.Constant)
            ),
            "",
        )
        for target in node.targets:
            if isinstance(target, ast.Name):
                prefixes[target.id] = str(prefix)
    return prefixes


@lru_cache(maxsize=1)
def _write_routes() -> tuple[tuple[str, str, str, str], ...]:
    """`(HTTP 메서드, 상류 경로, 응답 모델 이름 또는 '', 봉투)`.

    ⚠️ 봉투의 출처가 셋이다 — `response_model=`, **함수 반환 애노테이션**(이 레포의 라우트
       절반이 그 형태다), 그리고 **반환문의 dict 리터럴 키**. 하나만 보면 재고가 반토막
       나고, 그 상태에서도 아래 대조는 조용히 통과한다([[grep-shaped-conclusions]]).
    """

    routes: list[tuple[str, str, str, str]] = []
    for module in sorted(_API.rglob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"))
        prefixes = _router_prefixes(tree)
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
                holder = getattr(function.value, "id", "")
                path = prefixes.get(holder, "") + str(decorator.args[0].value)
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
                envelope = _envelope(model)
                if envelope == "unknown":
                    keys = _returned_dict_keys(node)
                    if "item" in keys:
                        envelope = "item"
                    elif "data" in keys:
                        envelope = "data"
                    elif keys:
                        envelope = "bare"
                routes.append((method, path, model or "", envelope))
    return tuple(routes)


def _routes_with_envelope(kind: str) -> tuple[tuple[str, str, str, str], ...]:
    return tuple(route for route in _write_routes() if route[3] == kind)


def _backend_envelope_for(pattern: str) -> set[str]:
    """상류 경로 **계열**(접두사) 또는 **한 경로**(`$` 로 끝내면 정확 일치)의 봉투 집합.

    🔒 정확 일치가 필요한 자리가 있다. `/v1/growth/campaigns` 를 접두사로 쓰면
       `/v1/growth/campaigns/{id}/manual-result-attestations` 까지 딸려 와, 화면이
       부르지도 않는 라우트 때문에 "봉투가 섞였다" 가 된다(실측).

    🔒 `_ODD_ONE_OUT` 에 등재된 라우트는 뺀다 — 그것들은 별도 단언이 지킨다
       (`test_the_odd_ones_out_still_have_no_caller`). 안 빼면 계열 대조가 그 하나
       때문에 늘 빨개져서, 결국 대조를 통째로 느슨하게 만들고 싶어진다.
    """

    exact = pattern.endswith("$")
    target = pattern[:-1] if exact else pattern
    return {
        envelope
        for _, path, _, envelope in _write_routes()
        if (path == target if exact else path.startswith(target)) and path not in _ODD_ONE_OUT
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
    # 표에 있는데 두 칸 다 없으면 `bare` — DTO 가 곧 응답이다.
    assert _envelope("CampaignPlanDTO") == "bare"
    assert _envelope("FactResponseMutationDTO") == "bare"
    assert _envelope("dict[str, Any]") == "unknown"
    for kind in ("item", "data", "bare"):
        assert len(_routes_with_envelope(kind)) >= 5, f"`{kind}` 라우트 열거가 무너졌다"


def test_the_scanner_unfolds_router_prefixes() -> None:
    """🔴 안 펴면 `/v1/growth/*` 계열 조회가 **조용히 0건**이 된다."""

    paths = {path for _, path, _, _ in _write_routes()}
    assert "/v1/growth/campaign-opportunities/{opportunity_id}/plans" in paths
    assert "/v1/control/consents" in paths
    assert not any(path.startswith("/campaign") for path in paths), (
        "상대 경로가 남아 있다 — prefix 를 못 폈다"
    )


def test_the_scanner_reads_envelopes_built_in_the_body() -> None:
    """🔴 애노테이션만 보면 이 20여 건이 전부 `unknown` 이 되어 대조가 공허해진다."""

    envelopes = {(method, path): envelope for method, path, _, envelope in _write_routes()}
    assert envelopes[("post", "/v1/control/consents")] == "item"
    assert envelopes[("post", "/v1/ops/order-recommendations")] == "item"
    assert envelopes[("put", "/v1/inventory/policies/{sku}")] == "item"


# ── 1. 백엔드 사실: `{data}` 봉투 계열은 등재돼 있다 ───────────────────────────


def test_every_data_envelope_write_route_is_registered() -> None:
    """새 기능 봉투 쓰기가 생기면 **여기서 멈춘다.**

    🔒 멈추는 것이 목적이다. 화면 쪽 서술자를 안 고르면 그 화면은 성공을 실패로 읽는데,
       그 실패는 200 위에서 일어나므로 어떤 로그에도 남지 않는다.
    """

    found = {model for _, _, model, _ in _routes_with_envelope("data")}
    assert found == set(_DATA_ENVELOPE_MODELS), (
        f"`{{data}}` 봉투 쓰기 모델이 바뀌었다: {sorted(found)} != "
        f"{sorted(_DATA_ENVELOPE_MODELS)}. 이 표를 갱신하고, 그 계열을 부르는 웹 화면이 "
        "`writeOutcome(..., 'data')` 를 쓰는지 확인하라."
    )
    for _, path, model, _ in _routes_with_envelope("data"):
        prefix = _DATA_ENVELOPE_MODELS[model]
        assert path.startswith(prefix), f"{model} 이 등재된 계열({prefix}) 밖의 {path} 에 붙었다"


# ── 2. 웹이 선언한 서술자가 백엔드와 같은가 ───────────────────────────────────


def _declared(path: Path, name: str) -> str | None:
    match = re.search(
        rf"const\s+{re.escape(name)}\s*:\s*WriteEnvelope\s*=\s*'(?P<kind>item|data|bare)'",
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
        #    그래서 정확 일치를 요구하지 않는다 — 대신 **다른 봉투가 섞여 있지 않은가**를
        #    묻는다. 그것이 이 대조가 실제로 지키려는 사실이다.
        assert declared in backend, (
            f"{family}: 웹은 '{declared}' 라고 적었는데 백엔드 {prefix} 에 그 봉투가 없다"
            f"(실제 {sorted(backend)})."
        )
        mixed = backend - {declared, "unknown"}
        assert not mixed, (
            f"{family}: 백엔드 {prefix} 에 {sorted(mixed)} 봉투가 섞였다(실제 {sorted(backend)}). "
            "한 서술자로 계열 전체를 읽을 수 없다 — 화면별로 골라야 한다."
        )


# ── 3. 재발 가드: 준비실 화면은 `{item}` 판정기를 쓰지 않는다 ─────────────────


def _components_importing(module: str) -> tuple[Path, ...]:
    return tuple(
        path
        for path in sorted((_WEB / "components").glob("*.tsx"))
        if not path.name.endswith(".test.tsx") and f"from '@/lib/{module}'" in _ts_source(path)
    )


def test_the_dossier_screens_name_their_envelope() -> None:
    screens = _components_importing("dossier-actions")
    assert len(screens) >= 2, f"준비실 화면 열거가 {len(screens)}장이다 — 대조가 공허하다"
    for screen in screens:
        assert "DOSSIER_ENVELOPE" in _ts_source(screen), (
            f"{screen.name} 이 봉투 서술자를 고르지 않았다. 준비실은 `{{data}}` 봉투다."
        )


def test_write_screens_go_through_the_shared_hook() -> None:
    """화면이 쓰기 파이프라인을 **다시 짜지 않는다.**

    🔴 다시 짜면 매번 세 가지를 다시 정하게 되고, 실제로 셋 다 화면마다 다르게 틀려
       있었다 — 봉투(성공을 실패로 읽음), 주어(남의 명사), 영구 차단(오지 않는 "잠시 후").
       `useWriteAction` 이 그 셋을 **요구**하므로, 훅을 지나면 셋 다 고르게 된다.
    """

    hooked = [
        path
        for path in sorted((_WEB / "components").glob("*.tsx"))
        if not path.name.endswith(".test.tsx") and "useWriteAction" in _ts_source(path)
    ]
    assert len(hooked) >= 10, f"훅을 쓰는 화면이 {len(hooked)}장이다 — 열거가 무너졌다"
    for path in sorted((_WEB / "components").glob("*.tsx")):
        if path.name.endswith(".test.tsx"):
            continue
        source = _ts_source(path)
        assert "writeOutcome(" not in source, (
            f"{path.name} 이 판정기를 직접 부른다. `useWriteAction` 을 쓰라 — 훅이 봉투와 "
            "주어를 함께 요구한다."
        )


def test_the_borrowed_judges_are_gone_not_merely_labelled() -> None:
    """옛 문(`incidentActionOutcome`·`*ActionCopy`)은 **없앴다.**

    🔒 주석으로 "이건 사고 화면 것" 이라고 적어 두는 것으로는 부족하다는 것이 이 사건의
       교훈이다 — 새 화면은 *가장 가까운 것*을 고르지 주석을 읽지 않는다.
    """

    gone = ("incidentActionOutcome", "incidentActionCopy", "orderActionCopy", "inventoryActionCopy")
    offenders = []
    for path in sorted((_WEB / "lib").glob("*.ts")) + sorted((_WEB / "components").glob("*.tsx")):
        if ".test." in path.name:
            continue
        source = _ts_source(path)
        offenders += [f"{path.name}:{name}" for name in gone if f"{name}(" in source]
    assert offenders == [], f"옛 판정기/문구 함수가 되살아났다: {offenders}"


# ── 4. 서술자에 기본값이 없다 ─────────────────────────────────────────────────


def test_write_outcome_requires_an_explicit_envelope() -> None:
    """🔒 기본값을 주면 **고르지 않은 것**과 **맞게 고른 것**이 코드에서 구별되지 않는다."""

    source = _ts_source(_WEB / "lib" / "write-action.ts")
    assert "envelope: WriteEnvelope,\n" in source, "`writeOutcome` 에서 envelope 인자가 사라졌다"
    assert not re.search(r"envelope\s*:\s*WriteEnvelope\s*=", source), (
        "`envelope` 에 기본값이 생겼다 — 새 호출자가 아무것도 고르지 않고 통과한다."
    )


def test_the_odd_ones_out_still_have_no_caller() -> None:
    """계열 안에서 혼자 다른 봉투인 라우트는 **부르는 화면이 없어서** 무사하다.

    🔒 그 무사함이 사라지는 순간을 이 단언이 잡는다. 지금 무사하다는 것을 주석으로만
       적어 두면, 화면이 생겼을 때 아무 신호도 나지 않는다.
    """

    known = {path for _, path, _, _ in _write_routes()}
    for path, (lib, marker) in _ODD_ONE_OUT.items():
        assert path in known, f"{path} 가 백엔드에서 사라졌다 — 이 등재를 지워라"
        screens = _components_importing(lib)
        assert screens, f"{lib} 화면 열거가 비었다 — 대조가 공허하다"
        for screen in screens:
            assert marker not in _ts_source(screen), (
                f"{screen.name} 이 {path} 를 부르기 시작했다. 이 라우트는 계열의 다른 것과 달리 "
                "봉투가 **없다**(DTO 통째) — `writeOutcome(..., 'bare')` 를 쓰라."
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


def test_the_hook_requires_both_an_envelope_and_a_subject() -> None:
    """🔒 훅이 둘 다 **요구**하는 것이 이 설계의 전부다 — 하나라도 선택이면 안 고른다."""

    source = _ts_source(_WEB / "lib" / "use-write-action.ts")
    assert "readonly envelope: WriteEnvelope;" in source, "훅이 봉투를 요구하지 않는다"
    assert "readonly subject: WriteSubject;" in source, "훅이 주어를 요구하지 않는다"
    assert "envelope?:" not in source.split("export function useWriteAction")[1], (
        "훅의 기본 인자에서 봉투가 선택이 됐다"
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
