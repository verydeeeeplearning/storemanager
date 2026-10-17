"""옛 매니저 단계 파이프라인이 `src/`에서 사라졌고 되살아나지 않도록 고정하는 센서 (P71-C09 묶음 C).

PLAN70 Phase 8.4는 mgr01 옛 단계(해석, 계획, 게시, 재확인, 재판단, 반복 회차, 원천 사건)를
지운다. p8c2는 옛 직원 연락 준비 경로(Decision head 전제, 사용자 결정 A안)와 그 경로만 쓰던
Decision 계열 저장소를 더 지웠다. 지운 모듈이 다시 생기면 native 경로와 이중 구현이 되고,
지운 플래그가 코드나 환경 예시에 남으면 아무 일도 하지 않는 설정이 운영자를 속인다.
이 센서는 두 가지를 파일 시스템에서 직접 읽어 확인한다. 목록이 비면 영원히 초록이 되므로,
목록 크기와 양성 대조(탐지기가 실제 파일과 실제 플래그를 보는지)를 함께 둔다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

#: 지운 옛 단계 모듈과 alias만 남은 저장소. 존재하면 실패한다.
REMOVED_MODULES = (
    "src/application/use_cases/consume_manager_source_events.py",
    "src/application/use_cases/consume_manager_wakeups.py",
    "src/application/use_cases/process_manager_message.py",
    "src/application/use_cases/reassess_manager_case.py",
    "src/application/use_cases/run_manager_messages.py",
    "src/infrastructure/agents/manager_intelligence.py",
    "src/infrastructure/agents/manager_reassessment_judge.py",
    "src/infrastructure/agents/middleware/manager_reassess_tools.py",
    "src/infrastructure/persistence/manager_message_item_results.py",
    "src/infrastructure/persistence/manager_message_run_handoff.py",
    "src/infrastructure/persistence/manager_message_settlement.py",
    "src/infrastructure/persistence/manager_plan_preparation.py",
    "src/infrastructure/persistence/manager_plan_publication.py",
    "src/infrastructure/persistence/manager_plan_results.py",
    "src/infrastructure/persistence/manager_plan_source.py",
    "src/infrastructure/persistence/manager_reassessment_store.py",
    "src/infrastructure/persistence/manager_source_event_store.py",
    "src/infrastructure/persistence/manager_wakeup_store.py",
    "src/infrastructure/persistence/manager_responsibility_round_store.py",
    "src/infrastructure/runtime/manager_interpretation_consumer.py",
    "src/infrastructure/runtime/manager_plan_consumer.py",
    "src/infrastructure/runtime/manager_reassess_consumer.py",
    "src/infrastructure/runtime/manager_reassess_runs.py",
    "src/infrastructure/runtime/manager_recheck_consumer.py",
    "src/infrastructure/runtime/manager_recheck_runs.py",
    "src/infrastructure/runtime/manager_review_answer.py",
    "src/infrastructure/runtime/manager_round_consumer.py",
    "src/infrastructure/runtime/manager_round_runs.py",
    "src/infrastructure/runtime/manager_run_producer.py",
    "src/domain/entities/manager_plan_preparation.py",
    "src/domain/entities/manager_reassessment.py",
    "src/domain/interfaces/ports/manager_intelligence.py",
    "src/domain/interfaces/ports/manager_message_item_results.py",
    "src/domain/interfaces/ports/manager_message_run_handoff.py",
    "src/domain/interfaces/ports/manager_message_settlement.py",
    "src/domain/interfaces/ports/manager_plan_results.py",
    "src/domain/interfaces/ports/manager_plan_source.py",
    "src/domain/interfaces/ports/manager_reassessment.py",
    "src/domain/services/manager_reassessment.py",
    "src/domain/services/manager_recheck.py",
    # p8c2: 옛 직원 연락 준비 경로(Decision head 전제)와 그 경로만 쓰던 Decision 계열 저장소.
    "src/infrastructure/persistence/manager_contact_preparations.py",
    "src/infrastructure/outbox/manager_contact_app.py",
    "src/infrastructure/runtime/contact_prepared.py",
    "src/infrastructure/evaluation/contact_approval_scenario.py",
    "src/domain/services/manager_contact_selection.py",
    "src/infrastructure/persistence/manager_decision_repository.py",
    "src/infrastructure/persistence/manager_event_repository.py",
    "src/infrastructure/persistence/manager_intent_acceptance_repository.py",
    "src/infrastructure/persistence/manager_intent_repository.py",
    "src/infrastructure/persistence/manager_intent_family_repository.py",
    "src/infrastructure/persistence/manager_interpretation_repository.py",
    "src/infrastructure/persistence/manager_work_evidence.py",
    "src/infrastructure/persistence/manager_recurring_acceptance_owner.py",
    "src/infrastructure/persistence/manager_responsibility_repository.py",
    "src/infrastructure/runtime/manager_decision_runtime.py",
    "src/domain/interfaces/ports/manager_intents.py",
    "src/domain/interfaces/ports/manager_intent_acceptance.py",
    "src/domain/interfaces/ports/manager_interpretations.py",
    "src/domain/interfaces/ports/manager_work_evidence.py",
    "src/application/use_cases/manager_intents.py",
    "src/domain/entities/manager_intent_family.py",
    # p8h2: 업무 근거 표(migration 0292로 지움)의 도메인 모델. 쓰는 곳이 없었다.
    "src/domain/entities/manager_work_evidence.py",
)

#: native 조립이 읽지 않는 옛 단계 플래그와 보조 설정. 코드, 환경 예시, 시험에 남으면 실패한다.
REMOVED_FLAGS = (
    "MANAGER_RESPONSIBILITIES_ENABLED",
    "MANAGER_SOURCE_EVENTS_ENABLED",
    "MANAGER_WAKEUPS_ENABLED",
    "MANAGER_REASSESSMENT_ENABLED",
    "MANAGER_WAKEUPS_PER_TENANT",
    "MANAGER_SOURCE_EVENTS_PER_TENANT",
    "MANAGER_REASSESSMENT_MAX",
    "MANAGER_WAKEUP_LEASE_SECONDS",
    "MANAGER_WAKEUP_MAX_ATTEMPTS",
    "MANAGER_RECHECK_MAX_ROUNDS",
    "MANAGER_SOURCE_EVENT_LEASE_SECONDS",
    "MANAGER_SOURCE_EVENT_MAX_ATTEMPTS",
    "MANAGER_SOURCE_EVENT_RETRY_SECONDS",
    # p8c2: 옛 Decision 저장소 조립만 읽던 플래그와 서명 키 설정.
    "MANAGER_DECISIONS_ENABLED",
    "MANAGER_DECISION_VALIDATION_KEYS_JSON",
)

#: 지운 플래그를 찾는 범위. 문서(`docs/`, `TESTING.md`)는 이력을 설명하므로 제외한다.
_FLAG_SCAN_DIRS = ("src", "scripts", "test", "e2e", "deploy", "infra")
_FLAG_SCAN_FILES = (".env.example", "e2e/.env.example", "playwright.manager.config.ts")
_FLAG_SCAN_SUFFIXES = {".py", ".ts", ".tsx", ".sh", ".yml", ".yaml", ".example", ".env", ".json"}
_SKIP_PARTS = {"node_modules", ".venv", "__pycache__", ".next", "test-results"}
_THIS_FILE = Path(__file__).resolve()


def existing(paths: Iterable[str], root: Path = _ROOT) -> list[str]:
    return [relative for relative in paths if (root / relative).exists()]


def flag_hits(flags: Iterable[str], paths: Iterable[Path]) -> list[str]:
    """플래그 이름을 단어 경계로 찾는다. 더 긴 이름의 접두가 같은 플래그로 오탐되지 않게 한다."""
    pattern = re.compile(r"\b(" + "|".join(re.escape(flag) for flag in flags) + r")\b")
    hits: list[str] = []
    for path in paths:
        if path.resolve() == _THIS_FILE:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            hits.append(f"{path.relative_to(_ROOT).as_posix()}:{line}:{match.group(1)}")
    return hits


def scan_paths() -> list[Path]:
    found: list[Path] = []
    for directory in _FLAG_SCAN_DIRS:
        base = _ROOT / directory
        if not base.exists():
            continue
        found.extend(
            path
            for path in base.rglob("*")
            if path.is_file()
            and path.suffix in _FLAG_SCAN_SUFFIXES
            and not _SKIP_PARTS.intersection(path.parts)
        )
    found.extend(_ROOT / relative for relative in _FLAG_SCAN_FILES if (_ROOT / relative).exists())
    return found


def test_the_removed_module_list_is_not_empty_and_has_no_duplicates() -> None:
    assert len(REMOVED_MODULES) == 62
    assert len(set(REMOVED_MODULES)) == len(REMOVED_MODULES)
    assert all(
        relative.startswith("src/") and relative.endswith(".py") for relative in REMOVED_MODULES
    )
    assert len(REMOVED_FLAGS) == 15
    assert len(set(REMOVED_FLAGS)) == len(REMOVED_FLAGS)


def test_the_existence_detector_sees_a_file_that_is_really_there() -> None:
    """양성 대조: 살아 있는 native 조립 파일을 목록에 넣으면 탐지기가 잡는다."""
    live = "src/infrastructure/composition/manager_agent.py"
    assert existing([live]) == [live]
    assert existing(["src/infrastructure/composition/no_such_module_xyz.py"]) == []


def test_removed_stage_modules_do_not_exist_in_src() -> None:
    assert existing(REMOVED_MODULES) == []


def test_the_flag_detector_sees_a_flag_that_is_really_there(tmp_path: Path) -> None:
    """양성 대조: 같은 규칙이 지운 플래그와 살아 있는 플래그를 잡고, 더 긴 이름은 잡지 않는다."""
    pattern = re.compile(r"\bMANAGER_WAKEUPS_ENABLED\b")
    assert pattern.findall('x = "MANAGER_WAKEUPS_ENABLED"\n') == ["MANAGER_WAKEUPS_ENABLED"]
    assert not pattern.findall("MANAGER_WAKEUPS_ENABLED_EXTRA = 1\n")
    live_hits = flag_hits(("MANAGER_AGENT_ENABLED",), scan_paths())
    assert live_hits, "탐지기가 살아 있는 MANAGER_AGENT_ENABLED도 못 찾으면 센서가 눈먼 것이다"


def test_removed_flags_are_not_read_or_set_anywhere_outside_docs() -> None:
    assert flag_hits(REMOVED_FLAGS, scan_paths()) == []


#: p8c2: 옛 연락 준비 경로의 진입점과 조립이 파일에 다시 생기지 않았는지 문자열로 확인한다.
#: DB 표 이름(`manager_vacancy_contact_*`)을 읽는 자리는 묶음 D의 DROP과 함께 정리하므로,
#: 여기서는 옛 준비 경로가 만들던 연결 표(runtime_links)와 준비 표(preparations)만 금지한다.
REMOVED_TEXT = {
    "src/infrastructure/api/schedules.py": (
        "contact-preparations",
        "prepare_vacancy_contact",
        "VacancyContactPreparation",
        "ContactPreparationUnavailable",
    ),
    "src/infrastructure/kernel/run_queue.py": (
        "manager_vacancy_contact_runtime_links",
        "manager_vacancy_contact_preparations",
        "f03_vacancy_contact",
    ),
    "src/infrastructure/persistence/manager_contact_links.py": (
        "manager_vacancy_contact_runtime_links",
        "manager_vacancy_contact_preparations",
        "schedule_vacancy_inquire",
    ),
    "src/infrastructure/composition/runtime.py": ("f03_vacancy_contact", "contact_prepared"),
    "src/infrastructure/composition/parts.py": (
        "build_manager_contact_preparations",
        "build_manager_decision_repository",
        "has_decisions",
        "require_decisions",
    ),
    "web/app/api/vacancies/[[...operation]]/route.ts": ("contact-preparations",),
    "web/lib/manager-bff.ts": ("vacancy-contact-preparation",),
}


def text_hits(table: dict[str, tuple[str, ...]], root: Path = _ROOT) -> list[str]:
    hits: list[str] = []
    for relative, needles in table.items():
        text = (root / relative).read_text(encoding="utf-8")
        hits.extend(f"{relative}:{needle}" for needle in needles if needle in text)
    return hits


def test_the_text_detector_sees_a_string_that_is_really_there() -> None:
    """양성 대조: 살아 있는 라우트 문자열을 금지 목록에 넣으면 탐지기가 잡는다."""
    live = {"web/app/api/vacancies/[[...operation]]/route.ts": ("fairness-reviews",)}
    assert text_hits(live) == ["web/app/api/vacancies/[[...operation]]/route.ts:fairness-reviews"]


def test_the_old_contact_preparation_entrypoints_and_assembly_are_gone() -> None:
    assert text_hits(REMOVED_TEXT) == []
