import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).parents[1]


def test_offline_migration_accepts_percent_encoded_credentials() -> None:
    environment = os.environ.copy()
    encoded_value = "p%25ss"
    environment["BUNSON_DATABASE_URL"] = (
        f"postgresql+psycopg://user:{encoded_value}@localhost/bunson"
    )

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
