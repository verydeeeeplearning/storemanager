#!/usr/bin/env bash
set -euo pipefail

: "${SNAPSHOT_DIR:?SNAPSHOT_DIR is required}"

metadata="$SNAPSHOT_DIR/metadata.json"
PROJECT_ID="${PROJECT_ID:-$(jq -er '.project_id' "$metadata")}"
REGION="${REGION:-$(jq -er '.region' "$metadata")}"
API_SERVICE="${API_SERVICE:-$(jq -er '.api_service' "$metadata")}"
WORKER_SERVICE="${WORKER_SERVICE:-$(jq -er '.worker_service' "$metadata")}"
TICK_JOB="${TICK_JOB:-$(jq -er '.tick_job' "$metadata")}"
CANDIDATE_REVISION="${CANDIDATE_REVISION:-$(jq -er '.candidate_revision' "$metadata")}"
WORKER_CANDIDATE_REVISION="${WORKER_CANDIDATE_REVISION:-$(jq -er '.worker_candidate_revision' "$metadata")}"
service_json="$SNAPSHOT_DIR/service-before.json"
service_yaml="$SNAPSHOT_DIR/service-before.yaml"
iam_json="$SNAPSHOT_DIR/service-iam-before.json"
worker_json="$SNAPSHOT_DIR/worker-before.json"
worker_yaml="$SNAPSHOT_DIR/worker-before.yaml"
worker_iam_json="$SNAPSHOT_DIR/worker-iam-before.json"
scheduler_json="$SNAPSHOT_DIR/scheduler-before.json"

(cd "$SNAPSHOT_DIR" && sha256sum --check SHA256SUMS)

service_existed="$(jq -er '.service_existed | if type == "boolean" then tostring else error("invalid service_existed") end' "$metadata")"
worker_service_existed="$(jq -er '.worker_service_existed | if type == "boolean" then tostring else error("invalid worker_service_existed") end' "$metadata")"
scheduler_existed="$(jq -er '.scheduler_existed | if type == "boolean" then tostring else error("invalid scheduler_existed") end' "$metadata")"
scheduler_state="$(jq -er '.scheduler_state | select(. == "ENABLED" or . == "PAUSED" or . == "ABSENT")' "$metadata")"
jq -e --arg project "$PROJECT_ID" --arg region "$REGION" \
  --arg service "$API_SERVICE" --arg worker "$WORKER_SERVICE" --arg job "$TICK_JOB" \
  --arg candidate "$CANDIDATE_REVISION" --arg worker_candidate "$WORKER_CANDIDATE_REVISION" '
    .schema_version == 1 and .project_id == $project and .region == $region and
    .api_service == $service and .worker_service == $worker and .tick_job == $job and
    .candidate_revision == $candidate and .worker_candidate_revision == $worker_candidate
  ' "$metadata" >/dev/null

rollback_failed=0
mark_failure() {
  echo "::error::$1"
  rollback_failed=1
}

if [ "$scheduler_existed" = true ]; then
  gcloud scheduler jobs pause "$TICK_JOB" \
    --project "$PROJECT_ID" --location "$REGION" --quiet \
    || mark_failure "rollback could not pause the existing Scheduler job"
else
  scheduler_present=false
  if gcloud scheduler jobs describe "$TICK_JOB" \
    --project "$PROJECT_ID" --location "$REGION" >/dev/null 2>&1; then
    scheduler_present=true
  elif ! gcloud scheduler jobs list \
    --project "$PROJECT_ID" --location "$REGION" --format=json \
    > "$SNAPSHOT_DIR/scheduler-jobs-rollback.json"; then
    mark_failure "rollback could not verify absence of the new Scheduler job"
  elif jq -e --arg job "$TICK_JOB" '
    any(.[]?; (((.name // "") | split("/") | last) == $job))
  ' "$SNAPSHOT_DIR/scheduler-jobs-rollback.json" >/dev/null; then
    scheduler_present=true
  fi
  if [ "$scheduler_present" = true ]; then
    gcloud scheduler jobs delete "$TICK_JOB" \
      --project "$PROJECT_ID" --location "$REGION" --quiet \
      || mark_failure "rollback could not delete the newly created Scheduler job"
  fi
fi

if [ "$service_existed" = true ]; then
  if ! gcloud run services replace "$service_yaml" \
    --project "$PROJECT_ID" --region "$REGION" --quiet; then
    mark_failure "rollback could not restore the pre-deploy Cloud Run service configuration"
  else
    if ! traffic_revisions="$(jq -er '
      [.status.traffic[]? | select((.percent // 0) > 0)
        | "\(.revisionName)=\(.percent)"] | join(",")
    ' "$service_json")" || ! traffic_tags="$(jq -er '
      [.status.traffic[]? | select((.tag // "") != "")
        | "\(.tag)=\(.revisionName)"] | join(",")
    ' "$service_json")"; then
      mark_failure "rollback could not decode the Cloud Run traffic snapshot"
    else
      traffic_args=(--project "$PROJECT_ID" --region "$REGION"
        --to-revisions "$traffic_revisions" --quiet)
      if [ -n "$traffic_tags" ]; then
        traffic_args+=(--set-tags "$traffic_tags")
      else
        traffic_args+=(--clear-tags)
      fi
      gcloud run services update-traffic "$API_SERVICE" "${traffic_args[@]}" \
        || mark_failure "rollback could not restore the complete Cloud Run traffic map and tags"
    fi
  fi

  if ! gcloud run services get-iam-policy "$API_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/service-iam-current.json"; then
    mark_failure "rollback could not read the candidate Cloud Run IAM policy"
  elif ! jq -e -s '
    def policy:
      {
        version: (.version // 1),
        bindings: ([.bindings[]? | {
          role,
          members: ((.members // []) | sort),
          condition: (.condition // null)
        }] | sort_by(.role, (.condition | tostring))),
        auditConfigs: ([.auditConfigs[]? | {
          service,
          auditLogConfigs: ([.auditLogConfigs[]? | {
            logType,
            exemptedMembers: ((.exemptedMembers // []) | sort)
          }] | sort_by(.logType))
        }] | sort_by(.service))
      };
    def with_public_invoker:
      if any(.bindings[]?;
        .role == "roles/run.invoker" and (.condition // null) == null) then
        .bindings |= map(
          if .role == "roles/run.invoker" and (.condition // null) == null then
            .members = (((.members // []) + ["allUsers"]) | unique)
          else . end
        )
      else
        .bindings = ((.bindings // []) + [{
          role: "roles/run.invoker",
          members: ["allUsers"]
        }])
      end;
    (.[1].etag | type == "string" and length > 0) and (
      (.[1] | policy) == (.[0] | policy)
        or (.[1] | policy) == (.[0] | with_public_invoker | policy)
    )
  ' "$iam_json" "$SNAPSHOT_DIR/service-iam-current.json" >/dev/null; then
    mark_failure "rollback refused to overwrite concurrent Cloud Run IAM drift"
  elif ! jq -e -s '
    .[0] as $before | .[1] as $current |
    $before + {etag: $current.etag}
  ' "$iam_json" "$SNAPSHOT_DIR/service-iam-current.json" \
    > "$SNAPSHOT_DIR/service-iam-restore.json"; then
    mark_failure "rollback could not build the exact Cloud Run IAM restore policy"
  else
    gcloud run services set-iam-policy "$API_SERVICE" \
      "$SNAPSHOT_DIR/service-iam-restore.json" \
      --project "$PROJECT_ID" --region "$REGION" --quiet >/dev/null \
      || mark_failure "rollback could not restore the exact Cloud Run IAM policy"
  fi

  if gcloud run revisions describe "$CANDIDATE_REVISION" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    gcloud run revisions delete "$CANDIDATE_REVISION" \
      --project "$PROJECT_ID" --region "$REGION" --quiet \
      || mark_failure "rollback could not delete the failed candidate revision"
  elif ! gcloud run revisions list \
    --project "$PROJECT_ID" --region "$REGION" --service "$API_SERVICE" \
    --format=json > "$SNAPSHOT_DIR/revisions-rollback.json"; then
    mark_failure "rollback could not verify candidate revision absence"
  elif jq -e --arg revision "$CANDIDATE_REVISION" '
    any(.[]?; (((.metadata.name // .name // "") | split("/") | last) == $revision))
  ' "$SNAPSHOT_DIR/revisions-rollback.json" >/dev/null; then
    mark_failure "candidate revision exists but could not be described for deletion"
  fi
else
  service_present=false
  if gcloud run services describe "$API_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    service_present=true
  elif ! gcloud run services list \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/services-rollback.json"; then
    mark_failure "rollback could not verify absence of the first-deploy service"
  elif jq -e --arg service "$API_SERVICE" '
    any(.[]?; (((.metadata.name // .name // "") | split("/") | last) == $service))
  ' "$SNAPSHOT_DIR/services-rollback.json" >/dev/null; then
    service_present=true
  fi
  if [ "$service_present" = true ]; then
    gcloud run services delete "$API_SERVICE" \
      --project "$PROJECT_ID" --region "$REGION" --quiet \
      || mark_failure "rollback could not delete the first-deploy Cloud Run service"
  fi
fi

# worker도 API와 같은 릴리스에서 후보가 생성될 수 있으므로 traffic/IAM/revision을
# 독립적으로 원복한다. 두 서비스 중 하나라도 복원되지 않으면 성공으로 보고하지 않는다.
if [ "$worker_service_existed" = true ]; then
  if ! gcloud run services replace "$worker_yaml" \
    --project "$PROJECT_ID" --region "$REGION" --quiet; then
    mark_failure "rollback could not restore the pre-deploy worker service configuration"
  else
    if ! worker_traffic_revisions="$(jq -er '
      [.status.traffic[]? | select((.percent // 0) > 0)
        | "\(.revisionName)=\(.percent)"] | join(",")
    ' "$worker_json")" || ! worker_traffic_tags="$(jq -er '
      [.status.traffic[]? | select((.tag // "") != "")
        | "\(.tag)=\(.revisionName)"] | join(",")
    ' "$worker_json")"; then
      mark_failure "rollback could not decode the worker Cloud Run traffic snapshot"
    else
      worker_traffic_args=(--project "$PROJECT_ID" --region "$REGION"
        --to-revisions "$worker_traffic_revisions" --quiet)
      if [ -n "$worker_traffic_tags" ]; then
        worker_traffic_args+=(--set-tags "$worker_traffic_tags")
      else
        worker_traffic_args+=(--clear-tags)
      fi
      gcloud run services update-traffic "$WORKER_SERVICE" "${worker_traffic_args[@]}" \
        || mark_failure "rollback could not restore the complete worker traffic map and tags"
    fi
  fi

  if ! gcloud run services get-iam-policy "$WORKER_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/worker-iam-current.json"; then
    mark_failure "rollback could not read the candidate worker IAM policy"
  elif ! jq -e -s '
    def policy:
      {
        version: (.version // 1),
        bindings: ([.bindings[]? | {
          role,
          members: ((.members // []) | sort),
          condition: (.condition // null)
        }] | sort_by(.role, (.condition | tostring))),
        auditConfigs: ([.auditConfigs[]? | {
          service,
          auditLogConfigs: ([.auditLogConfigs[]? | {
            logType,
            exemptedMembers: ((.exemptedMembers // []) | sort)
          }] | sort_by(.logType))
        }] | sort_by(.service))
      };
    (.[1].etag | type == "string" and length > 0) and
      (.[1] | policy) == (.[0] | policy)
  ' "$worker_iam_json" "$SNAPSHOT_DIR/worker-iam-current.json" >/dev/null; then
    mark_failure "rollback refused to overwrite concurrent worker Cloud Run IAM drift"
  elif ! jq -e -s '
    .[0] as $before | .[1] as $current |
    $before + {etag: $current.etag}
  ' "$worker_iam_json" "$SNAPSHOT_DIR/worker-iam-current.json" \
    > "$SNAPSHOT_DIR/worker-iam-restore.json"; then
    mark_failure "rollback could not build the exact worker Cloud Run IAM restore policy"
  else
    gcloud run services set-iam-policy "$WORKER_SERVICE" \
      "$SNAPSHOT_DIR/worker-iam-restore.json" \
      --project "$PROJECT_ID" --region "$REGION" --quiet >/dev/null \
      || mark_failure "rollback could not restore the exact worker Cloud Run IAM policy"
  fi

  if gcloud run revisions describe "$WORKER_CANDIDATE_REVISION" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    gcloud run revisions delete "$WORKER_CANDIDATE_REVISION" \
      --project "$PROJECT_ID" --region "$REGION" --quiet \
      || mark_failure "rollback could not delete the failed worker candidate revision"
  elif ! gcloud run revisions list \
    --project "$PROJECT_ID" --region "$REGION" --service "$WORKER_SERVICE" \
    --format=json > "$SNAPSHOT_DIR/worker-revisions-rollback.json"; then
    mark_failure "rollback could not verify worker candidate revision absence"
  elif jq -e --arg revision "$WORKER_CANDIDATE_REVISION" '
    any(.[]?; (((.metadata.name // .name // "") | split("/") | last) == $revision))
  ' "$SNAPSHOT_DIR/worker-revisions-rollback.json" >/dev/null; then
    mark_failure "worker candidate revision exists but could not be described for deletion"
  fi
else
  worker_service_present=false
  if gcloud run services describe "$WORKER_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    worker_service_present=true
  elif ! gcloud run services list \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/worker-services-rollback.json"; then
    mark_failure "rollback could not verify absence of the first-deploy worker service"
  elif jq -e --arg service "$WORKER_SERVICE" '
    any(.[]?; (((.metadata.name // .name // "") | split("/") | last) == $service))
  ' "$SNAPSHOT_DIR/worker-services-rollback.json" >/dev/null; then
    worker_service_present=true
  fi
  if [ "$worker_service_present" = true ]; then
    gcloud run services delete "$WORKER_SERVICE" \
      --project "$PROJECT_ID" --region "$REGION" --quiet \
      || mark_failure "rollback could not delete the first-deploy worker service"
  fi
fi

if [ "$scheduler_existed" = true ]; then
  if ! jq -e '
    if ((.name // "") == "" or (.schedule // "") == ""
        or ((.httpTarget | type) != "object"))
    then error("invalid Scheduler rollback snapshot")
    else {
      name: .name,
      description: (.description // ""),
      schedule: .schedule,
      timeZone: (.timeZone // null),
      httpTarget: .httpTarget,
      retryConfig: (.retryConfig // null),
      attemptDeadline: (.attemptDeadline // null)
    }
    end
  ' "$scheduler_json" > "$SNAPSHOT_DIR/scheduler-restore.json"; then
    mark_failure "rollback Scheduler snapshot validation failed"
  else
    scheduler_name="$(jq -r '.name' "$SNAPSHOT_DIR/scheduler-restore.json")"
    if ! access_token="$(gcloud auth print-access-token)"; then
      mark_failure "rollback could not obtain a Scheduler restore access token"
    elif [ -z "$access_token" ] || ! curl --fail-with-body --silent --show-error \
      --retry 5 --retry-all-errors --connect-timeout 5 --max-time 60 \
      --request PATCH \
      --header "Authorization: Bearer ${access_token}" \
      --header 'Content-Type: application/json' \
      --data-binary "@$SNAPSHOT_DIR/scheduler-restore.json" \
      "https://cloudscheduler.googleapis.com/v1/${scheduler_name}?updateMask=description,schedule,timeZone,httpTarget,retryConfig,attemptDeadline" \
      > "$SNAPSHOT_DIR/scheduler-restore-response.json"; then
      mark_failure "rollback could not restore the complete Scheduler configuration"
    fi
  fi

  if [ "$scheduler_state" = ENABLED ]; then
    gcloud scheduler jobs resume "$TICK_JOB" \
      --project "$PROJECT_ID" --location "$REGION" --quiet \
      || mark_failure "rollback could not restore Scheduler ENABLED state"
  elif [ "$scheduler_state" = PAUSED ]; then
    gcloud scheduler jobs pause "$TICK_JOB" \
      --project "$PROJECT_ID" --location "$REGION" --quiet \
      || mark_failure "rollback could not restore Scheduler PAUSED state"
  else
    mark_failure "rollback encountered an invalid Scheduler state snapshot"
  fi
fi

if [ "$service_existed" = true ]; then
  if ! gcloud run services describe "$API_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/service-restored.json"; then
    mark_failure "rollback could not verify the restored Cloud Run service"
  elif ! jq -e -s '
    def audiences:
      (.metadata.annotations["run.googleapis.com/custom-audiences"] // "[]")
      | fromjson | sort;
    def traffic:
      [.status.traffic[]? | {
        revisionName,
        percent: (.percent // 0),
        tag: (.tag // null)
      }] | sort_by(.revisionName, .tag, .percent);
    (.[0] | audiences) == (.[1] | audiences)
      and (.[0] | traffic) == (.[1] | traffic)
  ' "$service_json" "$SNAPSHOT_DIR/service-restored.json" >/dev/null; then
    mark_failure "rollback verification found Cloud Run audience/traffic/tag drift"
  fi

  if ! gcloud run services get-iam-policy "$API_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/service-iam-restored.json"; then
    mark_failure "rollback could not verify the restored Cloud Run IAM policy"
  elif ! jq -e -s '
    def policy:
      {
        version: (.version // 1),
        bindings: ([.bindings[]? | {
          role,
          members: ((.members // []) | sort),
          condition: (.condition // null)
        }] | sort_by(.role, (.condition | tostring))),
        auditConfigs: ([.auditConfigs[]? | {
          service,
          auditLogConfigs: ([.auditLogConfigs[]? | {
            logType,
            exemptedMembers: ((.exemptedMembers // []) | sort)
          }] | sort_by(.logType))
        }] | sort_by(.service))
      };
    (.[0] | policy) == (.[1] | policy)
  ' "$iam_json" "$SNAPSHOT_DIR/service-iam-restored.json" >/dev/null; then
    mark_failure "rollback verification found Cloud Run IAM drift"
  fi

  if gcloud run revisions describe "$CANDIDATE_REVISION" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    mark_failure "rollback verification found the failed candidate revision"
  elif ! gcloud run revisions list \
    --project "$PROJECT_ID" --region "$REGION" --service "$API_SERVICE" \
    --format=json > "$SNAPSHOT_DIR/revisions-restored.json"; then
    mark_failure "rollback could not verify failed candidate deletion"
  elif jq -e --arg revision "$CANDIDATE_REVISION" '
    any(.[]?; (((.metadata.name // .name // "") | split("/") | last) == $revision))
  ' "$SNAPSHOT_DIR/revisions-restored.json" >/dev/null; then
    mark_failure "rollback verification found the failed candidate revision"
  fi
else
  if gcloud run services describe "$API_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    mark_failure "rollback verification found the first-deploy Cloud Run service"
  elif ! gcloud run services list \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/services-restored.json"; then
    mark_failure "rollback could not verify first-deploy service deletion"
  elif jq -e --arg service "$API_SERVICE" '
    any(.[]?; (((.metadata.name // .name // "") | split("/") | last) == $service))
  ' "$SNAPSHOT_DIR/services-restored.json" >/dev/null; then
    mark_failure "rollback verification found the first-deploy Cloud Run service"
  fi
fi

if [ "$worker_service_existed" = true ]; then
  if ! gcloud run services describe "$WORKER_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/worker-restored.json"; then
    mark_failure "rollback could not verify the restored worker Cloud Run service"
  elif ! jq -e -s '
    def audiences:
      (.metadata.annotations["run.googleapis.com/custom-audiences"] // "[]")
      | fromjson | sort;
    def traffic:
      [.status.traffic[]? | {
        revisionName,
        percent: (.percent // 0),
        tag: (.tag // null)
      }] | sort_by(.revisionName, .tag, .percent);
    (.[0] | audiences) == (.[1] | audiences)
      and (.[0] | traffic) == (.[1] | traffic)
  ' "$worker_json" "$SNAPSHOT_DIR/worker-restored.json" >/dev/null; then
    mark_failure "rollback verification found worker Cloud Run audience/traffic/tag drift"
  fi

  if ! gcloud run services get-iam-policy "$WORKER_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/worker-iam-restored.json"; then
    mark_failure "rollback could not verify the restored worker Cloud Run IAM policy"
  elif ! jq -e -s '
    def policy:
      {
        version: (.version // 1),
        bindings: ([.bindings[]? | {
          role,
          members: ((.members // []) | sort),
          condition: (.condition // null)
        }] | sort_by(.role, (.condition | tostring))),
        auditConfigs: ([.auditConfigs[]? | {
          service,
          auditLogConfigs: ([.auditLogConfigs[]? | {
            logType,
            exemptedMembers: ((.exemptedMembers // []) | sort)
          }] | sort_by(.logType))
        }] | sort_by(.service))
      };
    (.[0] | policy) == (.[1] | policy)
  ' "$worker_iam_json" "$SNAPSHOT_DIR/worker-iam-restored.json" >/dev/null; then
    mark_failure "rollback verification found worker Cloud Run IAM drift"
  fi

  if gcloud run revisions describe "$WORKER_CANDIDATE_REVISION" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    mark_failure "rollback verification found the failed worker candidate revision"
  elif ! gcloud run revisions list \
    --project "$PROJECT_ID" --region "$REGION" --service "$WORKER_SERVICE" \
    --format=json > "$SNAPSHOT_DIR/worker-revisions-restored.json"; then
    mark_failure "rollback could not verify failed worker candidate deletion"
  elif jq -e --arg revision "$WORKER_CANDIDATE_REVISION" '
    any(.[]?; (((.metadata.name // .name // "") | split("/") | last) == $revision))
  ' "$SNAPSHOT_DIR/worker-revisions-restored.json" >/dev/null; then
    mark_failure "rollback verification found the failed worker candidate revision"
  fi
else
  if gcloud run services describe "$WORKER_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    mark_failure "rollback verification found the first-deploy worker service"
  elif ! gcloud run services list \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/worker-services-restored.json"; then
    mark_failure "rollback could not verify first-deploy worker service deletion"
  elif jq -e --arg service "$WORKER_SERVICE" '
    any(.[]?; (((.metadata.name // .name // "") | split("/") | last) == $service))
  ' "$SNAPSHOT_DIR/worker-services-restored.json" >/dev/null; then
    mark_failure "rollback verification found the first-deploy worker service"
  fi
fi

if [ "$scheduler_existed" = true ]; then
  if ! gcloud scheduler jobs describe "$TICK_JOB" \
    --project "$PROJECT_ID" --location "$REGION" --format=json \
    > "$SNAPSHOT_DIR/scheduler-restored.json"; then
    mark_failure "rollback could not verify the restored Scheduler job"
  elif ! jq -e -s '
    def scheduler:
      {
        description: (.description // ""),
        schedule,
        timeZone: (.timeZone // null),
        httpTarget,
        retryConfig: (.retryConfig // null),
        attemptDeadline: (.attemptDeadline // null),
        state
      };
    (.[0] | scheduler) == (.[1] | scheduler)
  ' "$scheduler_json" "$SNAPSHOT_DIR/scheduler-restored.json" >/dev/null; then
    mark_failure "rollback verification found Scheduler configuration/state drift"
  fi
else
  if gcloud scheduler jobs describe "$TICK_JOB" \
    --project "$PROJECT_ID" --location "$REGION" >/dev/null 2>&1; then
    mark_failure "rollback verification found the newly created Scheduler job"
  elif ! gcloud scheduler jobs list \
    --project "$PROJECT_ID" --location "$REGION" --format=json \
    > "$SNAPSHOT_DIR/scheduler-jobs-restored.json"; then
    mark_failure "rollback could not verify new Scheduler job deletion"
  elif jq -e --arg job "$TICK_JOB" '
    any(.[]?; (((.name // "") | split("/") | last) == $job))
  ' "$SNAPSHOT_DIR/scheduler-jobs-restored.json" >/dev/null; then
    mark_failure "rollback verification found the newly created Scheduler job"
  fi
fi

if [ "$rollback_failed" -ne 0 ]; then
  printf '### Rollback incomplete\n\n- Cloud Run, IAM, or Scheduler restoration failed. Inspect this job before retrying.\n' \
    >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
  exit 70
fi

printf '### Rollback complete\n\n- Restored the pre-deploy Cloud Run service/IAM/traffic/tags and Scheduler state; removed the failed candidate.\n' \
  >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
