# 노무 규칙 독립 검토 요청 자료

이 자료는 운영 배포에 필요한 독립 검토를 요청하기 위한 코드 묶음입니다. 검토 승인이나 법적 적합성 확인을 대신하지 않습니다. 현재 유효한 검토 서명과 신뢰할 공개키 설정은 없습니다.

[검토 ZIP](lab01-review-request.zip)에는 급여 계산 정확성(`lab01_calc_accuracy`)과 적용 대상 노출(`lab01_eligibility_exposure`) 검토에 사용하는 정본 14개 파일과 [파일별 해시 목록](lab01-review-request.json)이 있습니다. 합산 검토 대상 해시는 `eafbcc3162faba8e0792355ddfab6563fbdfef21fcd7ee537dbc1e4a986ce64d`입니다. 키·고객 자료·승인 서명은 들어 있지 않습니다. ZIP을 검토자에게 발송하지 않았습니다.

검토자는 계산·적용 조건·저장 규칙과 2026년 기준값을 실제로 검토해야 합니다. 통과한 경우 검토자 신원, 자격 근거 참조, 검토 시각, 검토한 전체 Git commit SHA, 위 대상 해시와 두 검토 항목을 포함하는 Ed25519 서명을 준비합니다. 파일 형식과 서명 본문은 기존 [서명 도구](../../../../scripts/tools/sign_lab01_approval.py)와 [검증기](../../../../src/infrastructure/persistence/lab01_rules.py)를 따릅니다. 검토 결과 수정이 필요하면 코드를 반영한 뒤 대상 해시를 다시 만들고 재검토합니다.

현재 자료는 미커밋 W 작업 트리의 스냅샷입니다. 목록의 `base_git_head`는 출발점이며 검토 완료 commit이 아닙니다. `reviewed_commit_sha`는 비워 두었습니다. 실제 검토 대상 commit과 파일 바이트의 대응을 확인한 뒤에만 승인 파일에 commit을 기록합니다. 기존 HEAD를 임의로 검토 완료 commit으로 쓰지 않습니다.

반환받을 자료는 서명된 `2026-approval.json`과 검토자 공개키의 ID·공개키·자격 근거입니다. 승인 JSON의 정본 위치는 `docs/release/lab01/2026-approval.json`, 배포 검증 공개키 설정은 `LAB01_TRUSTED_REVIEWER_KEYS_JSON`입니다. 신뢰할 키 등록은 검토자 신원을 별도로 확인한 뒤 합니다. 개인키는 검토자 환경에서 보관하며 채팅·저장소·배포 이미지에 넣지 않습니다.

자료가 준비되면 기존 검증기로 서명과 현재 코드 해시를 대조하고 운영 migration을 다시 확인합니다. 서명 통과만으로 Cloud 운영 인수가 끝나지는 않습니다. 새 시험 대상·예산·인증·runtime manifest·실제 adapter와 배포된 사용자 업무·trace 검증도 필요합니다.
