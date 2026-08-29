# Claude AI 프로젝트 지식 — 파일 안내

> 대상: claude.ai Projects "Strongmanager" 프로젝트 지식(Files) 업로드용.
> 생성일: 2026-08-15 (최종 갱신 2026-08-16) · 원본 레포: `C:\workspace\storemanager`
> **서비스명: 마이파이소** (2026-08-16 확정 — 상세는 `서비스명_마이파이소.md`). 문서들에 나오는 "내 가게 매니저 / Store OS"는 확정 전 프로젝트명이다.
> ⚠️ 이 폴더는 레포와 **자동 동기화되지 않는다.** 레포 정본이 바뀌면 사본을 다시 만들어 재업로드해야 한다.

## 파일 구성

| 파일 | 성격 | 내용 |
|---|---|---|
| `README_파일안내.md` | 신규 작성 | 이 안내문 |
| `제품정의_SSOT.md` | 사본 | 제품 SSOT v1.1 — 제품 정의·철학·페르소나·권한·화면별 명세 (원본 `docs/specs/SSOT_제품정의.md`) |
| `공통지침_AGENTS.md` | 사본 | 프로젝트 개요·팀 R&R·구현 상태·E2E 컨트롤·클린아키텍처 (원본 루트 `AGENTS.md`) |
| `개발_프로토콜_HARNESS.md` | 사본 | TDD 사이클·다음 작업 찾기 4단계·품질 게이트·문서 위계 (원본 `docs/HARNESS_PROTOCOL.md`) |
| `현재상태_잔여작업_요약.md` | 신규 작성 | PLAN_00 §1.1 레지스트리 + PLAN_25 라이브 포인터 요약 — 구현 GREEN 범위·차단 게이트·사람 개입 항목 |
| `최근진행_2026-08.md` | 신규 작성 | 2026-08-08~12 최근 작업 정리 (워크숍 안건·파일럿 시나리오·외부 API·인증 분석·plutomars-web) |
| `외부API_체크리스트_v2.md` | 사본 | 온보딩·운영 외부 데이터 API 체크리스트 v2 (원본 `docs/research/RESEARCH_external_apis_checklist.md`) |
| `인증세션_데이터가치_분석.md` | 사본 | 인증 세션 존폐·데이터 가치·권리금 비전 분석 (원본 `docs/research/RESEARCH_verification_value_analysis.md`) |
| `파일럿시나리오_인덱스.md` | 사본 | 파일럿 시나리오 11종 인덱스·필요도 스펙트럼·공통 요구사항 (원본 `docs/research/pilot-scenarios/README.md`) |
| `가맹사업법_리스크_체크리스트.md` | 사본 | 청솔로9 B2B 딜 법률 리스크 — 등급제 안전선·사입 적발 금지·처리위탁·본사 열람 경계 (원본 `docs/research/RESEARCH_franchise_law_compliance.md`) |
| `인증도입제안_팀공유.md` | 사본 | 인증 도입 제안 최종본 텍스트 (작성 황동건, 2026-08-16 · 원본 `내가게매니저_인증도입제안_20260816.docx`, 그림은 설명으로 대체) |
| `서비스명_마이파이소.md` | 신규 작성 | 서비스명 "마이파이소" 확정 기록 — 의미·유래·구명칭과의 관계 (2026-08-16) |

## 사용 시 주의

- `공통지침_AGENTS.md`·`개발_프로토콜_HARNESS.md`의 슬래시 커맨드(`/e2e-heal` 등)·MCP·pytest 트리거는 **코딩 에이전트(Claude Code/Codex) 전용**이다. claude.ai 대화에서는 배경 맥락으로만 쓴다.
- 구현 상태의 정본은 레포의 `docs/plans/PLAN_00_index.md §1.1`과 `PLAN_25` 상단 포인터다. `현재상태_잔여작업_요약.md`는 2026-08-15 시점 요약이다.
- 파일 내 상대 경로(`docs/...`)는 레포 기준 경로다. claude.ai에서는 참조 표기로만 이해할 것.

## 미포함 — 필요 시 추가 권장

- `docs/specs/내가게매니저_제품SPEC_v1.0.md` · `내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md` — 행동 계약 상위 정본(대용량). 기능 상세 논의가 잦으면 추가.
- 파일럿 시나리오 개별 11개 파일(`docs/research/pilot-scenarios/시나리오01~11`) — 인덱스만 포함했다. UX writing 검토 대화 시 해당 시나리오만 추가.
- `docs/plans/WORKLIST_remaining_phase1.md` — 잔여 작업 실행 보드.
- docx/xlsx 자산(회의록_20260610/0617.docx, 외부API 체크리스트 docx, 사업화 로드맵 xlsx)은 md 변환 후 업로드 권장.
