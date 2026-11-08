# PLAN76 P0 합성 시험 graph

이 디렉터리는 Agent Server의 tenant 격리와 실행 시간을 확인하는 독립 시험입니다. LLM, 업무 도구, Store OS의 `src/`·`test/`, 업무 DB를 사용하지 않습니다. 시험 비용과 결과, 남은 배포 확인은 [P0 기록](../../../docs/release/plan76/p0/README.md)을 따릅니다.

2026-11-03에 무료 APAC Small을 배포해 실제 실행·격리·저장·수신 trace·TTL 삭제를 확인했습니다. [Cloud 검증 기록](../../../docs/release/plan76/p0/CLOUD_verification_20261103.md)을 따릅니다. 이 디렉터리의 `deploy_cloud.py`는 승인된 단일 배포의 무료 조건과 업로드·secret 경계를, `cloud_checks.py`는 trace·TTL 관측을 담당합니다. 제품 Agent 실행을 대신하지 않습니다.

## 구성

- `auth.py`: 환경 변수의 시험 토큰을 tenant에 연결하고, 소유 thread에만 접근하게 합니다. thread 없이 만드는 run, assistant 변경, cron과 store는 노출하지 않습니다.
- `probe_graph.py`: `guard → step 반복 → report`를 실행합니다. 매 실행은 `synthetic: true`와 정수 `steps`(1~50)를 보내야 합니다. 입력 표지는 일시 채널로 소비하므로 이전 실행에서 가져오지 않습니다.
- `summarize.py`: 유효한 표본 20개 이상으로 중앙값과 nearest-rank 95백분위를 계산합니다.
- `run_probe.py`: 실행 중 단계 이벤트를 읽고, 종료 뒤 run 상태와 checkpoint 결과를 다시 조회해 대조합니다. run·thread ID와 허용된 측정 필드만 저장합니다.
- `langgraph.json`: Python 3.12와 API 0.13.3을 지정합니다. Cloud가 기본 최신 버전으로 바뀌는 것을 피하고 현재 설치본에 맞춥니다. 업그레이드 후보 검증은 별도 환경에서 합니다.
- `requirements.txt`: graph·SDK와 AES 사용에 필요한 `pycryptodome`을 고정합니다. 로컬 공유 환경에 새 패키지를 설치하지 않습니다.

이 인증 방식은 P0 합성 tenant 전용입니다. 운영 신원·위임·예산 계약은 P1 이후의 대상입니다. `synthetic` 표지는 개인정보 검사기가 아니므로 실제 매장·사람 자료를 입력하면 안 됩니다.

## 로컬 검사

W 루트에서 실행합니다. `.venv`가 Desktop 기본 폴더와 공유되므로 `--no-sync`로 기존 환경을 사용합니다.

```powershell
uv run --frozen --no-sync pytest -p no:cacheprovider deploy/langsmith/p0_probe/tests --cov=auth --cov=probe_graph --cov=summarize --cov=run_probe --cov-branch --cov-fail-under=80 --cov-report=term-missing
uv run --frozen --no-sync ruff check deploy/langsmith/p0_probe
uv run --frozen --no-sync ruff format --check deploy/langsmith/p0_probe
uv run --frozen --no-sync langgraph validate --config deploy/langsmith/p0_probe/langgraph.json
```

pytest의 기본 수집 경로는 `test/`이므로 이 경로를 직접 지정해야 합니다. 시험은 임시 폴더에 동일한 소스·설정을 복사해 서버를 시작하고 종료합니다. 토큰은 실행 중 생성하며, 표시되는 fixture에서 가립니다. 자동 추적·키·telemetry 설정도 하위 서버 환경에서 끕니다. 로컬 run 증거는 실행 스트림·서버 API·checkpoint 조회이며 외부 trace 수신 증거가 아닙니다.

## 측정 도구

접근 토큰은 `P0_PROBE_CLIENT_TOKEN` 환경 변수로만 전달합니다. 명령줄에 키를 쓰지 않습니다.

```powershell
uv run --frozen --no-sync python deploy/langsmith/p0_probe/run_probe.py --url http://127.0.0.1:2024 --mode same-thread --runs 20 --steps 5 --out tmp/p0-same-thread.json
uv run --frozen --no-sync python deploy/langsmith/p0_probe/run_probe.py --url http://127.0.0.1:2024 --mode new-thread --runs 20 --steps 5 --out tmp/p0-new-thread.json
```

`--runs 20`은 첫 실행 1회와 후속 20회로 총 21회입니다. 첫 실행은 별도로 기록하며, 새 Cloud 컨테이너의 cold start라고 확정하지 않습니다. 단계 시간은 노드 실행과 superstep 사이 checkpoint 처리 등을 포함한 근사값입니다. DB 쓰기만의 시간이나 시드니에서 측정한 지연으로 해석하지 않습니다. 도구는 실패한 업무를 자동 재실행하지 않으며 기존 결과 파일을 덮어쓰지 않습니다.

## 승인된 Cloud 시험에 같은 반례 사용

배포 생성과 비용 승인을 받은 뒤에만 실행합니다. `P0_PROBE_REMOTE_URL`은 합성 P0 배포 URL, 두 토큰은 배포 설정에서 각각 `synthetic-a`와 `synthetic-b`에 연결된 값이어야 합니다. `P0_PROBE_REMOTE_CONFIRM=synthetic-only`도 필요합니다. 변수 값은 로그나 파일에 쓰지 않습니다.

```powershell
uv run --frozen --no-sync pytest -p no:cacheprovider deploy/langsmith/p0_probe/tests/test_local_server.py
```

원격 변수가 없으면 로컬 서버를 사용합니다. 변수가 있는데 토큰이나 동의 표지가 빠졌으면 실행을 거절합니다. 원격 시험은 시험용 thread를 생성하고, 삭제 권한 반례에서는 해당 합성 thread만 삭제합니다. 측정용 thread는 남겨 TTL 확인에 사용합니다. 배포 삭제는 이 시험이 수행하지 않습니다.

Cloud에서 TTL 실제 삭제와 AES 설정의 run/checkpoint 조회·trace 수신을 확인했습니다. TTL 명목 기한 뒤 접근 200이 남는 구간과 trace의 별도 보존도 기록했습니다. 로컬 inmem 성공이나 최종 성공 표시로 이 차이를 숨기지 않습니다. 엄격한 운영 기한 차단·tenant별 키·실제 개인정보 검증은 남아 있습니다.
