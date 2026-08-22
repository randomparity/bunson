set shell := ["bash", "-eu", "-o", "pipefail", "-c"]

verify:
    uv run ruff check .
    uv run ruff format --check .
    uv run ty check
    uv run detect-secrets scan $(git ls-files)
    actionlint
    zizmor .github/workflows/
    uv run pytest -q
