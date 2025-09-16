import logging
import os
import time
from contextlib import contextmanager, suppress
from datetime import datetime, timedelta
from pathlib import Path
from typing import Generator, Optional

import pymysql
from dotenv import load_dotenv
from pymysql.connections import Connection
from pymysql.cursors import Cursor, DictCursor

from utils.logger import configure_logger
from services.aws import SecretsManagerWrapper

logger = configure_logger(Path(__file__).stem, logging.INFO)


class DatabaseError(Exception):
    """Base class for database-related errors."""

    pass


class ConnectionError(DatabaseError):
    """Error occurred while establishing or maintaining database connection."""

    pass


class TransactionError(DatabaseError):
    """Error occurred during transaction execution."""

    pass


class MysqlDriver:
    """
    Database connection manager with context management and connection pooling for MySql.

    This class provides a robust interface for database operations with:
    - Automatic connection management
    - Connection pooling
    - Transaction support
    - Error handling and automatic reconnection
    - Connection state tracking
    """

    def __init__(
        self,
        dotenv_file: Optional[str | Path] = None,
        secrets_manager: Optional[SecretsManagerWrapper] = None,
        pool_size: int = 5,
        max_retries: int = 3,
        retry_delay: int = 1,
    ):
        self.dotenv_file = dotenv_file
        self.secrets_manager = secrets_manager
        self.pool_size = pool_size
        self.max_retries = max_retries
        self.retry_delay = retry_delay

        self._connection_pool: list[Connection] = []
        self._active_connections: set[Connection] = set()
        self._last_connection_check: datetime = datetime.min
        self._current_connection: Optional[Connection] = None

    def __enter__(self) -> "Database":
        """Context manager entry point."""
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit point."""
        self.close_all()

    @property
    def dotenv_file(self) -> Path | None:
        return self._dotenv_file

    @dotenv_file.setter
    def dotenv_file(self, dotenv_file: str | Path | None) -> None:
        if dotenv_file is None:
            self._dotenv_file = None
            return

        if dotenv_file == ".env" and Path(".env").exists():
            dotenv_file = Path(".env")
        elif dotenv_file is not None:
            dotenv_file = Path(dotenv_file)
            if not dotenv_file.exists():
                raise FileNotFoundError(f"Could not find {dotenv_file}")

        self._dotenv_file = dotenv_file
        # Update the env vars
        if self._dotenv_file:
            load_dotenv(self._dotenv_file)

    @property
    def connection(self) -> Connection:
        """Get the current active connection or create a new one."""
        if not self._current_connection or not self._is_connection_valid(self._current_connection):
            self._current_connection = self._get_connection()
        return self._current_connection

    @contextmanager
    def transaction(self) -> Generator[Connection, None, None]:
        """
        Context manager for database transactions.

        Automatically handles commit/rollback based on success/failure.

        Yields:
            Connection: Database connection for the transaction
        """
        connection = self.connection
        try:
            yield connection
            connection.commit()
        except Exception as e:
            connection.rollback()
            logger.error(f"Transaction failed, rolling back: {e}")
            raise TransactionError(f"Transaction failed: {e!s}") from e

    @contextmanager
    def cursor(self, cursor_class: type = DictCursor) -> Generator[Cursor, None, None]:
        """
        Context manager for database cursors.

        Args:
            cursor_class: The cursor class to use (defaults to DictCursor)

        Yields:
            Cursor: Database cursor for executing queries
        """
        connection = self.connection
        cursor = connection.cursor(cursor_class)
        try:
            yield cursor
        finally:
            cursor.close()
            # Don't release the connection here as it might be reused
            # The connection will be released when close_all() is called

    def connect(self) -> None:
        """Initialize the connection pool."""
        for _ in range(self.pool_size):
            connection = self._get_db_connection()
            self._connection_pool.append(connection)
        logger.info(f"Initialized connection pool with {self.pool_size} connections")

    def close_all(self) -> None:
        """Close all connections in the pool."""
        for conn in self._connection_pool:
            try:
                conn.close()
            except Exception as e:
                logger.warning(f"Error closing connection: {e}")
        self._connection_pool.clear()
        self._active_connections.clear()
        self._current_connection = None
        logger.info("All database connections closed")

    def _get_connection(self) -> Connection:
        """Get an available connection from the pool or create a new one."""
        # Clean up any stale connections
        self._cleanup_stale_connections()

        # Try to get a connection from the pool
        while self._connection_pool:
            connection = self._connection_pool.pop()
            if self._is_connection_valid(connection):
                self._active_connections.add(connection)
                return connection

        # If no connections available, create a new one
        connection = self._get_db_connection()
        self._active_connections.add(connection)
        return connection

    def _cleanup_stale_connections(self) -> None:
        """Remove stale connections from the pool."""
        now = datetime.now()
        if (now - self._last_connection_check) < timedelta(minutes=1):
            return

        self._last_connection_check = now
        valid_connections = []

        for conn in self._connection_pool:
            if self._is_connection_valid(conn):
                valid_connections.append(conn)
            else:
                with suppress(Exception):
                    conn.close()

        self._connection_pool = valid_connections
        logger.debug(f"Connection pool cleaned up, {len(valid_connections)} valid connections remaining")

    def _is_connection_valid(self, connection: Connection) -> bool:
        """Check if a connection is still valid."""
        try:
            connection.ping(reconnect=True)
            return True
        except Exception:
            return False

    def _get_db_connection(self) -> Connection:
        """Create a new database connection with retry logic."""
        RDS_HOST, RDS_USERNAME, RDS_PASSWORD, RDS_DB_NAME, RDS_PORT = self._parse_db_credentials()

        for attempt in range(self.max_retries):
            try:
                logger.info(f"Connecting to database {RDS_DB_NAME} on {RDS_HOST}:{RDS_PORT} as {RDS_USERNAME}")
                connection = pymysql.connect(
                    host=RDS_HOST,
                    user=RDS_USERNAME,
                    password=RDS_PASSWORD,
                    db=RDS_DB_NAME,
                    port=RDS_PORT,
                    connect_timeout=5,
                    cursorclass=DictCursor,
                )
                logger.info("Database connection established successfully.")
                return connection
            except pymysql.Error as e:
                if attempt == self.max_retries - 1:
                    logger.error(f"Failed to connect to database after {self.max_retries} attempts: {e}")
                    raise ConnectionError(f"Database connection failed: {e!s}") from e
                logger.warning(f"Connection attempt {attempt + 1} failed, retrying in {self.retry_delay}s: {e}")
                time.sleep(self.retry_delay * (attempt + 1))
                continue
        raise ConnectionError("Unexpected error: retry loop completed without return or exception")

    def _parse_db_credentials(self) -> tuple[str, str, str, str, int]:
        """Parse database credentials from secrets manager or environment variables."""
        # Use secrets_manager exclusively in runtime
        if self.secrets_manager:
            try:
                # From the rds-cluster secret manager
                RDS_USERNAME = str(self.secrets_manager.secrets["username"])
                RDS_PASSWORD = str(self.secrets_manager.secrets["password"])

                # From the lambda stage secret manager
                RDS_HOST = str(self.secrets_manager.secrets["RDS_HOST"])
                RDS_DB_NAME = str(self.secrets_manager.secrets["RDS_DB_NAME"])
                RDS_PORT = self.secrets_manager.secrets.get("RDS_PORT", 3306)
            except KeyError as e:
                logger.error(f"Could not find required secrets: {e}")
                raise ConnectionError(f"Missing required secret: {e!s}") from e
            try:
                RDS_PORT = int(RDS_PORT)
            except ValueError as e:
                logger.error(f"Could not cast RDS_PORT to int: {e}")
                raise ConnectionError(f"Invalid port number: {e!s}") from e
            return RDS_HOST, RDS_USERNAME, RDS_PASSWORD, RDS_DB_NAME, RDS_PORT

        # Parse and load .env when using .env in local testing
        elif self._dotenv_file is not None:
            load_dotenv(self._dotenv_file)
            try:
                RDS_USERNAME = os.environ["RDS_USERNAME"]
                RDS_PASSWORD = os.environ["RDS_PASSWORD"]
                RDS_HOST = os.environ["RDS_HOST"]
                RDS_DB_NAME = os.environ["RDS_DB_NAME"]
                RDS_PORT = os.getenv("RDS_PORT", "3306")
            except KeyError as e:
                logger.error(f"Could not find required environment variable: {e}")
                raise ConnectionError(f"Missing required environment variable: {e!s}") from e
            try:
                RDS_PORT = int(RDS_PORT)
            except ValueError as e:
                logger.error(f"Could not cast RDS_PORT to int: {e}")
                raise ConnectionError(f"Invalid port number: {e!s}") from e
            return RDS_HOST, RDS_USERNAME, RDS_PASSWORD, RDS_DB_NAME, RDS_PORT
        else:
            err_msg = "Provide a way to parse db credentials, either through secrets_manager or .env file"
            logger.error(err_msg)
            raise ConnectionError(err_msg)

    def release_connection(self, connection: Connection) -> None:
        """
        Release a connection back to the pool.

        Args:
            connection: The connection to release back to the pool
        """
        if connection in self._active_connections:
            self._active_connections.remove(connection)
            if self._is_connection_valid(connection):
                self._connection_pool.append(connection)
            else:
                try:
                    connection.close()
                except Exception as e:
                    logger.warning(f"Error closing invalid connection: {e}")
        else:
            logger.warning("Attempted to release a connection that is not in active_connections")

    @contextmanager
    def get_connection(self) -> Generator[Connection, None, None]:
        """
        Context manager for getting a connection from the pool.

        This method will automatically release the connection back to the pool
        when the context manager exits.

        Yields:
            Connection: A database connection from the pool
        """
        connection = self._get_connection()
        try:
            yield connection
        finally:
            self.release_connection(connection)
