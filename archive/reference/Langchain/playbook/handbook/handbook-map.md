# LangChain 에이전트 구현 핸드북 — 목차 (Reading Map)

> 이 파일은 scaffold가 registry에서 생성한다(수기 편집 금지). 깊은 한국어 본문은 각 `*.ko.md` 챕터에 있다.

## PART-00
- **CH-00** [core] 핸드북 읽는 법과 출처 권위 등급 (Reading Guide & Authority Order) — `handbook/parts/PART-00/CH-00-reading-guide.ko.md`

## PART-01
- **CH-01** [core] 에이전트란 무엇인가: Agent = Model + Harness — `handbook/parts/PART-01/CH-01-agent-anatomy.ko.md`
- **CH-02** [core] Loop Engineering(loopcraft): Observe·Decide·Act·Learn 루프 스택 — `handbook/parts/PART-01/CH-02-loop-engineering.ko.md`
- **CH-03** [core] 커스텀 harness 만들기: create_agent + Middleware — `handbook/parts/PART-01/CH-03-custom-harness-middleware.ko.md`
- **CH-04** [standard] Middleware 훅 라이프사이클 — `handbook/parts/PART-01/CH-04-middleware-lifecycle.ko.md`
- **CH-05** [core] Harness Engineering 실전: eval로 harness hill-climbing — `handbook/parts/PART-01/CH-05-harness-hillclimbing.ko.md`
- **CH-06** [core] Agent Development Lifecycle (ADLC) — `handbook/parts/PART-01/CH-06-adlc.ko.md`
- **CH-07** [standard] Agentic Engineering 마인드셋: trace가 앱을 문서화한다 — `handbook/parts/PART-01/CH-07-agentic-engineering.ko.md`
- **CH-08** [standard] Harness는 곧 Memory다: open harness와 lock-in 회피 — `handbook/parts/PART-01/CH-08-harness-is-memory.ko.md`

## PART-02
- **CH-09** [core] 노드 단위 내결함성: RetryPolicy·TimeoutPolicy·error_handler — `handbook/parts/PART-02/CH-09-node-fault-tolerance.ko.md`
- **CH-10** [standard] SAGA·보상 트랜잭션(Compensation) — `handbook/parts/PART-02/CH-10-saga-compensation.ko.md`
- **CH-11** [core] Durable Execution과 체크포인트 모델(super-step·thread_id·재개) — `handbook/parts/PART-02/CH-11-durable-execution-checkpoint.ko.md`
- **CH-12** [core] Delta Channels: 체크포인트 폭증 방지 — `handbook/parts/PART-02/CH-12-delta-channels.ko.md`
- **CH-13** [standard] 프로덕션 런타임 능력 지도와 deepagents deploy(메커니즘) — `handbook/parts/PART-02/CH-13-production-runtime-deploy.ko.md`
- **CH-14** [standard] Autonomous Context Compression(self-compaction 도구) — `handbook/parts/PART-02/CH-14-autonomous-context-compression.ko.md`
- **CH-15** [standard] 토큰 스트림에서 에이전트 스트림으로(typed events·channels·namespaces·projections) — `handbook/parts/PART-02/CH-15-token-to-agent-streams.ko.md`
- **CH-16** [appendix] (부록) 프로덕션 Self-Healing 루프: 회귀탐지→Poisson 게이트→트리아지→자동 PR — `handbook/parts/PART-02/CH-16-production-self-healing.ko.md`

## PART-03
- **CH-17** [core] deepagents 입문: 4대 primitive와 멘탈 모델 — `handbook/parts/PART-03/CH-17-deepagents-intro.ko.md`
- **CH-18** [core] Subagents 설계: context 격리·general-purpose·베스트프랙티스 — `handbook/parts/PART-03/CH-18-subagents-design.ko.md`
- **CH-19** [core] Async/Background Subagents: fire-and-steer·Agent Protocol·5-tool — `handbook/parts/PART-03/CH-19-async-background-subagents.ko.md`
- **CH-20** [standard] Skills 입문: SKILL.md progressive disclosure (deepagents 통합 관점) — `handbook/parts/PART-03/CH-20-skills-deepagents-view.ko.md`
- **CH-21** [standard] Virtual Filesystem과 Backends — `handbook/parts/PART-03/CH-21-virtual-filesystem-backends.ko.md`
- **CH-22** [core] Context Compression: offloading 2종 + summarization + 회복가능성 eval — `handbook/parts/PART-03/CH-22-context-compression-deepagents.ko.md`
- **CH-23** [core] RubricMiddleware: 스스로 평가·교정하는 에이전트 — `handbook/parts/PART-03/CH-23-rubric-middleware.ko.md`
- **CH-24** [standard] Code Interpreter(REPLMiddleware): 모델 무관 PTC — `handbook/parts/PART-03/CH-24-code-interpreter-repl.ko.md`
- **CH-25** [standard] Harness Profiles: 모델별 튜닝으로 open-weight production화 — `handbook/parts/PART-03/CH-25-harness-profiles-tuning.ko.md`

## PART-04
- **CH-26** [core] 단일 vs 멀티 에이전트 결정 프레임워크 — `handbook/parts/PART-04/CH-26-single-vs-multi-agent.ko.md`
- **CH-27** [core] 네 가지 패턴: Subagents·Skills·Handoffs·Router — `handbook/parts/PART-04/CH-27-four-patterns.ko.md`
- **CH-28** [standard] 멀티 에이전트 성능 분석: model-call·token 비용 — `handbook/parts/PART-04/CH-28-multi-agent-performance.ko.md`
- **CH-29** [core] Subagents 심화: 구조화 출력 계약·병렬 실행(GTM Agent) — `handbook/parts/PART-04/CH-29-subagents-structured-output.ko.md`
- **CH-30** [core] 내부 코딩 에이전트: Open SWE & Deep Agents 합성 — `handbook/parts/PART-04/CH-30-internal-coding-agents.ko.md`
- **CH-31** [standard] 에이전틱 vs 결정론적 오케스트레이션: middleware로 신뢰성 — `handbook/parts/PART-04/CH-31-agentic-vs-deterministic.ko.md`
- **CH-32** [standard] General-Purpose vs Specialized: Fleet 두 유형과 graduation — `handbook/parts/PART-04/CH-32-general-vs-specialized.ko.md`
- **CH-33** [standard] 횡단 관심사: 메모리·HITL·evals 피드백 루프 — `handbook/parts/PART-04/CH-33-crosscutting-concerns.ko.md`

## PART-05
- **CH-34** [core] 지속 학습의 3계층: Model·Harness·Context — `handbook/parts/PART-05/CH-34-continual-learning-3layers.ko.md`
- **CH-35** [core] COALA 메모리 분류와 파일시스템-as-메모리 — `handbook/parts/PART-05/CH-35-coala-memory.ko.md`
- **CH-36** [standard] 메모리 저장과 백엔드: Postgres 위 VFS·Pluggable Backends — `handbook/parts/PART-05/CH-36-memory-backends.ko.md`
- **CH-37** [core] 메모리 쓰기 정책: Hot-Path·Background Consolidation·컴팩션 — `handbook/parts/PART-05/CH-37-memory-write-policy.ko.md`
- **CH-38** [standard] Skills as Long-Term Memory: 온디맨드 컨텍스트 — `handbook/parts/PART-05/CH-38-skills-as-memory.ko.md`
- **CH-39** [core] 메모리 거버넌스: HITL 승인·파일 검증·Prompt Injection 방어 — `handbook/parts/PART-05/CH-39-memory-governance.ko.md`
- **CH-40** [standard] Agent Builder 메모리 실전(End-User Operations) — `handbook/parts/PART-05/CH-40-agent-builder-memory-ops.ko.md`
- **CH-41** [core] Context Hub: 버전·태그·협업 홈과 langsmith hub CLI — `handbook/parts/PART-05/CH-41-context-hub.ko.md`
- **CH-42** [standard] Context Hub로 지속 학습 루프 닫기: LLM Wiki — `handbook/parts/PART-05/CH-42-context-hub-learning-loop.ko.md`
- **CH-43** [appendix] (부록) 열린 메모리 표준·시맨틱 검색·Episodic Roadmap — `handbook/parts/PART-05/CH-43-open-memory-roadmap.ko.md`

## PART-06
- **CH-44** [core] 왜 격리가 필요한가: 신뢰 불가 코드 실행 위협 모델 — `handbook/parts/PART-06/CH-44-why-isolation.ko.md`
- **CH-45** [core] Lethal Trifecta·Rule of Two: 공격 표면 좁히기 — `handbook/parts/PART-06/CH-45-lethal-trifecta-rule-of-two.ko.md`
- **CH-46** [core] 올바른 샌드박스 선택: 진짜 격리를 가르는 5기준 — `handbook/parts/PART-06/CH-46-choosing-sandbox.ko.md`
- **CH-47** [standard] LangSmith Sandboxes 기능 레퍼런스(microVM) — `handbook/parts/PART-06/CH-47-langsmith-sandboxes-ref.ko.md`
- **CH-48** [core] 두 연결 패턴: Agent-IN-Sandbox vs Sandbox-as-Tool — `handbook/parts/PART-06/CH-48-two-connection-patterns.ko.md`
- **CH-49** [core] Interpreter: 도구호출과 풀 샌드박스 사이 중간지대 — `handbook/parts/PART-06/CH-49-interpreter-middle-ground.ko.md`
- **CH-50** [standard] Programmatic Tool Calling(PTC)과 런타임 제어 — `handbook/parts/PART-06/CH-50-programmatic-tool-calling.ko.md`
- **CH-51** [standard] Interpreter Skills: 결정론적 루틴을 코드 모듈로 — `handbook/parts/PART-06/CH-51-interpreter-skills.ko.md`
- **CH-52** [core] Auth Proxy: 런타임 밖에서 자격증명·egress 통제 — `handbook/parts/PART-06/CH-52-auth-proxy.ko.md`
- **CH-53** [standard] 언제 무엇을: 실행 표면 선택과 워크로드 매핑 — `handbook/parts/PART-06/CH-53-execution-surface-mapping.ko.md`

## PART-07
- **CH-54** [core] 트레이스가 곧 문서다(Traces as Source of Truth) — `handbook/parts/PART-07/CH-54-traces-as-truth.ko.md`
- **CH-55** [core] 왜 agent observability는 다른가(비결정성·prompt sensitivity·무한 입력) — `handbook/parts/PART-07/CH-55-why-agent-observability.ko.md`
- **CH-56** [core] 3대 primitive: Runs·Traces·Threads — `handbook/parts/PART-07/CH-56-runs-traces-threads.ko.md`
- **CH-57** [core] feedback가 학습을 만든다: 4 출처·3계층 학습 — `handbook/parts/PART-07/CH-57-feedback-powers-learning.ko.md`
- **CH-58** [core] trace-centered improvement loop(7단계) — `handbook/parts/PART-07/CH-58-trace-improvement-loop.ko.md`
- **CH-59** [standard] production monitoring: 의사결정 품질·human judgment 스케일 — `handbook/parts/PART-07/CH-59-production-monitoring.ko.md`
- **CH-60** [standard] trace를 insight로: clustering(Insights Agent) — `handbook/parts/PART-07/CH-60-traces-to-insights.ko.md`
- **CH-61** [appendix] (부록) trace는 redaction이 필요하다: PII 정책 — `handbook/parts/PART-07/CH-61-trace-redaction-pii.ko.md`

## PART-08
- **CH-62** [core] 평가 준비: 에러 분석부터 success criteria — `handbook/parts/PART-08/CH-62-eval-readiness.ko.md`
- **CH-63** [core] 평가 레벨과 dataset 구성 — `handbook/parts/PART-08/CH-63-eval-levels-datasets.ko.md`
- **CH-64** [core] Grader 설계: guardrails vs evaluators, code/judge/human/pairwise — `handbook/parts/PART-08/CH-64-grader-design.ko.md`
- **CH-65** [standard] eval 실행과 반복: offline/online/ad-hoc, 다중 trial, 효율 지표 — `handbook/parts/PART-08/CH-65-eval-execution.ko.md`
- **CH-66** [core] Deep Agents eval 아키텍처: 카테고리·ideal trajectory·효율 지표 — `handbook/parts/PART-08/CH-66-deep-agents-eval-arch.ko.md`
- **CH-67** [standard] 효율적 verifier: batch vs per-criterion·저렴한 모델(Harvey LAB) — `handbook/parts/PART-08/CH-67-efficient-verifiers.ko.md`
- **CH-68** [standard] 저렴한 trace judge 만들기: open-model fine-tuning(Fireworks) — `handbook/parts/PART-08/CH-68-cheap-trace-judge.ko.md`
- **CH-69** [standard] 재사용 evaluator와 template 라이브러리(openevals) — `handbook/parts/PART-08/CH-69-reusable-evaluators.ko.md`
- **CH-70** [core] improvement loop 속 human judgment: Align Evals·annotation·golden dataset — `handbook/parts/PART-08/CH-70-human-judgment-loop.ko.md`
- **CH-71** [core] LangSmith Engine: agent를 개선하는 agent — `handbook/parts/PART-08/CH-71-langsmith-engine.ko.md`
- **CH-72** [standard] skill 평가하기: coding agent로 control-vs-skill 비교 — `handbook/parts/PART-08/CH-72-evaluating-skills.ko.md`
- **CH-73** [standard] production readiness와 promotion gate: regression suite·CI/CD·flywheel — `handbook/parts/PART-08/CH-73-promotion-gate.ko.md`

## PART-09
- **CH-74** [core] 모델 경계의 경제학: Model Neutrality 멘탈 모델 — `handbook/parts/PART-09/CH-74-model-neutrality.ko.md`
- **CH-75** [core] LangSmith LLM Gateway: runtime governance — `handbook/parts/PART-09/CH-75-llm-gateway.ko.md`
- **CH-76** [core] Coding agent spend 예측: budget 차원·MDM 롤아웃·dogfooding 교훈 — `handbook/parts/PART-09/CH-76-coding-agent-spend.ko.md`
- **CH-77** [core] Open model이 임계점을 넘다: 비용·지연 경제학·one-line swap — `handbook/parts/PART-09/CH-77-open-models-threshold.ko.md`
- **CH-78** [standard] Multi-model 라우팅과 runtime model swapping — `handbook/parts/PART-09/CH-78-multi-model-routing.ko.md`
- **CH-79** [standard] 모델 선택을 evals로 right-sizing — `handbook/parts/PART-09/CH-79-model-rightsizing-evals.ko.md`
- **CH-80** [appendix] (부록) Enterprise 라우팅: NVIDIA Nemotron 티어링·NIM — `handbook/parts/PART-09/CH-80-enterprise-routing-nvidia.ko.md`
- **CH-81** [standard] 모델 경계를 코드로 강제(applied): ModelGatewayPort·TokenBudget — `handbook/parts/PART-09/CH-81-model-boundary-as-code.ko.md`

## PART-10
- **CH-82** [core] Skills 시스템: progressive disclosure로 전문성 주입(정본) — `handbook/parts/PART-10/CH-82-skills-system.ko.md`
- **CH-83** [standard] LangSmith CLI: agent-native terminal 루프 — `handbook/parts/PART-10/CH-83-langsmith-cli.ko.md`
- **CH-84** [standard] Fleet Skills: 회사 지식 코드화·공유 — `handbook/parts/PART-10/CH-84-fleet-skills.ko.md`
- **CH-85** [core] LangSmith Agent Builder: 프롬프트→배포된 no-code agent — `handbook/parts/PART-10/CH-85-agent-builder.ko.md`
- **CH-86** [standard] Template Library와 Arcade MCP Gateway — `handbook/parts/PART-10/CH-86-template-library-arcade.ko.md`
- **CH-87** [core] 두 가지 agent 인가: Assistants vs Claws — `handbook/parts/PART-10/CH-87-agent-authorization.ko.md`
- **CH-88** [core] LangSmith Fleet: enterprise agent 워크스페이스 운영 — `handbook/parts/PART-10/CH-88-langsmith-fleet.ko.md`
- **CH-89** [standard] Deploy CLI와 LangGraph 배포: CI/CD — `handbook/parts/PART-10/CH-89-deploy-cli.ko.md`
- **CH-90** [standard] Managed Deep Agents: API-first 호스팅 런타임(운영) — `handbook/parts/PART-10/CH-90-managed-deep-agents.ko.md`
- **CH-91** [core] 보안의 단일 enforcement seam: middleware·Cisco AI Defense — `handbook/parts/PART-10/CH-91-security-enforcement-seam.ko.md`
- **CH-92** [standard] EU AI Act 준수 운영 인프라: tracing·evaluators·HITL·data residency — `handbook/parts/PART-10/CH-92-eu-ai-act.ko.md`
- **CH-93** [appendix] (부록) SmithDB: observability 데이터 레이어 — `handbook/parts/PART-10/CH-93-smithdb.ko.md`
- **CH-94** [appendix] (부록) SmithDB Full-Text Search: object storage용 inverted index — `handbook/parts/PART-10/CH-94-smithdb-fts.ko.md`
- **CH-95** [appendix] (부록) Mission Control: self-hosted LangSmith day-2 운영 — `handbook/parts/PART-10/CH-95-mission-control.ko.md`
- **CH-96** [appendix] (부록) LangChain Labs와 continual learning 비전 — `handbook/parts/PART-10/CH-96-langchain-labs.ko.md`

## PART-11
- **CH-97** [standard] Headless Tools(client-side tool execution)와 Self-Testing Docs(SKILL.md+CI) — `handbook/parts/PART-11/CH-97-carveout-patterns.ko.md`

## PART-12
- **CH-100** [appendix] (사례) Context Engineering 현장 증거(dynamic skills·tool loading·cache·pruning) — `handbook/parts/PART-12/CH-100-context-engineering-field.ko.md`
- **CH-101** [appendix] (사례) 추론은 모델·실행은 코드: Sandboxed Code Execution — `handbook/parts/PART-12/CH-101-reasoning-model-execution-code.ko.md`
- **CH-102** [appendix] (사례) Grounded Citations·Confidence 리서치 에이전트 — `handbook/parts/PART-12/CH-102-grounded-citations-research.ko.md`
- **CH-103** [appendix] (사례) LangSmith를 관측·평가 단일 기반으로 — `handbook/parts/PART-12/CH-103-langsmith-single-foundation.ko.md`
- **CH-104** [appendix] (사례) Evaluation-Driven Development·Evals-as-Code/GitOps(monday) — `handbook/parts/PART-12/CH-104-evals-as-code-gitops.ko.md`
- **CH-105** [appendix] (사례) 하드코딩 파이프라인→Deep Agents 마이그레이션과 ROI — `handbook/parts/PART-12/CH-105-migration-roi.ko.md`
- **CH-106** [appendix] (사례) 규제 산업의 Trace=감사 산출물(FSI·Pharma) — `handbook/parts/PART-12/CH-106-regulated-trace-audit.ko.md`
- **CH-107** [appendix] (사례) 비기술자가 에이전트를 만든다: Self-Serve·Prompt-as-Spec(Lyft) — `handbook/parts/PART-12/CH-107-self-serve-prompt-as-spec.ko.md`
- **CH-108** [appendix] (사례) 에이전트 UX·평가 인터페이스(Insights Agent·Polly) — `handbook/parts/PART-12/CH-108-agent-ux-eval-interface.ko.md`
- **CH-98** [appendix] (사례) Supervisor + Subagent Fan-Out 아키텍처 — `handbook/parts/PART-12/CH-98-supervisor-fanout.ko.md`
- **CH-99** [appendix] (사례) 공유 파일시스템을 협업 메모리로(Workpapers) — `handbook/parts/PART-12/CH-99-shared-fs-collab-memory.ko.md`

