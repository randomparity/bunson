import asyncio
from http import HTTPStatus

import httpx
import pytest

from bunson.app import create_app
from bunson.workers import WorkerSupervisor


class RecordingSupervisor(WorkerSupervisor):
    def __init__(self) -> None:
        self.events: list[str] = []

    async def start(self) -> None:
        self.events.append("started")

    async def stop(self) -> None:
        self.events.append("stopped")


class FailingSupervisor(WorkerSupervisor):
    def __init__(self) -> None:
        self.stop_calls = 0
        self.partially_started = False

    async def start(self) -> None:
        self.partially_started = True
        raise RuntimeError("startup failed")

    async def stop(self) -> None:
        self.stop_calls += 1
        self.partially_started = False
        raise RuntimeError("cleanup failed")


class CancelledStartupSupervisor(FailingSupervisor):
    async def start(self) -> None:
        self.partially_started = True
        raise asyncio.CancelledError

    async def stop(self) -> None:
        self.stop_calls += 1
        self.partially_started = False


class CancelledCleanupSupervisor(FailingSupervisor):
    async def stop(self) -> None:
        self.stop_calls += 1
        self.partially_started = False
        raise asyncio.CancelledError


class ShutdownFailingSupervisor(RecordingSupervisor):
    async def stop(self) -> None:
        self.events.append("stopped")
        raise RuntimeError("shutdown failed")


@pytest.mark.asyncio
async def test_application_starts_before_health_and_stops_after_exit() -> None:
    supervisor = RecordingSupervisor()
    app = create_app(supervisor)
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        response = await client.get("/healthz")
        assert supervisor.events == ["started"]
        assert response.status_code == HTTPStatus.OK
        assert response.json() == {"status": "ok"}
    assert supervisor.events == ["started", "stopped"]


@pytest.mark.asyncio
async def test_startup_failure_cleans_up_without_serving_and_preserves_error() -> None:
    supervisor = FailingSupervisor()
    entered = False
    app = create_app(supervisor)

    with pytest.raises(RuntimeError, match="startup failed") as error:
        async with app.router.lifespan_context(app):
            entered = True

    assert entered is False
    assert supervisor.stop_calls == 1
    assert supervisor.partially_started is False
    assert error.value.__notes__ == ["Supervisor cleanup also failed: cleanup failed"]


@pytest.mark.asyncio
async def test_startup_cancellation_cleans_up_partial_state() -> None:
    supervisor = CancelledStartupSupervisor()
    app = create_app(supervisor)

    with pytest.raises(asyncio.CancelledError):
        async with app.router.lifespan_context(app):
            pytest.fail("cancelled startup must not enter the application lifespan")

    assert supervisor.stop_calls == 1
    assert supervisor.partially_started is False


@pytest.mark.asyncio
async def test_cleanup_cancellation_preserves_startup_error() -> None:
    supervisor = CancelledCleanupSupervisor()
    app = create_app(supervisor)

    with pytest.raises(RuntimeError, match="startup failed") as error:
        async with app.router.lifespan_context(app):
            pytest.fail("failed startup must not enter the application lifespan")

    assert supervisor.stop_calls == 1
    assert supervisor.partially_started is False
    assert error.value.__notes__ == ["Supervisor cleanup also failed: "]


@pytest.mark.asyncio
async def test_shutdown_failure_preserves_lifespan_body_error() -> None:
    supervisor = ShutdownFailingSupervisor()
    app = create_app(supervisor)

    with pytest.raises(ValueError, match="body failed") as error:
        async with app.router.lifespan_context(app):
            raise ValueError("body failed")

    assert supervisor.events == ["started", "stopped"]
    assert error.value.__notes__ == ["Supervisor cleanup also failed: shutdown failed"]


@pytest.mark.asyncio
async def test_shutdown_failure_preserves_lifespan_cancellation() -> None:
    supervisor = ShutdownFailingSupervisor()
    app = create_app(supervisor)

    with pytest.raises(asyncio.CancelledError) as error:
        async with app.router.lifespan_context(app):
            raise asyncio.CancelledError

    assert supervisor.events == ["started", "stopped"]
    assert error.value.__notes__ == ["Supervisor cleanup also failed: shutdown failed"]


@pytest.mark.asyncio
async def test_shutdown_failure_propagates_without_lifespan_body_error() -> None:
    supervisor = ShutdownFailingSupervisor()
    app = create_app(supervisor)

    with pytest.raises(RuntimeError, match="shutdown failed"):
        async with app.router.lifespan_context(app):
            pass

    assert supervisor.events == ["started", "stopped"]
