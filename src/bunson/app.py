from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from bunson.workers import WorkerSupervisor


def create_app(supervisor: WorkerSupervisor | None = None) -> FastAPI:
    """Create the HTTP application and own its worker lifecycle."""
    worker_supervisor = supervisor if supervisor is not None else WorkerSupervisor()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            await worker_supervisor.start()
        except BaseException as startup_error:
            try:
                await worker_supervisor.stop()
            except BaseException as cleanup_error:
                startup_error.add_note(f"Supervisor cleanup also failed: {cleanup_error}")
            raise

        try:
            yield
        except BaseException as lifespan_error:
            try:
                await worker_supervisor.stop()
            except BaseException as cleanup_error:
                lifespan_error.add_note(f"Supervisor cleanup also failed: {cleanup_error}")
            raise
        else:
            await worker_supervisor.stop()

    app = FastAPI(lifespan=lifespan)

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
