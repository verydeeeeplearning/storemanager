#!/usr/bin/env bash
# Stage 2: baseline과 변경 후를 사례·반복마다 번갈아 실행한다(시간대별 공급자 지연 차이를 한쪽에 몰지 않기 위해).
# 사전 조건: scripts/dev/r1_reset_eval_db.sh 로 평가 DB를 처음 상태로 돌려 둔다.
set -u
W="C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저"
B="C:/Users/aquap/AppData/Local/Temp/claude/C--Users-aquap-Desktop---------/fd618a15-bbec-4cb1-8ef2-a54f19acffb9/scratchpad/r1-baseline"
ROOT="$W/docs/release/plan71/runs/r1-live-trace-20261015"
OUT="$ROOT/stage2"
LOG="$W/tmp/r1-stage2"
mkdir -p "$OUT" "$LOG"

run() { # label case rep
  local label="$1" case_id="$2" rep="$3" dir
  if [ "$label" = "baseline" ]; then dir="$B"; else dir="$W"; fi
  (cd "$dir" && "$W/.venv/Scripts/python.exe" scripts/dev/r1_live_trace_eval.py \
    --mode live --label "$label" --cases "$case_id" --reps 1 --rep-start "$rep" \
    --wall-clock-s 900 --spend-root "$ROOT" --out "$OUT" \
    > "$LOG/$label-$case_id-$rep.log" 2>&1)
  echo "$label $case_id $rep exit=$?"
}

for plan in "A 2" "B 2" "C 2" "D 1" "A 3" "B 3" "C 3" "D 2" "D 3"; do
  set -- $plan
  if [ "$(( ($(date +%s) / 7) % 2 ))" = "0" ]; then first=baseline; second=candidate; else first=candidate; second=baseline; fi
  run "$first" "$1" "$2"
  run "$second" "$1" "$2"
done
echo "stage2 done"
