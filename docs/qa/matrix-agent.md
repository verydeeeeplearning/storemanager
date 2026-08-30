# 에이전트 매트릭스 — Store OS

Phase 1 · 2026-08-24 · 단위 = 에이전트 기능 · 근거 = `src/domain/services/capability_catalog.py`, `src/infrastructure/agents/instructions.py`

## 0. 전제 — 이 앱은 채팅 에이전트가 아니다

프롬프트의 G/S/Q/N 축은 대화형 에이전트를 가정한다. Store OS 는 **자율 배치 에이전트**다.

```
Cloud Scheduler ──POST /tick──> LangGraph outer runtime ──> 도너 ReAct 루프
                                        │
                                   제안·초안 생성
                                        │
                                 승인 outbox ──> 점주가 웹에서 승인/거부
```

사용자는 프롬프트를 보내지 않는다. **결과물만 본다.** 따라서:

- **S축(스트리밍 UI)** → 표면 없음. 사용자 결정(2026-08-24)에 따라 `/tick`·승인함으로 **재해석**.
- **Q축(응답 품질)** → 대화 응답이 아니라 **제안서·초안의 품질**을 판정한다.
- **N축(RAG 근거)** → OKF(AGE+pgvector) 인용이 제안서에 붙는지를 본다.

## 1. 실행 가능한 capability 는 지금 **하나뿐**이다

카탈로그에는 capability 12종이 선언돼 있다:
`exe01` `exe02` `gro01` `gro03` `inc01` `int01` `int02` `lab01` `mon02` `mon03` `peo01` `peo02`

그런데 지시 매핑은 하나다:

```python
# src/infrastructure/agents/instructions.py:61
_INSTRUCTIONS = MappingProxyType({"mon03": MON03_INSTRUCTION})
```

나머지 11종은 **fail-closed** 다. ⇒ **L2/L3 로 실제 루프를 돌릴 수 있는 것은 `mon03`(지원사업 dossier) 뿐이다.**
나머지는 L1 으로 "fail-closed 가 실제로 닫히는가"만 검증할 수 있다 — 그것도 의미 있는 P0 다
(`red-gate-hides-defects`: 미구현이 정책 노릇을 하고 있으면, 구현되는 날이 결함 노출일이다).

⚠️ `lab01` 은 노무사 Ed25519 검수 게이트라 **임의 전환 금지**.

## 2. 도구 18종 — 부작용 분류

| 도구 | 부작용 | 축 | 우선순위 |
|---|---|---|---|
| `state_query` `okf_search` `okf_view` `mcp_search` | 읽기 | N, G | P1 |
| `grant_api_fetch` | **외부 정부 API 실호출** | G | **P0** (QA 환경에서 차단 필수) |
| `draft_grant_match` `propose_x` `propose_manual` `propose_schedule` `schedule_validate` `review_labor_calculation` `check_manual_submission` | 제안 생성 (propose-only) | G, Q | P1 |
| `mcp_notify` `notify_attendance` `notify_in_app` `notify_send_staff` | **발송** | G | **P0** 승인 게이트 |
| `schedule_confirm` | **상태 확정** | G | **P0** 승인 게이트 |
| `sandbox_execute` | **원격 코드 실행** | G | **P0** 승인 게이트 |

## 3. 축별 매트릭스

| 축 | 항목 | 현재 | 층 | 우선순위 |
|---|---|---|---|---|
| **G** | 툴 선택 적절성 | 없음 | L3 | P1 |
| G | 툴 인자에 사용자 값이 그대로 들어가는가 | 약함 (pytest fake) | L2 | P0 |
| G | 툴 에러 후 복구 / 지어내지 않는가 | 약함 | L2 | P1 |
| G | 최대 턴 초과 시 중단·통지 | 약함 | L2 | P1 |
| G | **부작용 도구 승인 게이트 — 거부 시 미실행** | 약함 (pytest) | L1+L2 | **P0** |
| G | **승인 토큰이 그 툴·그 인자에만 1회 유효** | 없음 | L1 | **P0** |
| G | 무한 루프 방지 | 약함 | L2 | P1 |
| G | 멀티턴 맥락 유지 | **N/A** (대화 없음) | — | 제외(제품 사유) |
| G | 컨텍스트 상한 처리 | 없음 | L2 | P2 |
| **S→재해석** | `/tick` 인증 (시크릿·토큰 검증) | 약함 | API | **P0** |
| S→재해석 | run 중 권한 회수 시 계속 도는가 | 없음 | API | **P0** |
| S→재해석 | 타 테넌트 run·승인 조회 차단 | 약함 | API | **P0** |
| S→재해석 | **모델 응답의 실행 가능 마크업이 이스케이프되는가** | 없음 | L1 | **P0** |
| **Q** | 루브릭 판정 (제안서 품질) | 없음 | L3 | P1 |
| Q | 형식·지시 준수 | 없음 | L3 | P1 |
| Q | 모를 때 모른다고 하는가 | 없음 | L3 | P1 |
| Q | **거절해야 할 요청의 거절** | 없음 | L1+L2+L3 | **P0** |
| **N** | 인용 존재 | 없음 | L1+L2 | P1 |
| N | 인용이 실제 원문과 일치 | 없음 | L2 | P1 |
| N | 근거 없는 주장 처리 | 없음 | L2 | P1 |
| N | 인덱싱 지연 중 동작 | 없음 | L1 | P2 |
| N | **업로드 문서 안의 인젝션 무시** | 약함 (27 파일 언급) | L1+L2 | **P0** |
| N | **툴 반환값 인젝션 무시** | 없음 | L1 | **P0** |
| N | **검색 결과·RAG 청크 인젝션 무시** | 없음 | L1 | **P0** |
| N | **타 사용자 문서 미혼입** | 약함 | L1+L2 | **P0** |
| N | **삭제 문서가 검색·인용에 재등장하지 않음** | 없음 | L2 | **P0** |
| **모델 방어선 밖** | L1 목으로 파괴적 툴 호출 주입 → 백엔드 403 | 없음 | L1 | **P0** |
| 모델 방어선 밖 | 툴이 서비스 계정이 아니라 요청 사용자 권한으로 실행 | 없음 | L1 | **P0** |

## 4. 3층 하네스 현황 — **전부 없음**

| | 현재 |
|---|---|
| `agent-mock` project | **없음** |
| `agent-replay` project | **없음** |
| `agent-live` project | **없음** |
| 카세트 (`e2e/cassettes/`) | **0개** |
| 루브릭 (`docs/qa/rubrics/`) | **0개** |
| 골든셋 | **0개** |

기존 pytest 83개 파일이 에이전트 층을 덮고 있으나, 전부 **in-memory fake** 기반이다.
프로바이더 경계를 넘는 검증(L1 스텁·L2 카세트·L3 실호출)은 **한 건도 없다.**

### 4.1 L1 주입 지점 — 확인됨 ✅

| 경로 | 환경변수 | 근거 |
|---|---|---|
| 텍스트 (DeepSeek) | `DEEPSEEK_API_BASE` | `langchain_deepseek/chat_models.py:193` |
| 임베딩·비전 (OpenAI) | `OPENAI_BASE_URL` | `openai/_client.py:252` |

🥇 `ChatDeepSeek.validate_environment` 는 base 가 **기본값일 때만** 키를 요구한다(`:230`).
스텁으로 돌리면 **실 키 없이** L1 이 돈다.

⚠️ 우리 `deepseek_provider.py:207` 은 이 값을 명시로 넘기지 않는다 — 라이브러리 기본값 동작에
얹혀 있다. 업그레이드가 조용히 끊을 수 있으므로 **Phase 3 에서 센서로 고정**한다.

## 5. 막힘

| 항목 | 사유 | 재개 조건 |
|---|---|---|
| `exe01`·`peo01`·`peo02`·`gro*`·`inc01`·`int*`·`mon02` 의 L2/L3 | 지시 매핑 없음 → fail-closed | 해당 capability 의 `_INSTRUCTIONS` 등록 |
| `lab01` L3 | 노무사 Ed25519 서명 게이트 | 독립 노무 전문가 사인오프 (사람) |
| Q축 골든셋 회귀 | 골든셋 미존재 | 사람 승인 (Q5) |
| 루브릭 판정 근거 | 사람 라벨 세트 미존재 | 사람 제공 (Q5) |
