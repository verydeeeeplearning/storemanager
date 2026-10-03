# 실제 업무 근거·계획 입력 독립 검토 — 2026-10-04

기존 두 reviewer를 읽기 전용으로 재사용했다. reviewer는 PG/pytest/코드 수정을 하지 않았다. root가 전용 synthetic DB에서 직렬 검증했다.

- 최초 및 최종 architecture CLEAR/security APPROVE, scoped issues0.
- business_date/due_at 분리·legacy new-null omission/missing decode, actual finance/schedule/grant owner read, current classification/run/source fence, read 이후 write 권한 재검증을 확인했다.
- private evidence는 source event/work authority가 아니며 plan input은 raw table payload를 바로 신뢰하지 않고 actual reread/hash/latest version을 검증한다.
- 마지막 private full binding과 evidence observation time의 stable as_of, ambiguous/no-date/no-store 도구0, source refs/watermark를 snapshot/hash에 보존하는 bounded model summary를 재검토했다.
- 모델 계획 옵션은 frozen R0/R2에 제한하고 mgr의 actual empty args schema를 보존해 foreign store/date arguments를 거절한다.
- actual factory/manifest/production default caller·후속 plan/draft/Decision/publication·message settlement는 WATCH다. item-level source/entitlement 실패의 lifecycle을 actual admission 전에 정해야 한다.

[현재 후보](manager-work-evidence-candidate.json) · [증거와 다음 단계](../manager-work-evidence-implementation-20261004.md)
