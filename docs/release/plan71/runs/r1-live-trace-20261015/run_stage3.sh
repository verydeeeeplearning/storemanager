#!/usr/bin/env bash
# Stage 3: 보류 사유 문장화와 반복 시도 중단을 넣은 변경 후 코드(v3)만 사례당 3회 실행한다.
# 변경 전 코드는 Stage 1, 2의 결과와 비교한다(다시 실행하지 않았다).
# 사전 조건: scripts/dev/r1_reset_eval_db.sh 로 평가 DB를 처음 상태로 돌려 둔다.
set -u
W="C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저"
ROOT="$W/docs/release/plan71/runs/r1-live-trace-20261015"
OUT="$ROOT/stage3"
LOG="$W/tmp/r1-stage3"
mkdir -p "$OUT" "$LOG"

for case_id in B D A C; do
  for rep in 1 2 3; do
    (cd "$W" && "$W/.venv/Scripts/python.exe" scripts/dev/r1_live_trace_eval.py \
      --mode live --label candidate --cases "$case_id" --reps 1 --rep-start "$rep" \
      --wall-clock-s 900 --spend-root "$ROOT" --out "$OUT" \
      > "$LOG/candidate-$case_id-$rep.log" 2>&1)
    echo "candidate $case_id $rep exit=$?"
  done
done
echo "stage3 done"
