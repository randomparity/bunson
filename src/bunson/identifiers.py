import secrets
import time
import uuid


def uuid7() -> uuid.UUID:
    """Return a stateless RFC 9562 UUIDv7."""
    millisecond = time.time_ns() // 1_000_000
    random_payload = secrets.randbits(74)
    random_a = random_payload >> 62
    random_b = random_payload & ((1 << 62) - 1)
    value = millisecond << 80
    value |= 0x7 << 76
    value |= random_a << 64
    value |= 0b10 << 62
    value |= random_b
    return uuid.UUID(int=value)
