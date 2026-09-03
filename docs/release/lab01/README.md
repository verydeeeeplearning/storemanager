# LAB-01 2026 독립 검토 인계

`2026-review-package.json`과 `LAB01_REVIEW_PATHS`에 열거된 코드는 하나의 검토 대상이다.
운영 반영 전 독립 노무 전문가가 공식 출처, 요율, 공휴일, golden vector, 상시근로자·퇴직급여
판정 문구를 검토하고 자신의 Ed25519 키로 exact target을 서명해야 한다.

1. 검토 대상 digest를 확인한다.

   ```powershell
   uv run python scripts/checks/check_readiness_manifest.py --print-lab01-review-target
   ```

2. 검토자가 별도 보관한 Ed25519 private-key PEM으로 승인 파일을 생성한다. private key는 저장소,
   GitHub, GCP에 업로드하지 않는다.

   ```powershell
   uv run python scripts/tools/sign_lab01_approval.py `
     --private-key-pem C:\secure\labor-reviewer.pem `
     --reviewer-key-id labor-reviewer-2026-01 `
     --reviewed-by "검토자 실명" `
     --credential-ref "firm-license:감사가능한참조" `
     --commit <40자리-main-commit-sha>
   ```

3. 대응하는 raw 32-byte Ed25519 public key를 base64로 인코딩한 keyring JSON을
   `lab01-trusted-reviewer-keys` Secret Manager version에 넣는다.

   ```json
   {"labor-reviewer-2026-01":"BASE64_RAW_32_BYTE_PUBLIC_KEY"}
   ```

4. `2026-approval.json`을 커밋한 뒤 production bootstrap을 다시 실행해 numeric secret version을
   고정하고 배포한다. migration job은 trusted keyring, 서명, 승인 파일 SHA, review-target SHA,
   커밋을 재검증한 뒤에만 규칙 데이터를 원자적으로 승인 상태로 적재한다.

코드·공식 데이터·승인 문서 중 하나라도 바뀌면 서명이 깨지고 readiness는 fail-closed된다.
