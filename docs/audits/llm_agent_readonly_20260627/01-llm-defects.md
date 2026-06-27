# 01 LLM-Code Defects

Gate: FAIL.

Findings:

- F-014 HIGH: `ModelRequest` lacks a sampling envelope (`seed`, `temperature`, `top_p`, or equivalent). This weakens deterministic replay and trajectory evaluation despite PLAN_27-style replay expectations. Evidence: `src/domain/interfaces/ports.py:235-267`.
- F-025 MEDIUM: Documentation and product copy still present Store OS as LangGraph+deepagents active runtime, while code and `pyproject.toml` say deepagents is optional/planned and `src/` has no `create_deep_agent` usage. Evidence: `pyproject.toml:23-28`, `src/application/kernel.py:6`, no `create_deep_agent` matches in `src/`.
- F-030 MEDIUM: Installed environment and `uv.lock` disagree for important packages (`openai`, `fastapi`, `uvicorn`, OTel), so installed-source API validation does not fully certify the frozen deploy set.

No installed-version LangGraph/OpenAI/LangSmith call-site hallucination was confirmed in this pass.

