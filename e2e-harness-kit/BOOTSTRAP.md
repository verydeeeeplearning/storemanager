# E2E Harness Bootstrap Kit — 진입점 (BOOTSTRAP.md)

당신은 이 킷을 받은 코딩 에이전트(Claude Code 또는 Codex)다. **이 문서가 단일 진입점이다.**

## 목표
대상 코드베이스(이 킷이 놓인 repo)에 Playwright E2E 하네스를 부트스트랩하고,
CI 검증 → healer 자가수정으로 이어지는 **자가개선 루프**를 배선한다.
이 킷은 코드베이스에 무관하다. 산출물은 이 코드베이스에 특정된다.

## 최초 트리거 / 완료 후 동작
- **최초 트리거**: 사용자가 `/e2e-bootstrap`(설치 후) 또는 "BOOTSTRAP.md 읽고 부트스트랩해줘"로 1회 발동.
- **완료 후**: 하네스가 AGENTS.md의 'E2E 컨트롤' 섹션에 자기 자신을 등록한다. 이후 에이전트는 매 세션 그 섹션을
  **자동으로 바라보고**, 트리거(`e2e:test`, `/e2e-plan`, `/e2e-gen`, `/e2e-heal`)를 **걸어서 동작**시킨다.
  즉 이 부트스트랩의 산출물은 "관찰 가능한 하네스 + 단일 트리거 표면"이다(상세: `TRIGGERS.md`).

## 불변 규칙 (절대 위반 금지)
1. 킷 디렉토리(`e2e-harness-kit/`)는 **읽기 전용 참조**다. 대상 repo에 산출물을 *생성*하되 킷을 수정하지 않는다.
2. 자동 감지로 채울 수 있는 것은 사람에게 **묻지 않는다**. 남는 불가역 결정만 묻는다.
3. 시크릿(비밀번호/토큰/키)은 **절대 파일에 쓰지 않는다**. 환경변수로만 다룬다.
4. 기존 `e2e/` 하네스가 있으면 덮어쓰지 말고 **재실행(업그레이드) 모드**로 — diff를 제안만 한다.
5. 각 단계 끝에 한 줄로 진행상황을 보고하고 다음 단계로 넘어간다.

## 실행 순서 (반드시 순서대로)
- **P0. 호스트 감지** → 어댑터 선택
- **P1.** `bootstrap/00-profile.md` — 자동 감지
- **P2.** `bootstrap/01-elicit.md` — 불가역 입력 → `harness.config.yaml` 작성
- **P3.** `bootstrap/02-materialize.md` — 템플릿 → 구체 하네스 생성
- **P4.** `bootstrap/03-seed.md` — critical flow 1~3개 시드 테스트
- **P5.** `bootstrap/04-wire.md` — CI + 자가개선 루프 배선
- **P6. 핸드오프** — 요약 보고 + 다음 작업 안내

## P0. 호스트 에이전트 감지
- Claude Code 환경(또는 `.claude/` 존재) → `adapters/claude/README.md` 적용
- Codex 환경(또는 `AGENTS.md` 관례) → `adapters/codex/README.md` 적용
- `harness.config.yaml`의 `agents:`가 둘 다이면 **양쪽 모두 배선**한다.
  단일 SSOT(`AGENTS.md` + `e2e/SSOT.md`)는 한 벌만 두고, 도구별로는 진입 경로만 다르게 깐다.

## 전제 점검 (P1 진입 전)
- Node >= 18, Playwright >= 1.56 사용 가능 여부. 없으면 설치 안내.
- 대상 앱을 로컬에서 띄울 수 있는가(planner/seed는 실행 중인 앱이 필요). dev 명령/포트 확인.

준비됐으면 P1로 진행한다.
