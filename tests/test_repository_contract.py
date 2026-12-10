import ast
import importlib
import pathlib
import re
import shutil
import subprocess
import sys
import textwrap
import tomllib
from typing import Any

import pytest

ROOT = pathlib.Path(__file__).parents[1]
PRODUCTION_SYNC_COUNT = 2
POSTGRES_IMAGE = (
    "postgres:17-alpine@sha256:18cfe3ef5e6815560c98237d6216d1e5119702fb0f3894c8785dd58b8bbe5d73"
)
VALID_WORKFLOW_SNIPPET = (
    f"jobs:\n  verify:\n    services:\n      postgres:\n        image: {POSTGRES_IMAGE}\n"
)
VALID_CONFTEST_SNIPPET = (
    "@pytest.fixture\n"
    f"def postgres_url():\n    with PostgresContainer('{POSTGRES_IMAGE}'):\n        pass\n"
)
PYTHON_PINS = {
    "fastapi": "0.141.1",
    "sqlalchemy": "2.0.52",
    "alembic": "1.19.1",
    "pydantic-settings": "2.15.0",
    "psycopg": "3.3.10",
    "pytest": "9.1.1",
    "pytest-asyncio": "1.4.0",
    "testcontainers": "4.15.0",
    "httpx": "0.28.1",
    "ruff": "0.16.4",
    "ty": "0.0.73",
    "detect-secrets": "1.5.0",
    "prek": "0.4.14",
    "uv-build": "0.12.5",
    "uvicorn": "0.52.4",
}


def read_required(path: str) -> str:
    target = ROOT / path
    assert target.is_file(), f"required repository file is missing: {path}"
    return target.read_text()


def dependency_map(config: dict[str, Any]) -> dict[str, str]:
    project = config["project"]
    dependencies = list(project["dependencies"])
    groups = config["dependency-groups"]
    dependencies.extend(groups["dev"])
    dependencies.extend(groups["migration"])
    return {
        re.split(r"[\[<>=!~; ]", requirement, maxsplit=1)[0].lower(): requirement
        for requirement in dependencies
    }


def postgres_service_image(workflow: str) -> str:
    path_by_indent: dict[int, str] = {}
    images: list[str] = []
    for line in workflow.splitlines():
        match = re.fullmatch(r"( *)([^:#][^:]*):(?: (\S+))?", line)
        if match is None:
            continue
        indent = len(match.group(1))
        path_by_indent = {level: key for level, key in path_by_indent.items() if level < indent}
        key = match.group(2)
        value = match.group(3)
        path = [path_by_indent[level] for level in sorted(path_by_indent)] + [key]
        if path == ["jobs", "verify", "services", "postgres", "image"]:
            assert value is not None, "postgres service image must be a scalar"
            images.append(value)
        path_by_indent[indent] = key
    assert len(images) == 1, "postgres service must define exactly one image"
    return images[0]


def postgres_fixture_image(conftest: str) -> str:
    tree = ast.parse(conftest)
    imports = [
        alias
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "testcontainers.community.postgres"
        for alias in node.names
        if alias.name == "PostgresContainer"
    ]
    if imports:
        assert len(imports) == 1 and imports[0].asname is None, (
            "module must import PostgresContainer exactly once without an alias"
        )
    fixtures = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "postgres_url"
    ]
    assert len(fixtures) == 1, "module must define exactly one postgres_url fixture"
    fixture = fixtures[0]
    decorators = [
        decorator.func if isinstance(decorator, ast.Call) else decorator
        for decorator in fixture.decorator_list
    ]
    assert any(
        isinstance(decorator, ast.Attribute)
        and isinstance(decorator.value, ast.Name)
        and decorator.value.id == "pytest"
        and decorator.attr == "fixture"
        for decorator in decorators
    ), "postgres_url must be decorated with pytest.fixture"
    calls = [
        item.context_expr
        for statement in fixture.body
        if isinstance(statement, ast.With)
        for item in statement.items
        if isinstance(item.context_expr, ast.Call)
        and isinstance(item.context_expr.func, ast.Name)
        and item.context_expr.func.id == "PostgresContainer"
    ]
    assert len(calls) == 1, "fixture must make exactly one PostgresContainer call"
    all_container_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id == "PostgresContainer")
            or (isinstance(node.func, ast.Attribute) and node.func.attr == "PostgresContainer")
        )
    ]
    assert all_container_calls == calls, "module must have no other PostgresContainer calls"
    call = calls[0]
    assert len(call.args) == 1 and not call.keywords, "PostgresContainer needs one image argument"
    image = call.args[0]
    assert isinstance(image, ast.Constant) and isinstance(image.value, str), (
        "PostgresContainer image must be a string literal"
    )
    return image.value


def assert_postgres_image_contract(workflow: str, conftest: str) -> None:
    workflow_image = postgres_service_image(workflow)
    fixture_image = postgres_fixture_image(conftest)
    assert workflow_image == fixture_image, "CI and Testcontainers PostgreSQL images must match"
    assert workflow_image == POSTGRES_IMAGE
    assert re.fullmatch(r"postgres:17-alpine@sha256:[0-9a-f]{64}", workflow_image)


def test_python_package_contract() -> None:
    config = tomllib.loads(read_required("pyproject.toml"))
    project = config["project"]
    assert project["name"] == "bunson"
    assert project["requires-python"] == ">=3.11"
    assert config["build-system"]["build-backend"] == "uv_build"

    dependencies = dependency_map(config)
    for name, version in PYTHON_PINS.items():
        if name == "psycopg":
            continue
        assert dependencies[name] == f"{name}=={version}"
    assert dependencies["psycopg"] == f"psycopg[binary]=={PYTHON_PINS['psycopg']}"
    assert "asyncpg" not in dependencies
    assert "uvloop" not in dependencies
    assert config["dependency-groups"]["migration"] == ["alembic==1.19.1"]
    assert "alembic==1.19.1" not in project["dependencies"]
    assert config["tool"]["uv"]["default-groups"] == ["dev", "migration"]
    assert config["tool"]["uv"]["environments"] == [
        "sys_platform == 'linux' and platform_machine == 'x86_64'",
        "sys_platform == 'linux' and platform_machine == 'ppc64le'",
    ]
    assert {"ruff", "ty", "pytest"} <= config["tool"].keys()

    package = importlib.import_module("bunson")
    assert package.__version__ == "0.1.0"


def test_lock_uses_psycopg_binary_and_excludes_forbidden_packages() -> None:
    lock = tomllib.loads(read_required("uv.lock"))
    names = {package["name"] for package in lock["package"]}
    assert {"psycopg", "psycopg-binary"} <= names
    assert names.isdisjoint({"asyncpg", "uvloop"})


def test_justfile_owns_all_verification_commands() -> None:
    justfile = read_required("justfile")
    verify = justfile.split("verify:", maxsplit=1)[1]
    expected = (
        "uv run python scripts/audit_ppc64le_lock.py",
        "uv run ruff check .",
        "uv run ruff format --check .",
        "uv run ty check",
        "git ls-files -z | xargs -0 uv run detect-secrets-hook --baseline .secrets.baseline --",
        "actionlint",
        "zizmor .github/workflows/",
        "uv run pytest -q",
        "just verify-container",
    )
    positions = [verify.index(command) for command in expected]
    assert positions == sorted(positions)


def test_container_build_excludes_default_groups_and_runs_as_non_root() -> None:
    containerfile = read_required("Containerfile")
    assert containerfile.count("uv sync --frozen --no-default-groups") == PRODUCTION_SYNC_COUNT
    assert "--no-install-project" in containerfile
    assert "uvicorn" in containerfile
    assert "bunson.app:create_app" in containerfile
    assert "--factory" in containerfile
    assert "USER bunson" in containerfile
    assert not re.search(r"pytest|just verify", containerfile, re.IGNORECASE)


def test_container_verifier_builds_only_supported_targets() -> None:
    verifier = read_required("scripts/verify-container.sh")
    assert "set -euo pipefail" in verifier
    assert verifier.count("linux/amd64") == 1
    assert verifier.count("linux/ppc64le") == 1
    assert "docker buildx build" in verifier
    assert "--load" in verifier
    assert not re.search(r"pytest|just verify", verifier, re.IGNORECASE)


def test_docker_context_is_allowlisted() -> None:
    dockerignore = read_required(".dockerignore").splitlines()
    assert dockerignore[0] == "**"
    assert {"!Containerfile", "!pyproject.toml", "!uv.lock", "!README.md", "!src/**"} <= set(
        dockerignore
    )
    assert not any(pattern.startswith("!.git") for pattern in dockerignore)


@pytest.mark.parametrize("consumer", [".pre-commit-config.yaml", ".github/workflows/verify.yml"])
def test_gate_consumer_invokes_only_shared_recipe(consumer: str) -> None:
    text = read_required(consumer)
    command_lines = [line.strip() for line in text.splitlines() if "just verify" in line]
    assert command_lines in (["entry: just verify"], ["run: just verify"])
    forbidden = (
        "uv run ruff",
        "uv run ty check",
        "uv run detect-secrets",
        "uv run pytest",
        "run: actionlint",
        "run: zizmor",
    )
    without_recipe = text.replace("just verify", "")
    assert not any(command in without_recipe for command in forbidden)


def test_native_verifier_versions_and_ci_matrix_are_explicit(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workflow = read_required(".github/workflows/verify.yml")
    readme = read_required("README.md")
    for tool, repo, tag in (
        ("just", "casey/just", "1.57.0"),
        ("actionlint", "rhysd/actionlint", "v1.7.12"),
        ("zizmor", "zizmorcore/zizmor", "v1.29.0"),
    ):
        version = tag.removeprefix("v")
        assert version in readme
        release = f"https://github.com/{repo}/releases/download/{tag}/"
        assert re.search(
            rf"^ +install_release {tool} \\\n"
            rf" +{re.escape(release)}\S+ \\\n"
            r" +[0-9a-f]{64}$",
            workflow,
            re.MULTILINE,
        ), f"CI must install the pinned {tool} release with a SHA-256 digest"
    assert 'python-version: ["3.11", "3.12", "3.13", "3.14", "3.15"]' in workflow
    assert "uv sync --frozen" in readme
    assert "just verify" in readme
    assert "astral-sh/setup-uv@20cfd1bf945f4377ade1205e4dbc17946fc9a30d" in workflow
    assert "version: 0.12.1" in workflow
    assert "astral.sh/uv/install.sh" not in workflow
    qemu = "docker/setup-qemu-action@96fe6ef7f33517b61c61be40b68a1882f3264fb8  # v4.2.0"
    buildx = "docker/setup-buildx-action@bb05f3f5519dd87d3ba754cc423b652a5edd6d2c  # v4.2.0"
    assert qemu in workflow
    assert workflow.count("docker/setup-buildx-action@") == 1
    buildx_start = f"      - uses: {buildx}"
    assert buildx_start in workflow
    assert workflow.index(qemu) < workflow.index(buildx) < workflow.index("run: just verify")
    buildx_step = (
        workflow[workflow.index(buildx_start) :].split("\n      - uses:", maxsplit=1)[0] + "\n"
    )
    assert buildx_step == (
        f"{buildx_start}\n"
        "        with:\n"
        "          version: v0.36.1\n"
        "          driver-opts: >-\n"
        "            image=moby/buildkit:v0.32.2@"
        "sha256:28a898719c18a33f4e8000685287fa36fd0dd9560c6440227d3a732d79bb41d8\n"
    )
    assert (
        "image: docker.io/tonistiigi/binfmt@"
        "sha256:400a4873b838d1b89194d982c45e5fb3cda4593fbfd7e08a02e76b03b21166f0"
    ) in workflow

    installer = workflow.split("      - name: Install pinned tools\n", 1)[1]
    installer = installer.split("\n      - name:", 1)[0]
    assert "        shell: bash\n" in installer
    script = textwrap.dedent(installer.split("        run: |\n", 1)[1])
    download_stub = """\
curl() {
  while [[ "$1" != -o ]]; do shift; done
  printf 'corrupt archive\\n' > "$2"
}
tar() { exit 99; }
"""
    bash = shutil.which("bash")
    assert bash is not None, "workflow verification requires Bash"
    path_file = tmp_path / "path"
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("GITHUB_PATH", str(path_file))
    monkeypatch.setenv("LC_ALL", "C")
    result = subprocess.run(  # noqa: S603 - exercise the repository's own installer.
        [bash, "--noprofile", "--norc", "-eo", "pipefail", "-c", download_stub + script],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "just.tar.gz: FAILED" in result.stdout
    assert not path_file.exists()


def test_ci_uses_postgres_service_database() -> None:
    workflow = read_required(".github/workflows/verify.yml")
    conftest = read_required("tests/conftest.py")
    assert "services:" in workflow
    assert "postgres:" in workflow
    assert_postgres_image_contract(workflow, conftest)
    assert "pg_isready" in workflow
    assert "TEST_DATABASE_URL:" in workflow
    assert "postgresql+psycopg://" in workflow


@pytest.mark.parametrize(
    ("workflow", "conftest", "error"),
    [
        (
            "jobs:\n  verify:\n    services:\n      redis:\n        image: redis:8\n",
            VALID_CONFTEST_SNIPPET,
            "postgres service must define exactly one image",
        ),
        (
            VALID_WORKFLOW_SNIPPET + "        image: postgres:17-alpine\n",
            VALID_CONFTEST_SNIPPET,
            "postgres service must define exactly one image",
        ),
        (VALID_WORKFLOW_SNIPPET, "value = 1\n", "exactly one postgres_url fixture"),
        (
            VALID_WORKFLOW_SNIPPET,
            "@pytest.fixture\ndef postgres_url():\n"
            "    with PostgresContainer('one'):\n"
            "        pass\n"
            "    with PostgresContainer('two'):\n"
            "        pass\n",
            "exactly one PostgresContainer call",
        ),
        (
            "jobs:\n"
            "  decoy:\n"
            "    services:\n"
            "      postgres:\n"
            f"        image: {POSTGRES_IMAGE}\n"
            "  verify:\n"
            "    services:\n"
            "      postgres: {image: postgres:17-alpine}\n",
            VALID_CONFTEST_SNIPPET,
            "postgres service must define exactly one image",
        ),
        (
            VALID_WORKFLOW_SNIPPET,
            "from testcontainers.community.postgres import PostgresContainer\n"
            "from testcontainers.community.postgres import PostgresContainer as ActualContainer\n"
            "@pytest.fixture\ndef postgres_url():\n"
            "    with ActualContainer('postgres:17-alpine'):\n        pass\n"
            "    return\n"
            f"    with PostgresContainer('{POSTGRES_IMAGE}'):\n        pass\n",
            "import PostgresContainer exactly once without an alias",
        ),
        (
            VALID_WORKFLOW_SNIPPET,
            "@pytest.fixture\ndef postgres_url():\n"
            "    with PostgresContainer(POSTGRES_IMAGE):\n        pass\n",
            "string literal",
        ),
        (
            VALID_WORKFLOW_SNIPPET,
            "@pytest.fixture\ndef postgres_url():\n"
            "    with PostgresContainer('postgres:17-alpine@sha256:"
            + "0" * 64
            + "'):\n        pass\n",
            "images must match",
        ),
        (
            "jobs:\n  verify:\n    services:\n      postgres:\n        image: postgres:17-alpine\n",
            "@pytest.fixture\ndef postgres_url():\n"
            "    with PostgresContainer('postgres:17-alpine'):\n"
            "        pass\n",
            "assert 'postgres:17-alpine'",
        ),
        (
            "jobs:\n"
            "  verify:\n"
            "    env:\n"
            "      postgres:\n"
            f"        image: {POSTGRES_IMAGE}\n"
            "    services:\n"
            "      postgres:\n"
            "        image: postgres:17-alpine\n",
            VALID_CONFTEST_SNIPPET,
            "images must match",
        ),
        (
            VALID_WORKFLOW_SNIPPET,
            f"def unused():\n    with PostgresContainer('{POSTGRES_IMAGE}'):\n        pass\n",
            "exactly one postgres_url fixture",
        ),
        (
            VALID_WORKFLOW_SNIPPET,
            VALID_CONFTEST_SNIPPET
            + "    if enabled:\n"
            + "        with PostgresContainer('postgres:17-alpine'):\n"
            + "            pass\n",
            "no other PostgresContainer calls",
        ),
        (
            VALID_WORKFLOW_SNIPPET,
            f"def postgres_url():\n    with PostgresContainer('{POSTGRES_IMAGE}'):\n        pass\n",
            "decorated with pytest.fixture",
        ),
        (
            VALID_WORKFLOW_SNIPPET,
            "@pytest.fixture\ndef postgres_url():\n"
            f"    if False:\n        with PostgresContainer('{POSTGRES_IMAGE}'):\n"
            "            pass\n"
            "    with tc.PostgresContainer('postgres:17-alpine'):\n"
            "        pass\n",
            "exactly one PostgresContainer call",
        ),
    ],
)
def test_postgres_image_contract_rejects_drift(workflow: str, conftest: str, error: str) -> None:
    with pytest.raises(AssertionError, match=error):
        assert_postgres_image_contract(workflow, conftest)


def test_secret_gate_rejects_detected_secret(tmp_path: pathlib.Path) -> None:
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("token = ghp_" + "A" * 36 + "\n")
    hook = pathlib.Path(sys.executable).with_name("detect-secrets-hook")

    result = subprocess.run(  # noqa: S603 - this test exercises the locked hook executable.
        [
            str(hook),
            "--baseline",
            str(ROOT / ".secrets.baseline"),
            "--",
            str(secret_file),
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "Potential secrets" in result.stdout


def test_prek_fresh_checkout_commands_are_documented_and_hook_is_local() -> None:
    config = read_required(".pre-commit-config.yaml")
    readme = read_required("README.md")
    assert "repo: local" in config
    assert "uv run prek install" in readme
    assert "uv run prek run --all-files" in readme
