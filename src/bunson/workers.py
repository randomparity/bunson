class WorkerSupervisor:
    """Own the lifecycle seam for background workers."""

    async def start(self) -> None:
        """Start all managed workers."""

    async def stop(self) -> None:
        """Stop all managed workers; repeated calls are safe."""
