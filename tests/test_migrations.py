import unittest
from unittest.mock import MagicMock, patch

from services.migrations import MigrationRepository


class TestMigrationRepository(unittest.TestCase):
    """Test the MigrationRepository class for database migration operations."""

    def setUp(self):
        """Set up test fixtures."""
        self.mock_db_driver = MagicMock()
        self.repository = MigrationRepository(self.mock_db_driver)

    def test_init(self):
        """Test MigrationRepository initialization."""
        self.assertEqual(self.repository.db_driver, self.mock_db_driver)

    def test_get_latest_migrations_default_limit(self):
        """Test fetching latest migrations with default limit."""
        expected_migrations = [
            {"name": "005_add_indexes.js"},
            {"name": "004_add_column.js"},
            {"name": "003_update_schema.js"},
            {"name": "002_seed_data.js"},
            {"name": "001_initial_migration.js"},
        ]

        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = expected_migrations
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        result = self.repository.get_latest_migrations()

        self.assertEqual(result, expected_migrations)
        mock_cursor.execute.assert_called_once_with("SELECT * FROM SequelizeMeta ORDER BY name DESC LIMIT %s", (5,))

    def test_get_latest_migrations_custom_limit(self):
        """Test fetching latest migrations with custom limit."""
        expected_migrations = [
            {"name": "003_update_schema.js"},
            {"name": "002_seed_data.js"},
            {"name": "001_initial_migration.js"},
        ]

        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = expected_migrations
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        result = self.repository.get_latest_migrations(limit=3)

        self.assertEqual(result, expected_migrations)
        mock_cursor.execute.assert_called_once_with("SELECT * FROM SequelizeMeta ORDER BY name DESC LIMIT %s", (3,))

    def test_get_latest_migrations_limit_one(self):
        """Test fetching a single migration."""
        expected_migrations = [{"name": "005_add_indexes.js"}]

        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = expected_migrations
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        result = self.repository.get_latest_migrations(limit=1)

        self.assertEqual(result, expected_migrations)
        self.assertEqual(len(result), 1)

    def test_get_latest_migrations_empty_result(self):
        """Test handling empty migration table."""
        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        result = self.repository.get_latest_migrations()

        self.assertEqual(result, [])

    def test_get_latest_migrations_large_limit(self):
        """Test fetching migrations with a very large limit."""
        expected_migrations = [
            {"name": "002_migration.js"},
            {"name": "001_migration.js"},
        ]

        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = expected_migrations
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        result = self.repository.get_latest_migrations(limit=1000)

        self.assertEqual(result, expected_migrations)
        self.assertEqual(len(result), 2)  # Only 2 exist even though we requested 1000

    def test_get_latest_migrations_uses_dict_cursor(self):
        """Test that the method uses DictCursor for results."""
        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        self.repository.get_latest_migrations()

        # Verify cursor was called with DictCursor
        from pymysql.cursors import DictCursor

        mock_connection.cursor.assert_called_once_with(DictCursor)

    def test_get_latest_migrations_sql_injection_prevention(self):
        """Test that parameterized queries prevent SQL injection."""
        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        # Try with a malicious limit
        self.repository.get_latest_migrations(limit=5)

        # Verify parameterized query is used
        call_args = mock_cursor.execute.call_args
        self.assertIn("%s", call_args[0][0])  # Query has placeholder
        self.assertEqual(call_args[0][1], (5,))  # Parameters passed separately

    def test_get_latest_migrations_database_error(self):
        """Test handling database connection errors."""
        self.mock_db_driver.transaction.side_effect = Exception("Database connection failed")

        with self.assertRaises(Exception) as context:
            self.repository.get_latest_migrations()

        self.assertIn("Database connection failed", str(context.exception))

    def test_get_latest_migrations_query_error(self):
        """Test handling query execution errors."""
        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.execute.side_effect = Exception("Query execution failed")
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        with self.assertRaises(Exception) as context:
            self.repository.get_latest_migrations()

        self.assertIn("Query execution failed", str(context.exception))

    def test_get_latest_migrations_cursor_error(self):
        """Test handling cursor creation errors."""
        mock_connection = MagicMock()
        mock_connection.cursor.side_effect = Exception("Cursor creation failed")
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        with self.assertRaises(Exception):
            self.repository.get_latest_migrations()

    @patch("services.migrations.logger")
    def test_get_latest_migrations_logs_info(self, mock_logger):
        """Test that the method logs info messages."""
        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        self.repository.get_latest_migrations(limit=10)

        mock_logger.info.assert_called_once_with("Fetching latest 10 migrations from SequelizeMeta")

    @patch("services.migrations.logger")
    def test_get_latest_migrations_logs_error(self, mock_logger):
        """Test that the method logs errors when exceptions occur."""
        self.mock_db_driver.transaction.side_effect = Exception("Database error")

        with self.assertRaises(Exception):
            self.repository.get_latest_migrations()

        mock_logger.error.assert_called_once()
        self.assertIn("Error fetching migrations", mock_logger.error.call_args[0][0])

    def test_get_latest_migrations_complex_records(self):
        """Test handling complex migration records with additional fields."""
        expected_migrations = [
            {
                "name": "003_migration.js",
                "createdAt": "2023-01-15 10:30:00",
                "updatedAt": "2023-01-15 10:30:00",
                "extra_field": "some_value",
            },
            {
                "name": "002_migration.js",
                "createdAt": "2023-01-10 09:15:00",
                "updatedAt": "2023-01-10 09:15:00",
            },
        ]

        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = expected_migrations
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        result = self.repository.get_latest_migrations()

        self.assertEqual(result, expected_migrations)
        self.assertIn("createdAt", result[0])
        self.assertIn("extra_field", result[0])

    def test_get_latest_migrations_zero_limit(self):
        """Test fetching migrations with zero limit (edge case)."""
        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor
        self.mock_db_driver.transaction.return_value.__enter__.return_value = mock_connection

        result = self.repository.get_latest_migrations(limit=0)

        self.assertEqual(result, [])
        mock_cursor.execute.assert_called_once_with("SELECT * FROM SequelizeMeta ORDER BY name DESC LIMIT %s", (0,))

    def test_get_latest_migrations_transaction_rollback(self):
        """Test that transaction context manager is properly used."""
        mock_connection = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_connection.cursor.return_value.__enter__.return_value = mock_cursor

        # Setup the transaction context manager
        transaction_context = MagicMock()
        transaction_context.__enter__.return_value = mock_connection
        transaction_context.__exit__.return_value = None
        self.mock_db_driver.transaction.return_value = transaction_context

        self.repository.get_latest_migrations()

        # Verify transaction was entered and exited
        transaction_context.__enter__.assert_called_once()
        transaction_context.__exit__.assert_called_once()


if __name__ == "__main__":
    unittest.main()