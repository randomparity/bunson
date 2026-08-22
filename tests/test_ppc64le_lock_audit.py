from __future__ import annotations

import importlib.util
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "audit_ppc64le_lock.py"
SPEC = importlib.util.spec_from_file_location("audit_ppc64le_lock", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
AUDIT_MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = AUDIT_MODULE
SPEC.loader.exec_module(AUDIT_MODULE)

Exemption = AUDIT_MODULE.Exemption
audit_lock = AUDIT_MODULE.audit_lock
validate_exemptions = AUDIT_MODULE.validate_exemptions

PURE_WHEEL = "demo-1.0-py3-none-any.whl"
PPC_WHEEL = "demo-1.0-cp311-cp311-manylinux_2_17_ppc64le.whl"


def project(package_blocks: str, dependencies: str = '{ name = "demo" }') -> tuple[str, str]:
    pyproject = """
[project]
name = "fixture"
version = "1.0"
requires-python = ">=3.11"

[tool.uv]
environments = [
  "sys_platform == 'linux' and platform_machine == 'x86_64'",
  "sys_platform == 'linux' and platform_machine == 'ppc64le'",
]
"""
    lock = f"""
version = 1
revision = 3
requires-python = ">=3.11"

[[package]]
name = "fixture"
version = "1.0"
source = {{ editable = "." }}
dependencies = [{dependencies}]

{package_blocks}
"""
    return pyproject, lock


def registry_package(*wheels: str, name: str = "demo", version: str = "1.0") -> str:
    artifacts = ",\n".join(
        f'  {{ url = "https://example.invalid/{wheel}", hash = "sha256:00", size = 1 }}'
        for wheel in wheels
    )
    return f"""
[[package]]
name = "{name}"
version = "{version}"
source = {{ registry = "https://pypi.org/simple" }}
wheels = [
{artifacts}
]
"""


@pytest.mark.parametrize("wheel", [PURE_WHEEL, PPC_WHEEL])
def test_accepts_portable_runtime_wheels(wheel: str) -> None:
    pyproject, lock = project(registry_package(wheel))

    result = audit_lock(pyproject, lock, today=date(2026, 8, 22))

    assert result == ["demo==1.0"]


def test_ignores_inactive_dependency_markers() -> None:
    pyproject, lock = project(
        registry_package("demo-1.0-cp311-cp311-win_amd64.whl"),
        dependencies='{ name = "demo", marker = "sys_platform == \'win32\'" }',
    )

    assert audit_lock(pyproject, lock, today=date(2026, 8, 22)) == []


@pytest.mark.parametrize(
    ("package", "message"),
    [
        (registry_package(), "demo==1.0: no compatible ppc64le wheel"),
        (registry_package("not-a-wheel.zip"), "demo==1.0: malformed wheel artifact"),
        (
            """
[[package]]
name = "demo"
version = "1.0"
source = { git = "https://example.invalid/demo.git" }
""",
            "demo==1.0: non-registry source is not exempt",
        ),
    ],
)
def test_fails_closed_for_unportable_artifacts(package: str, message: str) -> None:
    pyproject, lock = project(package)

    with pytest.raises(ValueError, match=message):
        audit_lock(pyproject, lock, today=date(2026, 8, 22))


def test_rejects_missing_ppc64le_environment() -> None:
    pyproject, lock = project(registry_package(PURE_WHEEL))

    with pytest.raises(ValueError, match=r"pyproject\.toml does not declare linux/ppc64le"):
        audit_lock(pyproject.replace("ppc64le", "aarch64"), lock, today=date(2026, 8, 22))


@pytest.mark.parametrize(
    ("lock_edit", "message"),
    [
        ('dependencies = ["demo"]', "fixture==1.0: malformed dependency edge"),
        ('dependencies = "demo"', "fixture==1.0: dependencies must be a list"),
    ],
)
def test_rejects_malformed_dependency_graph(lock_edit: str, message: str) -> None:
    pyproject, lock = project(registry_package(PURE_WHEEL))
    malformed = lock.replace('dependencies = [{ name = "demo" }]', lock_edit)

    with pytest.raises(ValueError, match=message):
        audit_lock(pyproject, malformed, today=date(2026, 8, 22))


def test_exemptions_require_accountability_and_expiry() -> None:
    malformed = Exemption("demo", "==1.0", "", "2026-09-01")
    expired = Exemption("demo", "==1.0", "reviewer", "2026-08-21")

    with pytest.raises(ValueError, match="reviewer"):
        validate_exemptions((malformed,), today=date(2026, 8, 22))
    with pytest.raises(ValueError, match="expired"):
        validate_exemptions((expired,), today=date(2026, 8, 22))


def test_cli_reports_all_selected_packages(tmp_path: Path) -> None:
    pyproject, lock = project(registry_package(PURE_WHEEL))
    (tmp_path / "pyproject.toml").write_text(pyproject)
    (tmp_path / "uv.lock").write_text(lock)

    completed = subprocess.run(  # noqa: S603 - fixed interpreter and repository-owned script.
        [sys.executable, "scripts/audit_ppc64le_lock.py", str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0
    assert completed.stdout == "ppc64le lock audit passed: 1 runtime package(s)\n"
