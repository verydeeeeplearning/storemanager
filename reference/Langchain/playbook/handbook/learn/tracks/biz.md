# Biz·GTM 트랙 — 비개발 (황동건)

**목표** — 코드 없이도 "에이전트가 무엇이고, 왜 이렇게 만들고, 비용·리스크·규제는 어떤가"를 이해해서 GTM·의사결정에 쓴다.

> **읽는 법**: 각 챕터에서 **"핵심 개념(Mental Model)"**, **"결정 표 / Use-When·Avoid-When"**, **"Worked Example"**, **"사례 연구"**만 읽으세요. **"코드 워크스루"** 절은 건너뛰어도 됩니다. mermaid 다이어그램은 큰 그림 잡는 데 도움이 됩니다.

## 1단계 — 에이전트가 뭔지 (개념만)

1. [CH-01 에이전트란 무엇인가: Agent = Model + Harness](../../parts/PART-01/CH-01-agent-anatomy.ko.md) — *Mental Model 절만*
2. [CH-02 Loop Engineering: 에이전트가 일하는 방식](../../parts/PART-01/CH-02-loop-engineering.ko.md) — *그림 위주*
3. [CH-06 Agent Development Lifecycle (ADLC)](../../parts/PART-01/CH-06-adlc.ko.md) — 에이전트는 "한 번 만들고 끝"이 아니라 계속 개선되는 제품
4. [CH-07 Agentic Engineering 마인드셋: trace가 앱을 문서화한다](../../parts/PART-01/CH-07-agentic-engineering.ko.md)

## 2단계 — 단일 vs 멀티, 그리고 빌드 vs 노코드

5. [CH-26 단일 vs 멀티 에이전트 결정 프레임워크](../../parts/PART-04/CH-26-single-vs-multi-agent.ko.md) — *결정 표 위주*
6. [CH-85 Agent Builder: 프롬프트 → 배포된 no-code agent](../../parts/PART-10/CH-85-agent-builder.ko.md) — 비개발자가 직접 에이전트를 만드는 길
7. [CH-107 비기술자가 에이전트를 만든다: Self-Serve·Prompt-as-Spec (Lyft 사례)](../../parts/PART-12/CH-107-self-serve-prompt-as-spec.ko.md)

## 3단계 — 비용·모델 경제학 (GTM에 직결)

8. [CH-74 모델 경계의 경제학: Model Neutrality](../../parts/PART-09/CH-74-model-neutrality.ko.md)
9. [CH-77 Open model이 임계점을 넘다: 비용·지연 경제학](../../parts/PART-09/CH-77-open-models-threshold.ko.md)
10. [CH-76 Coding agent spend 예측: 예산 차원](../../parts/PART-09/CH-76-coding-agent-spend.ko.md) — *Mental Model·결정 표만*

## 4단계 — 신뢰·리스크·규제 (고객 설득 포인트)

11. [CH-54 트레이스가 곧 문서다 — "에이전트가 무엇을 했는지" 증명](../../parts/PART-07/CH-54-traces-as-truth.ko.md)
12. [CH-45 Lethal Trifecta·Rule of Two: 보안 위험을 쉽게 설명하는 틀](../../parts/PART-06/CH-45-lethal-trifecta-rule-of-two.ko.md) — *개념만*
13. [CH-92 EU AI Act 준수 운영 인프라](../../parts/PART-10/CH-92-eu-ai-act.ko.md) — 규제 대응
14. [CH-106 규제 산업의 Trace=감사 산출물 (FSI·Pharma 사례)](../../parts/PART-12/CH-106-regulated-trace-audit.ko.md)

## 5단계 — 사례 연구 (가장 실전적, 골라 읽기)

실제 기업이 에이전트를 어떻게 도입하고 무슨 성과를 냈는지. **여기가 GTM 스토리의 보고입니다.**

- [CH-105 하드코딩 파이프라인 → Deep Agents 마이그레이션과 ROI](../../parts/PART-12/CH-105-migration-roi.ko.md)
- [CH-98 Supervisor + Subagent Fan-Out 아키텍처](../../parts/PART-12/CH-98-supervisor-fanout.ko.md)
- [CH-99 공유 파일시스템을 협업 메모리로 (Workpapers)](../../parts/PART-12/CH-99-shared-fs-collab-memory.ko.md)
- [CH-102 Grounded Citations·Confidence 리서치 에이전트](../../parts/PART-12/CH-102-grounded-citations-research.ko.md)
- [CH-104 Evaluation-Driven Development (monday 사례)](../../parts/PART-12/CH-104-evals-as-code-gitops.ko.md)
- [CH-108 에이전트 UX·평가 인터페이스](../../parts/PART-12/CH-108-agent-ux-eval-interface.ko.md)
- 나머지: [CH-100](../../parts/PART-12/CH-100-context-engineering-field.ko.md)·[CH-101](../../parts/PART-12/CH-101-reasoning-model-execution-code.ko.md)·[CH-103](../../parts/PART-12/CH-103-langsmith-single-foundation.ko.md)

!!! tip "막히는 용어가 나오면"
    상단 검색으로 그 용어가 처음 설명된 챕터를 찾거나, [전체 핸드북 지도](../../handbook-map.md)에서 `[core]` 표시된 챕터의 "핵심 개념" 절만 읽어보세요. `[standard]`/`[appendix]`는 비개발 트랙에선 건너뛰어도 됩니다.

---

→ 더 깊이 들어가고 싶으면 [AI 설계 트랙](ai-design.md)으로.
