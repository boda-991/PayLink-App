"""Background worker for Unknown payment retries.

Runs inside the FastAPI process. It periodically asks billers about payments
that are stuck in Unknown (timeout / no confirmation) and settles them only
when the biller gives a definite answer. After 3 attempts per payment it
stops and waits for reconciliation (per brief).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from app.core.logger import logger
from app.modules.biller_catalog.service import BillerCatalogService
from app.modules.biller_integration.factory import BillerAdapterFactory
from app.modules.payments.repository import PaymentRepository
from app.modules.payments.retries import CheckPaymentStatusCommand, RetryScheduler
from app.modules.payments.service import PaymentService

DEFAULT_INTERVAL_SECONDS = 30


def _make_command_factory(
    repository: PaymentRepository,
    catalog: BillerCatalogService,
    adapters: BillerAdapterFactory,
):
    """Build a command for a payment, resolving the right biller adapter."""

    def make(payment):
        service = catalog.get_service(payment.service_id)
        biller = catalog.get_biller(service.biller_id)
        adapter = adapters.get_adapter(biller.name)
        return CheckPaymentStatusCommand(
            payment_id=payment.payment_id,
            reference=payment.payment_reference,
            adapter=adapter,
            repository=repository,
            publish=PaymentService.get_instance()._publish,
        )

    return make


class UnknownPaymentWorker:
    def __init__(
        self,
        *,
        repository: PaymentRepository | None = None,
        catalog: BillerCatalogService | None = None,
        adapters: BillerAdapterFactory | None = None,
        interval_seconds: int = DEFAULT_INTERVAL_SECONDS,
    ):
        self.repository = repository or PaymentRepository.get_instance()
        self.catalog = catalog or BillerCatalogService.get_instance()
        self.adapters = adapters or BillerAdapterFactory()
        self.interval_seconds = interval_seconds
        self.scheduler = RetryScheduler(
            _make_command_factory(self.repository, self.catalog, self.adapters)
        )
        self._task: asyncio.Task | None = None
        self._running = False

    def run_once(self) -> int:
        """Run one retry pass. Returns number of unknown payments seen."""
        try:
            payments = self.repository.list_payments_by_status("unknown")
        except Exception as exc:  # noqa: BLE001 - worker must not crash the app
            logger.error(exc, {"worker": "unknown-retry", "phase": "list"})
            return 0

        if not payments:
            return 0

        # Run synchronously (DB/HTTP); this method is called via asyncio.to_thread.
        try:
            self.scheduler.run_due(payments, datetime.now(UTC))
        except Exception as exc:  # noqa: BLE001 - worker must not crash the app
            logger.error(exc, {"worker": "unknown-retry", "phase": "run"})
        return len(payments)

    async def _loop(self) -> None:
        while self._running:
            count = await asyncio.to_thread(self.run_once)
            if count:
                logger.info("Unknown retry pass completed", {"unknown_count": count})
            await asyncio.sleep(self.interval_seconds)

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info(
            "Unknown payment retry worker started",
            {"interval_seconds": self.interval_seconds},
        )

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("Unknown payment retry worker stopped")
