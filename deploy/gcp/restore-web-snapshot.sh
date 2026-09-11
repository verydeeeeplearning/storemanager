#!/usr/bin/env bash
set -euo pipefail

: "${SNAPSHOT_DIR:?SNAPSHOT_DIR is required}"

metadata="$SNAPSHOT_DIR/metadata.json"
PROJECT_ID="${PROJECT_ID:-$(jq -er '.project_id' "$metadata")}"
REGION="${REGION:-$(jq -er '.region' "$metadata")}"
WEB_SERVICE="${WEB_SERVICE:-$(jq -er '.web_service' "$metadata")}"
CANDIDATE_REVISION="${CANDIDATE_REVISION:-$(jq -er '.candidate_revision' "$metadata")}"
service_json="$SNAPSHOT_DIR/service-before.json"
service_yaml="$SNAPSHOT_DIR/service-before.yaml"
iam_json="$SNAPSHOT_DIR/service-iam-before.json"

(cd "$SNAPSHOT_DIR" && sha256sum --check SHA256SUMS)

service_existed="$(jq -er '.service_existed | if type == "boolean" then tostring else error("invalid service_existed") end' "$metadata")"
jq -e --arg project "$PROJECT_ID" --arg region "$REGION" \
  --arg service "$WEB_SERVICE" --arg candidate "$CANDIDATE_REVISION" '
    .schema_version == 1 and .project_id == $project and .region == $region and
    .web_service == $service and .candidate_revision == $candidate
  ' "$metadata" >/dev/null

rollback_failed=0
mark_failure() {
  echo "::error::$1"
  rollback_failed=1
}

if [ "$service_existed" = true ]; then
  if ! gcloud run services replace "$service_yaml" \
    --project "$PROJECT_ID" --region "$REGION" --quiet; then
    mark_failure "rollback could not restore the pre-deploy web service configuration"
  else
    if ! traffic_revisions="$(jq -er '
      [.status.traffic[]? | select((.percent // 0) > 0)
        | "\(.revisionName)=\(.percent)"] | join(",")
    ' "$service_json")" || ! traffic_tags="$(jq -er '
      [.status.traffic[]? | select((.tag // "") != "")
        | "\(.tag)=\(.revisionName)"] | join(",")
    ' "$service_json")"; then
      mark_failure "rollback could not decode the web traffic snapshot"
    else
      traffic_args=(--project "$PROJECT_ID" --region "$REGION"
        --to-revisions "$traffic_revisions" --quiet)
      if [ -n "$traffic_tags" ]; then
        traffic_args+=(--set-tags "$traffic_tags")
      else
        traffic_args+=(--clear-tags)
      fi
      gcloud run services update-traffic "$WEB_SERVICE" "${traffic_args[@]}" \
        || mark_failure "rollback could not restore the complete web traffic map and tags"
    fi
  fi

  if ! gcloud run services get-iam-policy "$WEB_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/service-iam-current.json"; then
    mark_failure "rollback could not read the candidate web IAM policy"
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
    mark_failure "rollback refused to overwrite concurrent web IAM drift"
  elif ! jq -e -s '
    .[0] as $before | .[1] as $current |
    $before + {etag: $current.etag}
  ' "$iam_json" "$SNAPSHOT_DIR/service-iam-current.json" \
    > "$SNAPSHOT_DIR/service-iam-restore.json"; then
    mark_failure "rollback could not build the exact web IAM restore policy"
  else
    gcloud run services set-iam-policy "$WEB_SERVICE" \
      "$SNAPSHOT_DIR/service-iam-restore.json" \
      --project "$PROJECT_ID" --region "$REGION" --quiet >/dev/null \
      || mark_failure "rollback could not restore the exact web IAM policy"
  fi

  if gcloud run revisions describe "$CANDIDATE_REVISION" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    gcloud run revisions delete "$CANDIDATE_REVISION" \
      --project "$PROJECT_ID" --region "$REGION" --quiet \
      || mark_failure "rollback could not delete the failed web candidate revision"
  elif ! gcloud run revisions list \
    --project "$PROJECT_ID" --region "$REGION" --service "$WEB_SERVICE" \
    --format=json > "$SNAPSHOT_DIR/revisions-rollback.json"; then
    mark_failure "rollback could not verify web candidate revision absence"
  elif jq -e --arg revision "$CANDIDATE_REVISION" '
    any(.[]?; (((.metadata.name // .name // "") | split("/") | last) == $revision))
  ' "$SNAPSHOT_DIR/revisions-rollback.json" >/dev/null; then
    mark_failure "web candidate revision exists but could not be described for deletion"
  fi
else
  service_present=false
  if gcloud run services describe "$WEB_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    service_present=true
  elif ! gcloud run services list \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/services-rollback.json"; then
    mark_failure "rollback could not verify absence of the first-deploy web service"
  elif jq -e --arg service "$WEB_SERVICE" '
    any(.[]?; (((.metadata.name // .name // "") | split("/") | last) == $service))
  ' "$SNAPSHOT_DIR/services-rollback.json" >/dev/null; then
    service_present=true
  fi
  if [ "$service_present" = true ]; then
    gcloud run services delete "$WEB_SERVICE" \
      --project "$PROJECT_ID" --region "$REGION" --quiet \
      || mark_failure "rollback could not delete the first-deploy web service"
  fi
fi

if [ "$service_existed" = true ]; then
  if ! gcloud run services describe "$WEB_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" --format=json \
    > "$SNAPSHOT_DIR/service-restored.json"; then
    mark_failure "rollback could not verify the restored web service"
  elif ! jq -e -s '
    def traffic:
      [.status.traffic[]? | {
        revisionName,
        percent: (.percent // 0),
        tag: (.tag // null)
      }] | sort_by(.revisionName, .tag, .percent);
    (.[0] | traffic) == (.[1] | traffic)
  ' "$service_json" "$SNAPSHOT_DIR/service-restored.json" >/dev/null; then
    mark_failure "rollback verification found web traffic/tag drift"
  fi
  if ! gcloud run revisions describe "$CANDIDATE_REVISION" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    :
  else
    mark_failure "rollback verification found the failed web candidate revision"
  fi
else
  if gcloud run services describe "$WEB_SERVICE" \
    --project "$PROJECT_ID" --region "$REGION" >/dev/null 2>&1; then
    mark_failure "rollback verification found the first-deploy web service"
  fi
fi

if [ "$rollback_failed" -ne 0 ]; then
  printf '### Rollback incomplete\n\n- Web Cloud Run traffic, IAM, or candidate cleanup failed. Inspect this job before retrying.\n' \
    >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
  exit 70
fi

printf '### Rollback complete\n\n- Restored the pre-deploy web Cloud Run traffic/tags/IAM and removed the failed candidate.\n' \
  >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
