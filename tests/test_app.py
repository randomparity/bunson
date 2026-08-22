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

    async def start(self) -> None:
        raise RuntimeError("startup failed")

    async def stop(self) -> None:
        self.stop_calls += 1
        raise RuntimeError("cleanup failed")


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
    assert error.value.__notes__ == ["Supervisor cleanup also failed: cleanup failed"]
