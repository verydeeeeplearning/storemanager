# PLAN76 실제 Docker 이미지 빌드·기동 검증

후속 [서울 Cloud 시험](../p6-cloud/REPORT_trial_20261105.md)에서 migration 계정 재개 경로를 수정해 새 이미지·코드 hash `fea02c…`를 검증했습니다. 이 문서의 `c53dc0…`·이미지·전체 검사 수치는 그 이전 ABI 수정 묶음의 이력입니다.

기준일: 2026-11-05 · 상태: 실제 local image·격리 기동과 ABI 수정 전체 게이트 통과, 운영/Cloud 미인수 · W 미커밋

## 1. 요청과 경계

사용자가 Docker를 켜서 실제 이미지 빌드·기동 검증을 진행하도록 지시했습니다. Docker Desktop을 시작해 Linux Engine 29.8.2를 확인하고 API/dispatcher 공유 이미지와 별도 OKF 인입 이미지를 빌드했습니다. 이미지는 로컬에만 보관했고 registry push·GCP 프로젝트 API·자원 생성·배포·유료 모델 호출은 하지 않았습니다. 빌드의 공개 package/model 다운로드와 실제 고객 자료·공급자 추론 요청을 구분합니다.

검증 컨테이너는 별도 task label과 고유 이름을 썼고 `--network none`으로 실행했습니다. API는 read-only root, non-root 65532, capability 제거와 no-new-privileges를 적용했습니다. 모델 key·실제 DSN·고객 자료·host volume은 주지 않았습니다. 테스트가 만든 컨테이너만 정리했으며 Docker 엔진과 로컬 이미지는 남겼습니다. 기존 다른 프로젝트의 컨테이너·볼륨·cache를 변경하거나 prune하지 않았습니다.

## 2. 실제 기동에서 발견한 실패와 수정

첫 API 이미지는 빌드 자체는 성공했지만 기본 uvicorn 진입점이 `sqlite3` import에서 종료됐습니다. 원인은 고정된 Wolfi base의 **glibc 2.43-r11**과 새로 내려받은 **sqlite-libs 3.54.1-r0**의 ABI 차이였습니다. 원본 오류는 `GLIBC_2.44 not found`이며 API root → remote execution 조립 import → ledger → sqlite3 경로에서 처음 실패했습니다. Agent 모델 판단이나 PG 업무 오류가 아닙니다.

이 실패를 실제 이미지의 stdlib/실행 bundle 검사로 재현했습니다. [첫 기동 로그](evidence/checks/api-failed-startup.log), [RED 회귀](evidence/checks/red-image-stdlib.log)를 보존합니다. [공식 SQLite package 정의](https://raw.githubusercontent.com/wolfi-dev/os/main/sqlite.yaml)도 glibc 2.43→2.44 전환을 명시합니다.

`deploy/api/Dockerfile`에서 Wolfi base를 `sha256:771146c2dfc880902a185f060c3db5571473c46b267edd98c3119c83068dfb61`로 다시 고정하고 SQLite 3.54.1-r0을 명시했습니다. Python 3.12.13-r10·tzdata pin은 유지했습니다. 이미지 build 단계에 **실제 sqlite3·ssl import와 SELECT 1**을 추가해 같은 ABI 문제가 서버 실행까지 숨어 있지 않게 했습니다. [Chainguard base 문서](https://images.chainguard.dev/directory/image/wolfi-base/overview)와 실제 registry digest·설치 package를 대조했습니다. 취약점 0건을 새로 스캔했다는 주장은 하지 않습니다.

## 3. 실제 이미지와 관측 결과

| 대상 | 최종 local image ID | 관측 결과 |
|---|---|---|
| API·dispatcher | `sha256:18c6450dd4470289c049ea0b710e876acfd11610d02756a38f95d59540f232ac` | build 내 SQLite/SSL 검사 통과, 기본 uvicorn 기동·Docker health healthy·HTTP 확인, dispatcher OFF exit 2 |
| OKF 별도 이미지 | `sha256:33432111d47b7064b645d8d49d040ff8013fb177ad3dcbb24f2f3e4c20ba1902` | 실제 build 통과, bundle 10개와 같은 코드 해시 확인, 기본 purge 진입점이 service DSN 미설정으로 exit 2 |

두 이미지에서 계산한 실행 코드 해시는 **`sha256:c53dc0245e40e466aaf6378c1017d1ec047de556b4f16877df8138f8ce9f0844`**로 현재 host 코드와 같습니다. API Dockerfile이 바뀌어 이전 staging bundle의 `26b923…`와 다릅니다. 이전 frozen manifest/run을 새 이미지에서 임의 재사용하면 안 됩니다. 위 ID는 로컬 OCI 이미지의 식별자이며 실제 GCP registry에 push한 배포 인수가 아닙니다.

API는 합성 **APP_ENV=dev** 설정으로 실행했습니다. 실제 자격 증명·DB 없이 원격 실행을 껐습니다. `/healthz` 200, `/readyz` 200, Docker HEALTHCHECK healthy를 확인했습니다. **ready 응답의 checked/failed 목록은 비어 있습니다.** 따라서 이 결과는 기본 프로세스 기동 확인이며 실제 DB·auth·Cloud adapter나 Agent 업무가 준비됐다는 뜻이 아닙니다. 새 API smoke의 이미지 stdlib/hash와 HTTP/dispatcher 검사 2개는 **2 passed**였습니다. [actual smoke 로그](evidence/checks/api-image-smoke.log)를 따릅니다.

별도의 **APP_ENV=prod 미구성** 기동은 `TICK_SHARED_SECRET` 누락으로 exit 1이었습니다. guard를 완화하거나 가짜 운영 자격으로 우회하지 않았습니다. [운영 설정 누락 거절](evidence/checks/prod-unconfigured.log)을 보존합니다. 실제 production 시작에는 나머지 인증·DB·artifact·adapter 설정까지 별도 준비·검증이 필요합니다.

API는 Python 3.12.13·glibc 2.44·SQLite 3.54.1, langgraph 1.2.11·core 1.5.4·DeepSeek 1.1.0·OpenAI 3.28.0입니다. 별도 워커는 Python 3.12.16·SQLite 3.46.1, core 1.7.6·DeepSeek 1.1.1·OpenAI 3.46.0·MinerU 3.4.0·torch 2.12.1+cpu였습니다. API는 frozen uv lock을 사용하고 워커는 기존 pip 범위/별도 stack을 사용하므로 **같은 source bundle hash를 같은 의존성 환경으로 해석하지 않습니다.** 실제 인입/파기·RAG/LLM 업무와 전체 dependency 동등성은 이번에 인수하지 않았습니다. API에 langgraph-api가 없는 것은 별도 Agent Server 배포와 구분하며 본 이미지를 Native Server로 기동한 것은 아닙니다.

## 4. 회귀와 묶음 검증

`test/integration/test_plan76_container_smoke.py`는 명시적 opt-in과 immutable local image ID가 있을 때만 Docker를 실행합니다. 일반 전체 검사에서는 기본 skip입니다. 실제 image에서 stdlib ABI, non-root, 파일/해시, default API HTTP·Docker health, dispatcher OFF와 network none을 확인하고 label을 대조한 뒤 자기 컨테이너만 제거합니다. build 단계의 stdlib guard는 향후 image build 때도 실행됩니다.

초기 관련 패키징/hash 단위는 26 passed·1 skipped였습니다. 확장 회귀는 731 passed·1 skipped 뒤 이전 base digest를 고정한 기대값 1개가 실패했습니다. 새 immutable digest와 SQLite pin·build guard로 해당 계약을 갱신하고 최종 영향 검사는 **47 passed·1 skipped**로 통과했습니다. skip은 호스트의 symlink 생성 조건입니다. 새 stdlib 회귀는 첫 이미지에서 실패한 뒤 수정 이미지에서 통과했습니다. 기존 root Python·pnpm lock, 공유 `.venv`는 바꾸지 않았습니다. 이 묶음에서는 새로운 Agent 업무 입력→모델→도구→저장을 실행하지 않았으며 과거 P6-C의 실모델 trace 6회를 새 image의 검증으로 바꾸어 기록하지 않습니다.

최종 전체 `pnpm run verify:full`은 **2026-11-05 13:53:02 KST**에 exit 0으로 끝났습니다. 소스·설정 **10,329개**, Markdown **733개**가 검사 전후 같았습니다. 백엔드: `12891 passed, 5077 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 2058.45s (0:34:18)`. 보안: `1125 passed, 1052 skipped, 15792 deselected, 1 warning in 115.53s (0:01:55)`. 웹은 4682 passed·6 skipped입니다. 정적 검사·타입·Node·모바일·OpenAPI·웹 빌드도 통과했습니다. 일반 전체 검사에서 Docker opt-in/key/live flag를 제거했고 DB/KP는 loopback 9번 포트로 차단했습니다. 앞 절의 실제 Docker 2개는 별도 검증이며 건너뛴 항목을 실행 통과로 세지 않습니다.

[고정 입력과 종료](evidence/full-gate.json), [전체 로그](evidence/checks/full-gate.log), [image 관측](evidence/image-qualification.json), [최종 재조회와 증분 bundle](evidence/closeout.json)을 보존합니다. 결과 문서는 검사 종료 뒤에만 갱신했고 코드 입력은 유지했습니다. root lock·HEAD·평가 포트·검증 컨테이너와 비밀 값 비포함을 재조회합니다. 이 bundle은 직전 staging 종료 기준의 증분이며 전체 저장소 사본이 아닙니다.

기존 검사 로그와 같은 DB pool 종료 경고 16건·종료된 logging stream 오류 32건·JSDOM navigation 메시지 12건을 확인했습니다. [경고 비교](evidence/warning-review.json)를 보존했으며 이 오류들을 이번 수정으로 해결했다고 기록하지 않습니다. Node 14개·동결된 모바일 회귀 61개도 통과했습니다.

## 5. 남은 범위

실제 운영 설정의 API 시작·DB/auth/adapter·Secret·manifest 결속, 새 project/billing·state·배포 승인, Cloud Dedicated·checkpoint 암호화/TTL/격리·복구·삭제, 배포된 trace/DB/사용자 화면·Agent 업무 인수는 남습니다. 실제 registry 게시와 취약점/전체 worker dependency 검증도 별도입니다. 실행 기본 OFF와 D62-12·예산·커밋/푸시 경계를 유지합니다.
