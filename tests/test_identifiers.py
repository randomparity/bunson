import time
import uuid

from bunson.identifiers import uuid7

UUID_VERSION = 7


def test_uuid7_has_expected_version_and_variant() -> None:
    identifier = uuid7()

    assert identifier.version == UUID_VERSION
    assert identifier.variant == uuid.RFC_4122


def test_uuid7_uses_current_millisecond_and_random_payload() -> None:
    before = time.time_ns() // 1_000_000
    identifiers = [uuid7() for _ in range(100)]
    after = time.time_ns() // 1_000_000

    assert len(set(identifiers)) == len(identifiers)
    assert all(before <= identifier.int >> 80 <= after for identifier in identifiers)
