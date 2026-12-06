import psycopg2
import psycopg2.extras
import psycopg2.pool

from app.core.config import settings
from app.core.logger import logger


class Database:

    _instance = None

    def __init__(self):
        psycopg2.extras.register_uuid()

        self.pool = psycopg2.pool.ThreadedConnectionPool(
            minconn=1,
            maxconn=10,
            dsn=settings.database_url
        )
        logger.info("Database connection pool created", {"minconn": 1, "maxconn": 10})

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()

        return cls._instance

    def get_conn(self):
        """Borrow a connection from the pool."""
        return self.pool.getconn()

    def release_conn(self, conn):
        """Return a connection to the pool."""
        self.pool.putconn(conn)

    def close_all(self):
        """Close all connections in the pool."""
        self.pool.closeall()