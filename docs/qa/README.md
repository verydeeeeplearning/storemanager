# docs/qa 안내

이 디렉터리의 파일은 2026-08-24에 진행한 QA Phase 0~Round 3의 측정 결과입니다. 측정할 때 한 번 만든 스냅샷이며, 이후 갱신하지 않았습니다. 따라서 파일 안의 route 수, 화면 수, 위반 건수는 측정 당시의 값이고 현재 코드와 다를 수 있습니다. 각 파일을 현재 상태로 읽지 않습니다.

## 현재 값을 확인하는 곳

현재 route 목록의 기준은 `web/lib/api/generated.ts`입니다. 이 파일은 `scripts/tools/generate_openapi_types.py`가 만듭니다. 2026-10-08 기준으로 `generated.ts`는 255개 경로와 287개 오퍼레이션(변경 오퍼레이션 174개)을 가지며 `OPENAPI_SHA256`은 `57c89bbf...`입니다. 반면 `endpoints.json`은 189개 경로와 212개 오퍼레이션이고 `openapi_sha256`은 `90fafea9...`입니다. 이 차이는 측정 이후에 route를 추가하고 삭제한 결과입니다.

예를 들어 PLAN_70 Phase 2에서 삭제한 `/v1/pos/connections`, `/v1/pos/events`, `/v1/control/stores`는 `endpoints.json`과 `coverage-raw.json`에 그대로 남아 있습니다. 화면 목록과 화면 방문 수를 담은 `screen-coverage.json`, `surface-coverage.json`, `screen-states.json`도 같은 이유로 측정일 기준입니다. 현재 화면 목록의 기준은 `e2e/qa/screens.manifest.ts`와 `web/app/`입니다.

## 파일을 고치지 않는 이유

PLAN68 증거 묶음(`docs/release/plan68/evidence/binding-full-20261005/freeze.json`)이 이 디렉터리 파일 15개의 해시를 기록합니다. 파일 내용을 고치면 동결된 증거의 기록과 어긋납니다. 해시를 현재 파일과 대조하는 시험이나 스크립트는 레포에서 찾지 못했지만, 증거 기록을 보존하기 위해 고치지 않습니다. 또한 이 JSON을 만든 생성 스크립트가 레포에 없으므로 같은 방식으로 다시 생성할 수 없습니다.

## 이 디렉터리를 읽는 코드

시험과 스크립트가 이 파일을 읽어 단언하는 곳은 찾지 못했습니다. `e2e/qa/api/01-idor.spec.ts`, `e2e/qa/frontend/smoke.spec.ts`, `e2e/qa/screens.manifest.ts`가 주석에서 인용할 뿐이며, 인용 문장은 측정 시점을 함께 적습니다. 따라서 이 파일을 두어도 시험이 실패하지 않습니다.

## 새로 측정할 때

현재 값이 필요하면 이 파일들을 고치지 말고 새 측정 결과를 날짜가 붙은 새 파일이나 새 디렉터리에 만듭니다. 새로 만든 뒤에는 이 안내에 한 줄을 추가합니다.
