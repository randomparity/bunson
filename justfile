set shell := ["bash", "-eu", "-o", "pipefail", "-c"]

verify:
    uv run ruff check .
    uv run ruff format --check .
    uv run ty check
    git ls-files -z | xargs -0 uv run detect-secrets-hook --baseline .secrets.baseline --
    actionlint
    zizmor .github/workflows/
    uv run pytest -q
