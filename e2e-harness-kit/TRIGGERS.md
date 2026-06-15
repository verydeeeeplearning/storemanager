# 트리거 컨트랙트 (Trigger Contract)

이 킷의 완성 조건: **에이전트가 하네스 세트를 매 세션 자동으로 바라보고, 트리거 하나로 동작시킨다.**

## 1. 관찰 (Observe) — 에이전트가 "바라보는" 방식
부트스트랩이 끝나면 하네스는 **AGENTS.md(= Claude의 CLAUDE.md)의 'E2E 컨트롤' 섹션**에 자기 자신을 등록한다.
Claude Code와 Codex는 세션 시작 시 이 파일을 자동으로 읽으므로, 사용자가 매번 설명하지 않아도 에이전트가
"여기 E2E 하네스가 있고, 트리거는 이것"임을 항상 인지한다. 상세 규칙은 `e2e/SSOT.md` 한 곳.

## 2. 트리거 (Trigger) — "걸어서 동작"시키는 방식
### A. 결정론적 트리거 (npm scripts — 사람/CI/에이전트 누구나)
- `<PKG> run e2e:test`        전체 E2E 실행 (= 센서)
- `<PKG> run e2e:test:burn`   burn-in 반복 실행(플래키 차단)
- `<PKG> run e2e:install`     브라우저 설치

### B. 에이전트 트리거 (슬래시 커맨드 / 프롬프트 — LLM 필요)
- `/e2e-bootstrap`               최초 1회 부트스트랩(BOOTSTRAP.md 절차 실행)
- `/e2e-plan <flow-id|설명>`     planner → `e2e/specs/<id>.md`
- `/e2e-gen <spec 경로>`         generator → `e2e/tests/<id>.spec.ts` (라이브 검증)
- `/e2e-heal [test|PR|run-url]`  healer → 실패 진단·수정·재실행

> Claude Code: `.claude/commands/<name>.md`. Codex: `.codex/prompts/<name>.md`. 둘 다 동일 본문.

## 3. 자가개선 루프 = 트리거 체인
```
코드 변경 → e2e:test(센서) → 실패 → /e2e-heal(→ 필요시 e2e-debug로 trace 확보) → 수정 → e2e:test → green
                                   └ CI도 동일한 e2e:test로 검증, 실패 trace를 아티팩트로 업로드
```
사람이 거는 트리거든 CI가 거는 트리거든 **동일한 결정론적 센서(e2e:test)** 로 수렴한다.
