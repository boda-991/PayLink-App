from fastapi import FastAPI

from app.core.correlation_id import CorrelationIdMiddleware
from app.core.error_handler import register_error_handlers
from app.core.idempotency import IdempotencyMiddleware
from app.core.logger import logger
from app.core.migrations import run_migrations, run_seed
from app.modules.payments.retry_worker import UnknownPaymentWorker
from app.router import AppRouter


class Application:

    _instance = None

    def __init__(self):
        self.app = FastAPI(
            title="PayLink API",
            version="1.0.0",
            telemetry={"logs": False},
        )
        self.retry_worker = UnknownPaymentWorker()

        @self.app.get("/health", tags=["Health"])
        def health_check():
            return {"status": "ok"}

        @self.app.on_event("startup")
        async def _startup():
            # Make `docker compose up` work without manual migration/seed steps.
            run_migrations()
            run_seed()
            self.retry_worker.start()

        @self.app.on_event("shutdown")
        async def _shutdown():
            await self.retry_worker.stop()

        register_error_handlers(self.app)

        # Middleware runs outermost-first: correlation id wraps everything,
        # idempotency guards payment writes (BR-14) once that module lands.
        self.app.add_middleware(
            IdempotencyMiddleware,
            protected_prefixes=("/payments", "/wallets"),
        )
        self.app.add_middleware(CorrelationIdMiddleware)

        logger.info("PayLink API started")

        self._register_routers()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()

        return cls._instance

    def _register_routers(self):
        self.app.include_router(AppRouter.get_instance().get_router())

    def get_app(self):
        return self.app


app = Application.get_instance().get_app()
