# PLAN76 P0 진행 기록

기준일: 2026-11-03 · 상태: 로컬·Cloud 기본 검증 확인, P1 범위·배포 처리 판단 전

사용자의 계속 진행 지시와 키 설정 뒤 APAC 무료 Serverless Small 시험 배포 1개를 만들었습니다. 로컬 시험 104개, Cloud 시험 6개와 정상 수신 trace 44개·span 560개를 대조했습니다. TTL 실제 삭제도 확인했으나 만료 즉시 접근 차단과 같은 뜻은 아닙니다. **최신 사실·실행 근거·한계는 [Cloud 검증 기록](CLOUD_verification_20261103.md)이 정본입니다.** 다음 범위는 [P1 계획 초안](../p1/PLAN_p1_20261103.md)으로 정리했으며 구현·잠금 파일 변경 승인은 아직 받지 않았습니다.

## 구현 범위와 실행 경계

코드는 W의 `deploy/langsmith/p0_probe/`입니다. 시험 graph, tenant 인증·인가, 통계 계산, 실행 중 스트림과 종료 후 run·checkpoint 대조, 측정 CLI와 실제 HTTP 반례를 구현했습니다. 기본 배포 설정은 Python 3.12·API 0.13.3이며, 로컬 실행 환경은 Windows·Python 3.13.12입니다. 두 환경이 같다고 주장하지 않습니다.

앞 로컬 시험은 합성 자료를 쓰는 실제 로컬 Agent Server이며 외부 trace 전송을 껐습니다. 후속 Cloud 시험에서는 합성 graph만 실행하고 수신 trace를 직접 읽었습니다. 두 시험 모두 실제 모델·제품 Agent·업무 DB·실제 매장 효과 인수는 아닙니다.

`src/`, `uv.lock`, `pyproject.toml`의 작업 전 SHA-256은 `evidence/baseline-before.json`에 보존했습니다. 공유 `.venv`는 패키지를 바꾸지 않았습니다. 별도 환경은 `tmp/plan76-p0e-20261103/` 아래에 있습니다. 기존 다른 작업의 pytest 프로세스를 발견했으나 중지·수정하지 않았습니다.

최종 대조에서 위 파일 1,261개의 해시가 같고, P0 코드에 `src`·`test` import와 실제 자격 증명 값이 없음을 확인했습니다. `evidence/verification-summary.json`과 `evidence/p0-probe-source.zip`은 첫 로컬 묶음의 보관본입니다. 후속 Cloud 요약과 실제 업로드 소스 해시는 `evidence/cloud-v1/verification-summary.json`, `uploaded-source-manifest.json`을 따릅니다. 최신 P0 소스·시험 검토용 ZIP은 `evidence/cloud-v1/p0-current-source.zip`입니다.

## TDD와 실행 증거

- `evidence/red.log`, `red.xml`: 인증·graph·통계 모듈이 없는 상태의 수집 오류 3개입니다. 시험을 구현보다 먼저 작성했습니다.
- `evidence/runner-red.log`: 측정 CLI 구현 전의 모듈 부재입니다.
- `evidence/pytest-final.log`, `pytest-final.xml`, `coverage-final.xml`: 최종 P0 시험·커버리지 결과입니다.
- `evidence/measurement-same-thread.json`, `measurement-new-thread.json`: 각각 첫 실행 1개와 후속 실행 20개입니다. 각 run의 단계 순서, 저장 상태와의 일치, ID, 시각, 측정값을 보존합니다. 같은 thread에서도 앞 실행의 시각 목록이 섞이지 않는지 확인했습니다.
- `evidence/validate.log`, `dockerfile-generate.log`, `Dockerfile.probe`: 설정 검사와 로컬 Dockerfile 생성 근거입니다. Docker 이미지를 빌드·푸시하거나 배포를 생성한 것은 아닙니다. 생성된 Dockerfile의 빌드 문맥은 P0 코드 디렉터리입니다.

첫 로컬 묶음은 **80개 통과, 실패·오류·건너뜀 0개, 4개 core 모듈의 branch 포함 커버리지 93.4%**입니다. 후속 배포·Cloud 검증 코드까지 포함한 최신 묶음은 **로컬 104개·Cloud 6개 통과, 6개 모듈 커버리지 88.3%**입니다. 후자의 커버리지는 로컬 pytest와 실제 Cloud의 읽기 전용 trace·TTL 조회를 함께 수집한 값입니다. 분모와 실행 경계를 구분합니다.

최신 계획서 센서 6개 파일과 계층 경계의 관련 검사 **62개**가 통과했습니다(`harness-cloud-final.log`). 전체 ruff·포맷·src mypy(1,016개)와 P0 14개 Python 파일의 정적 검사도 통과했습니다. 공유 환경의 sync를 피하려고 `uv run --frozen --no-sync`를 사용했습니다. 실제 전체 제품 `verify:full`을 실행한 결과는 아닙니다.

실행 명령은 다음과 같습니다. 커버리지·XML·로그는 이 폴더의 `evidence/`로 지정했고, 토큰·trace 관련 하위 환경은 시험 fixture에서 제한했습니다.

```powershell
uv run --frozen --no-sync pytest -p no:cacheprovider deploy/langsmith/p0_probe/tests --cov=auth --cov=probe_graph --cov=summarize --cov=run_probe --cov-branch --cov-fail-under=80 --cov-report=term-missing
uv lock --check
uv run --frozen --no-sync ruff check .
uv run --frozen --no-sync ruff format --check .
uv run --frozen --no-sync mypy
uv run --frozen --no-sync mypy --follow-imports=silent deploy/langsmith/p0_probe/auth.py deploy/langsmith/p0_probe/probe_graph.py deploy/langsmith/p0_probe/summarize.py deploy/langsmith/p0_probe/run_probe.py
uv run --frozen --no-sync langgraph validate --config deploy/langsmith/p0_probe/langgraph.json
```

확인한 HTTP 반례는 토큰 없음·알 수 없는 토큰, 다른 tenant의 thread·상태·이력·run 목록 조회·run 생성·metadata 변경·검색·삭제입니다. 같은 동작을 소유 tenant가 성공하는 양성 대조도 확인했습니다. metadata의 tenant 위조는 서버가 덮어쓰며, thread 없는 run·assistant 변경·cron·store도 닫혀 있습니다. 잘못된 합성 표지의 실패 뒤 명시적으로 올바른 입력을 보냈을 때 회복되는지 확인했습니다.

초기 실제 서버 시험은 Windows 절대 경로의 드라이브 구분자를 graph 표기와 혼동해 시작하지 못했습니다. 같은 바이트의 소스와 설정을 임시 폴더로 복사해 상대경로로 실행하도록 고쳤습니다. 다음 실패는 정상 삭제 응답의 기대값이 200이었던 것이며 설치본의 실제 계약인 204로 맞췄습니다. 첫 실패 출력에 포함된 임시 시험 토큰은 로그·XML에서 가렸고, fixture 표시도 가림 형태로 바꿨습니다. 고객 키는 사용하지 않았습니다.

## 0-E 별도 환경 호환성 확인

`uv sync --frozen --group dev --python 3.13.12`로 만든 별도 환경에서 API 0.18 이상을 요청했습니다. 0.18 계열만 허용한 첫 요청은 배포 목록에 해당 버전이 없어 실패했습니다. 상한 없이 요청한 결과 API `0.19.0.dev3`, inmem `0.39.0.dev3`, SDK `0.4.11`, MCP `2.3.0`이 설치됐습니다. 이는 개발 버전 후보이며 운영 채택이나 공유 환경 업그레이드가 아닙니다.

기존 replay 서버 단위 시험 20개와 P0 시험 80개가 이 후보 환경에서 통과했습니다. 의존성 검사도 통과했습니다. 명령과 결과는 `evidence/isolated-replay-unit.log`, `isolated-probe.log`, `isolated-dependency-check.log`, `isolated-versions.json`에 있습니다. 기존 replay의 PG 연동 시험은 별도 DB를 준비하지 않아 실행하지 않았습니다.

처음 만든 scratch 환경은 uv가 Python 3.14.7을 골랐습니다. 원래 환경과 다른 Python을 같은 비교로 세지 않고, Python 3.13.12를 명시한 `venv-31312`에서 다시 준비했습니다. 앞 시도의 로그도 보존합니다.

공식 문서에서 CLI 0.4.37 이전의 `dev`는 Serverless와 같지 않다는 점을 확인했습니다. 별도 환경의 CLI `0.4.40`으로 실제 원격 build·배포를 진행했고 무료 유형 `dev_free_zero`를 강제했습니다. 공유 CLI 0.4.33은 유지합니다.

## 0-A 문서 대조와 0-B 비용

[공식 문서·비용 확인](official-checks-and-cost.md)을 따릅니다. P0 graph는 LLM을 호출하지 않아 모델 비용은 0입니다. 무료 Cloud 시험 배포 1개를 만들었고 Engine·Dedicated·GCP 자원은 만들지 않았습니다. Plus 구독료는 사용자가 별도로 결제한 계정 비용입니다.

`storeos-plan76-p0-probe`는 현재 무료 Small 유형입니다. 생성 전 포함 trace 여력과 무료 슬롯을 확인했습니다. 최종 청구 사용량 API에는 아직 trace usage rows가 없어 실제 수신과 집계 시차를 구분합니다. 별도의 청구서 확정까지 확인한 것은 아닙니다. 1시간 scale-down은 원래 제안이며 실제 적용값을 확인하지 못했으므로 설정 완료로 표시하지 않습니다. 무료 유형은 idle 시간과 관계없이 compute가 무료라는 공식 요금 설명을 따릅니다.

## 현재 확인과 남은 것

| 항목 | 상태와 다음 행동 |
|---|---|
| APAC 실제 배포 | 무료 유형과 Small·활성 revision·실제 실행을 확인했습니다. 물리 zone 별도 조회는 403이었습니다. |
| Cloud tenant 격리 | 원격 6개 검사와 추가 양방향 정상·거절, workspace 키만으로 실행 API 접근 401을 확인했습니다. |
| TTL 삭제 | 1분·3분 thread 실제 삭제와 기본 60분 만료 시각을 확인했습니다. 기한 직후 접근 차단은 P2에서 별도 구현·검증해야 합니다. |
| AES 저장 | key·의존성이 있는 실제 배포의 run·checkpoint 조회를 확인했습니다. DB ciphertext 직접 조회·tenant별 키는 미검증입니다. |
| run 입력 저장 | Cloud의 run·checkpoint·trace에서 합성 입력·출력을 확인했습니다. 실제 개인정보·전체 가림은 P7 전까지 열지 않습니다. |
| Cloud trace | 정상 root 44개·560 spans와 예상 실패 1개를 직접 읽고 결과와 대조했습니다. |
| cold start·지연 | Cloud 후속 표본 각 20개를 측정했습니다. 새 컨테이너 cold start·실제 매니저/모델 지연은 미검증입니다. |
| 실행 상한·workspace 권한 | 공식 기본값·연결 제한과 실제 키 우회 거절을 확인했습니다. 장기 시간 상한을 소진하는 시험은 하지 않았습니다. |
| Dedicated 백업·복구 | 공개 문서는 자동 백업·고가용성을 설명하지만 보관 기간·구체적인 복구 절차는 미확인입니다. 질문 목록은 별도 문서에 있습니다. |
| 제품 전체 검사 | P0 전용 검사와 관련 센서만 실행했습니다. 제품 src 변경과 PLAN76 전체 묶음 종료가 아니며, 새 `verify:full` 실행으로 표시하지 않습니다. |

## 재개 순서

1. [Cloud 검증 기록](CLOUD_verification_20261103.md)의 실제 사실과 TTL·암호화 한계를 확인합니다. 같은 배포를 다시 만들지 않습니다.
2. [P1 계획 초안](../p1/PLAN_p1_20261103.md)의 구현 범위와 버전 반영 순서를 판단합니다. 공유 가상환경·lock을 자동으로 바꾸지 않습니다.
3. P0 시험 배포를 유지할지 삭제할지 결정합니다. 삭제 승인은 아직 받지 않았습니다.
4. P1 이후 P2에서 기한 뒤 접근 차단·삭제 확인, H8, 기존 checkpoint 가림과 H7 전환을 명시적으로 연결합니다.

기존 PLAN71의 실제 업무 인수 미결과 운영 권한·예산은 이 작업으로 바꾸지 않았습니다.
