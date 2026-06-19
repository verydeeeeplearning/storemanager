# LangChain 에이전트 핸드북 — 학습 시작

이 사이트는 `reference/Langchain/playbook/handbook/`의 **109개 한국어 챕터**를 그대로 읽기 좋게 띄운 학습 표면입니다. 콘텐츠는 다시 쓰지 않았고, 여기서는 **어디서 시작해서 어떤 순서로 읽을지**만 안내합니다.

> 109장을 1번부터 끝까지 읽는 건 권하지 않습니다. 아래에서 **자기 역할 트랙**을 골라 그 순서대로 읽으세요. 전체 목록이 필요하면 [전체 핸드북 지도](handbook-map.md)를 보면 됩니다.

## 역할별 학습 트랙

| 트랙 | 대상 | 무엇을 배우나 |
|------|------|----------------|
| [AI 설계 트랙](learn/tracks/ai-design.md) | 김태환 (AI 설계) | 에이전트 아키텍처 전반 — 멘탈모델·deepagents·멀티에이전트·메모리·평가까지 깊게 |
| [SWE·앱 아키텍처 트랙](learn/tracks/swe.md) | 김민수 (Main SWE) | 구현 중심 — 런타임·내결함성·deepagents 구현·샌드박스·관측·배포·보안 |
| [Biz·GTM 트랙 (비개발)](learn/tracks/biz.md) | 황동건 (Biz/GTM) | 코드는 건너뛰고 멘탈모델·사례·비용·거버넌스 위주 |

## 챕터 읽는 법

각 챕터는 같은 구조를 따릅니다. 모르는 챕터를 만나면 이 순서로 훑으면 빠릅니다.

1. **핵심 개념 (Mental Model)** — 한 문장 멘탈모델. 여기만 읽어도 절반은 이해됩니다.
2. **아키텍처 다이어그램** — mermaid/ascii 그림.
3. **코드 워크스루** — 주석 달린 의사코드/예제. *비개발자는 건너뛰어도 됩니다.*
4. **결정 표 · Use-When / Avoid-When** — 언제 쓰고 언제 피하나.
5. **Failure Modes & Troubleshooting** — 실패 패턴과 처방.
6. **Worked Example** — 실제 적용 시나리오.

!!! note "본문에 보이는 인용 토큰"
    문장 끝의 `[src: ...]` / `[contract: ...]`는 그 주장의 **출처 표시**입니다. 학습할 때는 무시해도 되고, "이 주장의 근거가 어디냐"가 궁금할 때만 따라가면 됩니다. 자세한 규칙은 [CH-00 핸드북 읽는 법](parts/PART-00/CH-00-reading-guide.ko.md)에 있습니다.

!!! tip "검색"
    상단 검색창에서 용어(예: `middleware`, `subagent`, `eval`)로 바로 챕터를 찾을 수 있습니다.

## 실행 방법 (사이트 띄우기)

```bash
pip install mkdocs-material   # 최초 1회
mkdocs serve                  # 레포 루트에서
# → http://127.0.0.1:8000 접속 (포트 충돌 시: mkdocs serve -a 127.0.0.1:8765)
```

챕터가 추가/변경되면 nav 재생성:

```bash
python reference/Langchain/playbook/tools/gen_mkdocs_nav.py
```
