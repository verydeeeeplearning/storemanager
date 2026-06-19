"""외부 드라이버 어댑터 — PLAN_01 포트를 구현하는 얇은 어댑터 (PLAN_02 · SPEC §14).

모든 외부 장애는 `DriverError`로 격리하고 raw/normalized를 분리한다. capability는 어댑터가
아니라 포트에만 의존한다.
"""
