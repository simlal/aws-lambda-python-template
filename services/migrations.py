from typing import Any, Dict, List, Optional

from pymysql.cursors import DictCursor

from services.db import MysqlDriver
from utils.logger import configure_logger

logger = configure_logger(__name__)


class MigrationRepository:
    """Repository to interact with database migration records."""

    def __init__(self, db_driver: MysqlDriver):
        self.db_driver = db_driver

    def get_latest_migrations(self, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Fetch the latest database migration records from the SequelizeMeta table.

        Args:
            limit: Maximum number of records to return

        Returns:
            List of migration records

        Raises:
            Exception: If database connection or query fails
        """
        try:
            logger.info(f"Fetching latest {limit} migrations from SequelizeMeta")
            with self.db_driver.transaction() as connection:
                with connection.cursor(DictCursor) as cursor:
                    # Using parameterization to avoid SQL injection, though not strictly needed here
                    query = "SELECT * FROM SequelizeMeta ORDER BY name DESC LIMIT %s"
                    cursor.execute(query, (limit,))
                    results = cursor.fetchall()
            return results
        except Exception as e:
            logger.error(f"Error fetching migrations: {e}")
            raise
