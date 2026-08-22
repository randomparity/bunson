set shell := ["bash", "-eu", "-o", "pipefail", "-c"]

verify:
    uv run python scripts/audit_ppc64le_lock.py
    uv run ruff check .
    uv run ruff format --check .
    uv run ty check
    git ls-files -z | xargs -0 uv run detect-secrets-hook --baseline .secrets.baseline --
    actionlint
    zizmor .github/workflows/
    uv run pytest -q
    just verify-container

verify-container:
    scripts/verify-container.sh
