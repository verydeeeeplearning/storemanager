# 00 Grounding

See `.omx/context/llm-agent-readonly-audit-grounding-20260627.md` for the version, skill, contract, and tool snapshot used by this audit.

Important constraints:

- Exact `/langchain` skill was not exposed in this session. Available LangChain/LangGraph/deepagents skills plus installed package versions/source were used.
- Source files were not modified.
- `ruff`, `mypy`, targeted runtime tests, security tests, and readiness tests passed.
- `bandit`, `semgrep`, `vulture`, and `pip-audit` were unavailable; `lint-imports` lacked config.
- `uv lock --check` failed.

