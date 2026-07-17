"""PostgreSQL ARE bounds reject repetition counts greater than 255."""

import re
from pathlib import Path

_MIGRATIONS = Path("src/infrastructure/persistence/migrations")
_BOUNDED_REPETITION = re.compile(r"\{\d+,(\d+)\}")


def test_sql_regex_repetition_bounds_fit_postgres_engine_limit():
    violations: list[str] = []
    for migration in sorted(_MIGRATIONS.glob("*.sql")):
        for line_number, line in enumerate(
            migration.read_text(encoding="utf-8").splitlines(), start=1
        ):
            for match in _BOUNDED_REPETITION.finditer(line):
                if int(match.group(1)) > 255:
                    violations.append(
                        f"{migration.as_posix()}:{line_number}:{match.group(0)}"
                    )
    assert violations == [], (
        "use char_length()/octet_length() for large bounds and keep the SQL regex "
        f"as a character allowlist: {violations}"
    )

