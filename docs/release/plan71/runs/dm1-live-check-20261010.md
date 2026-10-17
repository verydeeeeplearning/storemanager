# Decisions API 라이브 확인 기록 (2026-10-10, 통합 담당)

- 위치: `C:/Users/aquap/.codex/worktrees/p71-dm1`, W `.venv`, 키는 `run_with_main_env.py`로 메인 `.env`에서 이름만 올렸습니다(값 미출력).
- 입력: 스크립트의 합성 문장 1개(고객 데이터 없음).

| 실행 | 명령 | exit | 결과 |
|---|---|---|---|
| 오프라인 | `python -m scripts.dev.decision_live_check --dry-run` | 0 | RESULT=PASS |
| 라이브 묶음 | `run_with_main_env.py scripts.dev.decision_live_check` | 0 | requests=1, status=answered, elapsed_ms=5673, predicate 0.950, choice schedule(confidence 1.000), score 1.190(confidence 0.660), input_tokens=494, output_tokens=0, ledger 1/1, audit 1, RESULT=PASS |
| 라이브 분리 | 같은 명령 `--split` | 0 | requests=3, elapsed_ms 1499/392/212, input_tokens 223/198/207, output_tokens 0, ledger 3/3, audit 3, RESULT=PASS (`dm1-live-split.log`) |

서버에서 처음 확인한 사실
- 계정이 `gpt-6-luna`에 접근할 수 있고 질문 3종을 거절 없이 수락했습니다.
- 응답 `usage.input_tokens`는 0보다 크고 `output_tokens`는 0입니다(출력 무료라는 문서 설명과 일치). `provenance=measured`.
- 원장은 호출당 `cost_krw=1`로 기록했습니다. 실제 단가($0.10/1M 입력)로는 1원 미만이므로 원장이 올림으로 기록한 값입니다(보수적 방향).
- 지연은 1회씩 잰 값이며 측정이 아닙니다. 첫 호출 5.7초, 이어진 호출 0.2~1.5초였습니다.

# data.go.kr 라이브 확인 (2026-10-10, 통합 담당, p71-l6data 트리)
- 1차: 4건 모두 skip, 코드 30 key_not_registered(활용신청 전). 사용자가 4개 API 활용신청(국토부 상업업무용 매매 실거래가, 기상청 단기예보 조회서비스, 창업진흥원 K-Startup 15125364, 소진공 상가(상권)정보 15012005).
- 2차: `STORE_OS_LIVE_TESTS=1 pytest test/integration/test_data_go_kr_live.py -rs` → 4 passed in 2.00s, EXIT=0 (`l6data-live2.log`).
- 필드 탐침(`l6_probe.py`, 원천별 20건): kstartup 20건, semas 20건, molit 20건(강남구, 75일 전 월), kma 81 슬롯. 네 원천 모두 unreadable 0, needs_review 0. 추정이던 요청 파라미터와 응답 필드 이름이 실제 응답과 맞음.
