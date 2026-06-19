# Implementation Plan: 핸드북 학습 사이트 (Handbook Learning Site)

**Status**: ✅ Complete (2026-06-19)
**Started**: 2026-06-19
**Last Updated**: 2026-06-19
**Deliverable**: 기존 `reference/Langchain/playbook/handbook/`(109장) 위에 얹는 MkDocs Material 학습 표면.

## Overview

### Feature Description
PLAN_30이 완성한 109개 한국어 핸드북 챕터를 팀원이 **학습**할 수 있게, 콘텐츠 rewrite 없이 읽기 좋은 정적 문서 사이트로 띄운다. 역할별(김태환/김민수/황동건) 학습 경로 3개를 진입 표면으로 제공한다.

### 사용자 확정 스코프
- 콘텐츠 **rewrite 없음** — 기존 `*.ko.md` 본문 그대로 노출.
- 정적 문서 사이트(**MkDocs Material**), **로컬 전용**(`mkdocs serve`, 외부 공개 없음).
- **역할 트랙 3개** 모두 제공.
- 진행 추적·퀴즈 **없음**.
- 각 챕터 상단의 ```json front-matter는 **빌드 시 숨김**(디스크 본문은 불변).

### Success Criteria
- [x] `mkdocs build --strict` 통과(109장 + 지도 + 학습 4페이지 nav, 깨진 링크 0).
- [x] front-matter(machine metadata) 렌더 결과에서 숨김 — 본문 디스크 byte-unchanged.
- [x] mermaid 다이어그램 렌더(`<div class="mermaid">`), 다크모드·전문검색 동작.
- [x] `validate_playbook.py` exit 0 (handbook_chapters 109, ungrounded 0, docs_link_only_misuse 0).
- [x] round-trip 안전: scaffold 재실행해도 109 bodies + learn 페이지 보존.

## Architecture Decisions

| Decision | Rationale | Trade-offs |
|----------|-----------|------------|
| 학습 레이어를 본문과 분리(`handbook/learn/` + nav만) | 콘텐츠 불변·rewrite 0 | 트랙 페이지에 챕터 링크 수기 유지 |
| `mkdocs.yml`을 `index.jsonl`에서 자동 생성 | 챕터 증감 시 스크립트 재실행만 | 생성 스크립트 1개 추가 |
| front-matter는 빌드 훅으로 in-memory strip | 디스크 본문 불변 → scaffold/round-trip 안전 | 훅 1개 |
| 로컬 전용 호스팅 | 내부 contract 인용·블로그 파생 콘텐츠 → 외부 비공개 | 링크 공유 불가(필요 시 추후 배포) |

### 파이프라인 비파괴 근거
`validate_playbook.py`는 `handbook/index.jsonl`의 행만 검증(디렉터리 글롭 없음)하고, round-trip 테스트는 `*.ko.md`만 본다. 따라서 `learn/*.md`·`mkdocs.yml`·`mkdocs_hooks.py` 추가는 검증/스캐폴드와 무관. (검증 완료.)

## 산출물 (파일)
| 경로 | 역할 |
|------|------|
| `mkdocs.yml` (레포 루트) | **자동 생성** 설정+nav. 손편집 금지 — 스크립트로 재생성. |
| `mkdocs_hooks.py` (레포 루트) | `on_page_markdown`에서 ```json front-matter fence를 strip(디스크 불변). |
| `reference/Langchain/playbook/tools/gen_mkdocs_nav.py` | `index.jsonl` → `mkdocs.yml` nav 재생성. |
| `reference/Langchain/playbook/handbook/index.md` | 사이트 루트 홈(`/`) — 학습 시작·트랙 선택·챕터 읽는 법. |
| `reference/Langchain/playbook/handbook/learn/tracks/{ai-design,swe,biz}.md` | 역할별 학습 경로(기존 챕터로 링크). |
| `requirements-docs.txt` | `mkdocs-material` 의존성. |
| `.gitignore` | `site/`(빌드 산출물) 제외. |

## 실행 / 유지보수
```bash
pip install -r requirements-docs.txt          # 최초 1회
mkdocs serve                                   # 레포 루트 → http://127.0.0.1:8000
mkdocs build --strict                          # 정적 빌드(site/)

# 챕터 추가/제거 후 nav 재생성:
python reference/Langchain/playbook/tools/gen_mkdocs_nav.py
```

## Notes & Learnings
- MkDocs `--strict`는 nav 누락 .md를 에러로 잡으므로, nav를 `index.jsonl` 전수로 생성해 누락 0을 보장.
- PART-12 정렬은 문자열이 아닌 챕터 번호(int)로 natural sort(CH-98/99가 CH-100 뒤로 가지 않게).
- mermaid는 Material superfences `custom_fences` 설정 시 자동 번들 — 별도 JS 추가 불필요.
- 트랙 페이지의 챕터 링크는 수기라 챕터 슬러그가 바뀌면 깨질 수 있음 → 변경 시 `mkdocs build --strict`로 회귀 감지.
