#!/usr/bin/env python3
"""Audit locked runtime packages for CPython 3.11 Linux ppc64le wheels."""

from __future__ import annotations

import sys
import tomllib
from collections import deque
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from packaging.markers import Marker, default_environment
from packaging.specifiers import SpecifierSet
from packaging.tags import Tag, compatible_tags, cpython_tags
from packaging.utils import canonicalize_name, parse_wheel_filename

TARGET_ENVIRONMENT = {
    **default_environment(),
    "implementation_name": "cpython",
    "platform_machine": "ppc64le",
    "platform_python_implementation": "CPython",
    "python_full_version": "3.11.0",
    "python_version": "3.11",
    "sys_platform": "linux",
}
TARGET_MARKER = "sys_platform == 'linux' and platform_machine == 'ppc64le'"
EXPIRED_MILESTONES: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Exemption:
    """An ADR 0027 source-build exemption."""

    package: str
    versions: str
    reviewer: str
    expires: str


# ADR 0027's accepted list is empty. Entries require all Exemption fields.
EXEMPTIONS: tuple[Exemption, ...] = ()
CLI_WITH_ROOT_ARGUMENT = 2


def validate_exemptions(exemptions: tuple[Exemption, ...], *, today: date) -> dict[str, Exemption]:
    """Validate the enumerated exemption list and index it by normalized name."""
    validated: dict[str, Exemption] = {}
    for exemption in exemptions:
        name = canonicalize_name(exemption.package)
        if not name or not exemption.reviewer.strip():
            raise ValueError(f"exemption for {name or '<blank>'} requires a reviewer")
        if name in validated:
            raise ValueError(f"duplicate exemption for {name}")
        SpecifierSet(exemption.versions)
        if _expiry_has_passed(exemption.expires, today=today):
            raise ValueError(f"exemption for {name} expired at {exemption.expires}")
        validated[name] = exemption
    return validated


def _expiry_has_passed(expiry: str, *, today: date) -> bool:
    if not expiry:
        raise ValueError("exemption expiry must be an ISO date or milestone")
    try:
        return date.fromisoformat(expiry) < today
    except ValueError:
        if not expiry.startswith("M") or not expiry[1:].isdigit():
            raise ValueError("exemption expiry must be an ISO date or milestone") from None
        return expiry in EXPIRED_MILESTONES


def _target_tags() -> frozenset[Tag]:
    platforms = [f"manylinux_2_{minor}_ppc64le" for minor in range(36, 16, -1)]
    platforms.extend(["manylinux2014_ppc64le", "manylinux2010_ppc64le", "manylinux1_ppc64le"])
    tags = set(cpython_tags((3, 11), platforms=platforms))
    tags.update(compatible_tags((3, 11), interpreter="cp311", platforms=platforms))
    tags.add(Tag("py3", "none", "any"))
    return frozenset(tags)


def _load_toml(content: str, *, filename: str) -> dict[str, Any]:
    try:
        return tomllib.loads(content)
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{filename}: malformed TOML: {error}") from error


def _dependency_is_active(dependency: dict[str, Any]) -> bool:
    marker = dependency.get("marker")
    return marker is None or Marker(str(marker)).evaluate(TARGET_ENVIRONMENT)


def _selected_packages(lock: dict[str, Any]) -> list[dict[str, Any]]:
    packages = lock.get("package")
    if not isinstance(packages, list):
        raise ValueError("uv.lock: package list is missing")
    by_name: dict[str, list[dict[str, Any]]] = {}
    for package in packages:
        if not isinstance(package, dict) or not isinstance(package.get("name"), str):
            raise ValueError("uv.lock: malformed package entry")
        by_name.setdefault(canonicalize_name(package["name"]), []).append(package)
    roots = [package for package in packages if package.get("source", {}).get("editable") == "."]
    if len(roots) != 1:
        raise ValueError("uv.lock: expected one editable project root")
    return _walk_dependencies(roots[0], by_name)


def _walk_dependencies(
    root: dict[str, Any], by_name: dict[str, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    selected: dict[tuple[str, str], dict[str, Any]] = {}
    queue = deque(_dependencies(root))
    while queue:
        dependency = queue.popleft()
        if not _dependency_is_active(dependency):
            continue
        package = _resolve_dependency(dependency, by_name)
        key = (canonicalize_name(package["name"]), str(package.get("version", "")))
        if key in selected:
            continue
        selected[key] = package
        queue.extend(_dependencies(package))
    return list(selected.values())


def _dependencies(package: dict[str, Any]) -> list[dict[str, Any]]:
    pin = f"{canonicalize_name(package['name'])}=={package.get('version', '')}"
    dependencies = package.get("dependencies", [])
    if not isinstance(dependencies, list):
        raise ValueError(f"{pin}: dependencies must be a list")
    for dependency in dependencies:
        if not isinstance(dependency, dict):
            raise ValueError(f"{pin}: malformed dependency edge")
        name = dependency.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{pin}: malformed dependency edge")
    return dependencies


def _resolve_dependency(
    dependency: dict[str, Any], by_name: dict[str, list[dict[str, Any]]]
) -> dict[str, Any]:
    name = canonicalize_name(str(dependency.get("name", "")))
    candidates = by_name.get(name, [])
    version = dependency.get("version")
    if version is not None:
        candidates = [package for package in candidates if package.get("version") == version]
    active = [package for package in candidates if _package_is_active(package)]
    if len(active) != 1:
        raise ValueError(f"uv.lock: dependency {name} resolves to {len(active)} packages")
    return active[0]


def _package_is_active(package: dict[str, Any]) -> bool:
    marker = package.get("resolution-markers")
    if marker is None:
        return True
    markers = marker if isinstance(marker, list) else [marker]
    return any(Marker(str(item)).evaluate(TARGET_ENVIRONMENT) for item in markers)


def _has_compatible_wheel(package: dict[str, Any], target_tags: frozenset[Tag]) -> bool:
    wheels = package.get("wheels", [])
    if not isinstance(wheels, list):
        raise ValueError("wheel artifact list is malformed")
    compatible = False
    for wheel in wheels:
        url = wheel.get("url") if isinstance(wheel, dict) else None
        if not isinstance(url, str):
            raise ValueError("malformed wheel artifact")
        filename = unquote(Path(urlparse(url).path).name)
        try:
            _, _, _, tags = parse_wheel_filename(filename)
        except Exception as error:
            raise ValueError(f"malformed wheel artifact {filename!r}") from error
        compatible = compatible or not tags.isdisjoint(target_tags)
    return compatible


def audit_lock(pyproject_content: str, lock_content: str, *, today: date) -> list[str]:
    """Return audited package pins or raise for a portability violation."""
    pyproject = _load_toml(pyproject_content, filename="pyproject.toml")
    environments = pyproject.get("tool", {}).get("uv", {}).get("environments", [])
    if TARGET_MARKER not in environments:
        raise ValueError("pyproject.toml does not declare linux/ppc64le")
    lock = _load_toml(lock_content, filename="uv.lock")
    exemptions = validate_exemptions(EXEMPTIONS, today=today)
    target_tags = _target_tags()
    audited: list[str] = []
    for package in _selected_packages(lock):
        name = canonicalize_name(package["name"])
        version = str(package.get("version", ""))
        pin = f"{name}=={version}"
        exemption = exemptions.get(name)
        if exemption and version in SpecifierSet(exemption.versions):
            audited.append(pin)
            continue
        source = package.get("source", {})
        if not isinstance(source, dict) or "registry" not in source:
            raise ValueError(f"{pin}: non-registry source is not exempt")
        try:
            compatible = _has_compatible_wheel(package, target_tags)
        except ValueError as error:
            raise ValueError(f"{pin}: {error}") from error
        if not compatible:
            raise ValueError(f"{pin}: no compatible ppc64le wheel")
        audited.append(pin)
    return sorted(audited)


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) == CLI_WITH_ROOT_ARGUMENT else Path.cwd()
    try:
        audited = audit_lock(
            (root / "pyproject.toml").read_text(),
            (root / "uv.lock").read_text(),
            today=date.today(),
        )
    except (OSError, ValueError) as error:
        print(f"ppc64le lock audit failed: {error}", file=sys.stderr)
        return 1
    print(f"ppc64le lock audit passed: {len(audited)} runtime package(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
