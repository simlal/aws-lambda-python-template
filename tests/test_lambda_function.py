import json
import unittest
from datetime import date, datetime
from unittest.mock import MagicMock, patch

from pydantic import ValidationError
from requests.exceptions import RequestException
from requests.models import HTTPError

from lambda_function import DateTimeEncoder, LambdaManager, LambdaResponseFormatter, lambda_handler
from models.exceptions import (
    CredentialsSetupError,
    DbRelatedError,
    EventParsingError,
    ExternalApiError,
    LambdaValidationError,
)
from models.response import ErrorType


class TestDateTimeEncoder(unittest.TestCase):
    """Test the custom DateTimeEncoder for JSON serialization."""

    def test_encode_datetime(self):
        """Test encoding datetime objects."""
        dt = datetime(2023, 1, 15, 10, 30, 45)
        result = json.dumps({"timestamp": dt}, cls=DateTimeEncoder)
        self.assertIn("2023-01-15T10:30:45", result)

    def test_encode_date(self):
        """Test encoding date objects."""
        d = date(2023, 1, 15)
        result = json.dumps({"date": d}, cls=DateTimeEncoder)
        self.assertIn("2023-01-15", result)

    def test_encode_regular_types(self):
        """Test that regular types are encoded normally."""
        data = {"string": "test", "number": 42, "boolean": True, "null": None}
        result = json.dumps(data, cls=DateTimeEncoder)
        parsed = json.loads(result)
        self.assertEqual(parsed, data)

    def test_encode_mixed_types(self):
        """Test encoding mixed data with datetime and regular types."""
        data = {"timestamp": datetime(2023, 1, 1, 12, 0), "count": 10, "name": "test"}
        result = json.dumps(data, cls=DateTimeEncoder)
        parsed = json.loads(result)
        self.assertEqual(parsed["count"], 10)
        self.assertEqual(parsed["name"], "test")
        self.assertIn("2023-01-01", parsed["timestamp"])


class TestLambdaResponseFormatter(unittest.TestCase):
    """Test the LambdaResponseFormatter utility class."""

    def test_success_response(self):
        """Test creating a success response."""
        data = {"message": "Success", "count": 5}
        request_id = "test-123"

        response = LambdaResponseFormatter.success(data, request_id)

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(response["headers"]["X-Request-ID"], request_id)
        self.assertEqual(response["headers"]["Content-Type"], "application/json")

        body = json.loads(response["body"])
        self.assertTrue(body["success"])
        self.assertEqual(body["requestId"], request_id)
        self.assertEqual(body["data"], data)
        self.assertIn("timestamp", body)

    def test_success_response_custom_status_code(self):
        """Test creating a success response with custom status code."""
        response = LambdaResponseFormatter.success({"data": "test"}, "req-1", status_code=201)

        self.assertEqual(response["statusCode"], 201)

    def test_error_response_default(self):
        """Test creating an error response with defaults."""
        message = "Something went wrong"
        request_id = "test-456"

        response = LambdaResponseFormatter.error(message, request_id=request_id)

        self.assertEqual(response["statusCode"], 500)
        self.assertEqual(response["headers"]["X-Request-ID"], request_id)

        body = json.loads(response["body"])
        self.assertFalse(body["success"])
        self.assertEqual(body["error"]["message"], message)
        self.assertEqual(body["error"]["type"], ErrorType.INTERNAL_ERROR.name)

    def test_error_response_with_type(self):
        """Test creating an error response with specific error type."""
        response = LambdaResponseFormatter.error("Unauthorized", ErrorType.UNAUTHORIZED, request_id="req-1")

        self.assertEqual(response["statusCode"], 401)
        body = json.loads(response["body"])
        self.assertEqual(body["error"]["type"], "UNAUTHORIZED")

    def test_error_response_with_details(self):
        """Test creating an error response with additional details."""
        details = {"field": "email", "reason": "invalid format"}
        response = LambdaResponseFormatter.error("Validation error", details=details, request_id="req-1")

        body = json.loads(response["body"])
        self.assertEqual(body["error"]["details"], details)

    def test_error_response_without_request_id(self):
        """Test error response uses 'unknown' when request_id not provided."""
        response = LambdaResponseFormatter.error("Error message")

        self.assertEqual(response["headers"]["X-Request-ID"], "unknown")
        body = json.loads(response["body"])
        self.assertEqual(body["requestId"], "unknown")

    @patch("lambda_function.settings")
    def test_error_response_includes_stacktrace_in_debug(self, mock_settings):
        """Test that stacktrace is included when log level is DEBUG."""
        from datetime import timezone

        mock_settings.lambda_log_level = "DEBUG"
        mock_settings.tz = timezone.utc

        response = LambdaResponseFormatter.error("Debug error", request_id="req-1")

        body = json.loads(response["body"])
        self.assertIn("stacktrace", body["error"])

    @patch("lambda_function.settings")
    def test_error_response_no_stacktrace_in_info(self, mock_settings):
        """Test that stacktrace is not included when log level is not DEBUG."""
        from datetime import timezone

        mock_settings.lambda_log_level = "INFO"
        mock_settings.tz = timezone.utc

        response = LambdaResponseFormatter.error("Info error", request_id="req-1")

        body = json.loads(response["body"])
        self.assertNotIn("stacktrace", body["error"])


class TestLambdaManager(unittest.TestCase):
    """Test the LambdaManager orchestrator class."""

    def setUp(self):
        self.mock_context = MagicMock()
        self.mock_context.aws_request_id = "test-request-id"
        self.event = {"headers": {"x-api-key": "test-key"}, "queryStringParameters": {"someDate": "2023-01-01"}}

    def test_lambda_manager_init(self):
        """Test LambdaManager initialization."""
        manager = LambdaManager(self.event, self.mock_context)
        self.assertEqual(manager.request_id, "test-request-id")
        self.assertIsNone(manager.db_driver)
        self.assertIsNone(manager.secrets_manager)
        self.assertEqual(manager.event, self.event)
        self.assertEqual(manager.context, self.mock_context)

    def test_lambda_manager_init_without_request_id(self):
        """Test LambdaManager handles missing request_id."""
        context_without_id = MagicMock(spec=[])
        manager = LambdaManager(self.event, context_without_id)
        self.assertEqual(manager.request_id, "unknown")

    @patch("lambda_function.SecretsManagerWrapper")
    @patch("lambda_function.NasaService")
    @patch("lambda_function.MysqlDriver")
    @patch("lambda_function.MigrationRepository")
    def test_lambda_handler_success(self, mock_repo, mock_db, mock_nasa, mock_secrets):
        """Test successful Lambda execution."""
        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {
            "LOGISTICS_API_GATEWAY_KEY": "test-key",
            "NASA_API_KEY": "nasa-key",
            "LAMBDA_LOG_LEVEL": "INFO",
        }

        mock_nasa_inst = mock_nasa.return_value
        mock_nasa_inst.get_astronomy_picture_of_the_day.return_value = {"url": "http://example.com"}

        mock_repo_inst = mock_repo.return_value
        mock_repo_inst.get_latest_migrations.return_value = [{"name": "001_init"}]

        response = lambda_handler(self.event, self.mock_context)

        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertTrue(body["success"])
        self.assertIn("data", body)

    @patch("lambda_function.SecretsManagerWrapper")
    def test_lambda_handler_secrets_manager_failure(self, mock_secrets):
        """Test Lambda handles SecretsManager initialization failure."""
        mock_secrets.side_effect = Exception("Failed to connect to Secrets Manager")

        response = lambda_handler(self.event, self.mock_context)

        self.assertEqual(response["statusCode"], 500)
        body = json.loads(response["body"])
        self.assertFalse(body["success"])
        self.assertIn("Failed to initialize Secrets Manager", body["error"]["message"])

    @patch("lambda_function.SecretsManagerWrapper")
    def test_lambda_handler_event_parsing_error(self, mock_secrets):
        """Test Lambda handles event parsing errors."""
        from datetime import timezone

        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {"LAMBDA_LOG_LEVEL": "INFO"}

        invalid_event = {"invalid": "structure"}

        with patch("lambda_function.settings") as mock_settings:
            mock_settings.tz = timezone.utc
            with patch("lambda_function.ApiGatewayEvent.from_event") as mock_from_event:
                mock_from_event.side_effect = Exception("Invalid event")
                response = lambda_handler(invalid_event, self.mock_context)

        self.assertEqual(response["statusCode"], 400)
        body = json.loads(response["body"])
        # EVENT_PARSING_ERROR and INVALID_INPUT are both BAD_REQUEST, so Python enums alias them
        self.assertEqual(body["error"]["type"], "INVALID_INPUT")

    @patch("lambda_function.SecretsManagerWrapper")
    def test_lambda_handler_invalid_api_key(self, mock_secrets):
        """Test Lambda rejects invalid API keys."""
        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {"LOGISTICS_API_GATEWAY_KEY": "correct-key", "LAMBDA_LOG_LEVEL": "INFO"}

        wrong_key_event = {"headers": {"x-api-key": "wrong-key"}, "queryStringParameters": {}}

        response = lambda_handler(wrong_key_event, self.mock_context)

        self.assertEqual(response["statusCode"], 401)
        body = json.loads(response["body"])
        self.assertEqual(body["error"]["type"], "UNAUTHORIZED")
        self.assertIn("Invalid API Key", body["error"]["message"])

    @patch("lambda_function.SecretsManagerWrapper")
    def test_lambda_handler_missing_api_key(self, mock_secrets):
        """Test Lambda handles missing API key in secrets."""
        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {"LAMBDA_LOG_LEVEL": "INFO"}

        response = lambda_handler(self.event, self.mock_context)

        self.assertEqual(response["statusCode"], 500)
        body = json.loads(response["body"])
        self.assertIn("API Gateway key not found", body["error"]["message"])

    @patch("lambda_function.SecretsManagerWrapper")
    @patch("lambda_function.NasaService")
    def test_lambda_handler_nasa_api_error(self, mock_nasa, mock_secrets):
        """Test Lambda handles NASA API errors."""
        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {
            "LOGISTICS_API_GATEWAY_KEY": "test-key",
            "NASA_API_KEY": "nasa-key",
            "LAMBDA_LOG_LEVEL": "INFO",
        }

        mock_nasa_inst = mock_nasa.return_value
        mock_nasa_inst.get_astronomy_picture_of_the_day.side_effect = HTTPError("API Error")

        response = lambda_handler(self.event, self.mock_context)

        self.assertEqual(response["statusCode"], 502)
        body = json.loads(response["body"])
        self.assertEqual(body["error"]["type"], "EXTERNAL_API_ERROR")

    @patch("lambda_function.SecretsManagerWrapper")
    @patch("lambda_function.NasaService")
    @patch("lambda_function.MysqlDriver")
    @patch("lambda_function.MigrationRepository")
    def test_lambda_handler_database_error(self, mock_repo, mock_db, mock_nasa, mock_secrets):
        """Test Lambda handles database errors."""
        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {
            "LOGISTICS_API_GATEWAY_KEY": "test-key",
            "NASA_API_KEY": "nasa-key",
            "LAMBDA_LOG_LEVEL": "INFO",
        }

        mock_nasa_inst = mock_nasa.return_value
        mock_nasa_inst.get_astronomy_picture_of_the_day.return_value = {"url": "test"}

        mock_repo_inst = mock_repo.return_value
        mock_repo_inst.get_latest_migrations.side_effect = Exception("Database connection failed")

        response = lambda_handler(self.event, self.mock_context)

        self.assertEqual(response["statusCode"], 500)
        body = json.loads(response["body"])
        self.assertEqual(body["error"]["type"], "DATABASE_ERROR")

    @patch("lambda_function.SecretsManagerWrapper")
    @patch("lambda_function.NasaService")
    @patch("lambda_function.MysqlDriver")
    @patch("lambda_function.MigrationRepository")
    @patch("lambda_function.settings")
    def test_lambda_handler_cleanup_on_success(self, mock_settings, mock_repo, mock_db, mock_nasa, mock_secrets):
        """Test Lambda cleans up database connections on success."""
        from datetime import timezone

        mock_settings.use_local_db = False
        mock_settings.tz = timezone.utc

        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {
            "LOGISTICS_API_GATEWAY_KEY": "test-key",
            "NASA_API_KEY": "nasa-key",
            "LAMBDA_LOG_LEVEL": "INFO",
        }

        mock_nasa_inst = mock_nasa.return_value
        mock_nasa_inst.get_astronomy_picture_of_the_day.return_value = {"url": "test"}

        mock_db_inst = mock_db.return_value
        mock_repo_inst = mock_repo.return_value
        mock_repo_inst.get_latest_migrations.return_value = []

        response = lambda_handler(self.event, self.mock_context)

        self.assertEqual(response["statusCode"], 200)
        mock_db_inst.close_all.assert_called_once()

    @patch("lambda_function.SecretsManagerWrapper")
    @patch("lambda_function.NasaService")
    def test_lambda_handler_cleanup_on_error(self, mock_nasa, mock_secrets):
        """Test Lambda attempts cleanup even when errors occur."""
        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {
            "LOGISTICS_API_GATEWAY_KEY": "test-key",
            "NASA_API_KEY": "nasa-key",
            "LAMBDA_LOG_LEVEL": "INFO",
        }

        mock_nasa_inst = mock_nasa.return_value
        mock_nasa_inst.get_astronomy_picture_of_the_day.side_effect = HTTPError("Error")

        mock_db_driver = MagicMock()
        manager = LambdaManager(self.event, self.mock_context)
        manager.db_driver = mock_db_driver

        with patch.object(manager, "_init_secrets_manager", return_value=mock_secrets_inst):
            with patch.object(manager, "_parse_and_validate_event"):
                with patch.object(manager, "_validate_api_key"):
                    with patch.object(manager, "_fetch_nasa_data", side_effect=ExternalApiError("API Error")):
                        response = manager.execute()

        self.assertEqual(response["statusCode"], 502)
        mock_db_driver.close_all.assert_called_once()

    @patch("lambda_function.SecretsManagerWrapper")
    def test_lambda_handler_unhandled_exception(self, mock_secrets):
        """Test Lambda handles unexpected exceptions."""
        from datetime import timezone

        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {"LAMBDA_LOG_LEVEL": "INFO"}

        # Raise an exception after parsing but during API key validation to bypass EventParsingError
        with patch("lambda_function.settings") as mock_settings:
            mock_settings.tz = timezone.utc
            # Mock a method that doesn't wrap exceptions in known error types
            with patch.object(LambdaManager, "_configure_logging_from_secrets") as mock_config:
                mock_config.side_effect = RuntimeError("Unexpected error")
                response = lambda_handler(self.event, self.mock_context)

        self.assertEqual(response["statusCode"], 500)
        body = json.loads(response["body"])
        # INTERNAL_ERROR and DATABASE_ERROR are both INTERNAL_SERVER_ERROR (500), so Python enums alias them
        # DATABASE_ERROR is the canonical name since it appears first in the enum definition
        self.assertEqual(body["error"]["type"], "DATABASE_ERROR")
        self.assertEqual(body["error"]["message"], "Internal Server Error")

    @patch("lambda_function.SecretsManagerWrapper")
    @patch("lambda_function.NasaService")
    def test_lambda_handler_nasa_validation_error(self, mock_nasa, mock_secrets):
        """Test Lambda handles Pydantic validation errors from NASA response."""
        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {
            "LOGISTICS_API_GATEWAY_KEY": "test-key",
            "NASA_API_KEY": "nasa-key",
            "LAMBDA_LOG_LEVEL": "INFO",
        }

        mock_nasa_inst = mock_nasa.return_value
        mock_nasa_inst.get_astronomy_picture_of_the_day.return_value = {"invalid": "data"}

        with patch("lambda_function.NasaApiResponse") as mock_response:
            mock_response.side_effect = ValidationError.from_exception_data("test", [])
            response = lambda_handler(self.event, self.mock_context)

        self.assertEqual(response["statusCode"], 502)

    def test_lambda_manager_context_without_aws_request_id_attribute(self):
        """Test handling context object without aws_request_id."""
        minimal_context = object()
        manager = LambdaManager(self.event, minimal_context)
        self.assertEqual(manager.request_id, "unknown")

    @patch("lambda_function.SecretsManagerWrapper")
    @patch("lambda_function.NasaService")
    @patch("lambda_function.MysqlDriver")
    @patch("lambda_function.MigrationRepository")
    def test_lambda_handler_no_query_params(self, mock_repo, mock_db, mock_nasa, mock_secrets):
        """Test Lambda handles events without query parameters."""
        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {
            "LOGISTICS_API_GATEWAY_KEY": "test-key",
            "NASA_API_KEY": "nasa-key",
            "LAMBDA_LOG_LEVEL": "INFO",
        }

        mock_nasa_inst = mock_nasa.return_value
        mock_nasa_inst.get_astronomy_picture_of_the_day.return_value = {"url": "test"}

        mock_repo_inst = mock_repo.return_value
        mock_repo_inst.get_latest_migrations.return_value = []

        event_no_params = {"headers": {"x-api-key": "test-key"}, "queryStringParameters": None}

        response = lambda_handler(event_no_params, self.mock_context)

        self.assertEqual(response["statusCode"], 200)

    @patch("lambda_function.SecretsManagerWrapper")
    def test_cleanup_error_is_logged_not_raised(self, mock_secrets):
        """Test that errors during cleanup are logged but don't fail the lambda."""
        mock_secrets_inst = mock_secrets.return_value
        mock_secrets_inst.secrets = {"LAMBDA_LOG_LEVEL": "INFO"}

        manager = LambdaManager(self.event, self.mock_context)
        mock_db_driver = MagicMock()
        mock_db_driver.close_all.side_effect = Exception("Cleanup failed")
        manager.db_driver = mock_db_driver

        with patch.object(manager, "_init_secrets_manager", return_value=mock_secrets_inst):
            with patch.object(manager, "_parse_and_validate_event", side_effect=EventParsingError("Parse error")):
                with patch("lambda_function.logger") as mock_logger:
                    response = manager.execute()

        # Lambda should still return error response, cleanup error only logged
        self.assertEqual(response["statusCode"], 400)
        mock_logger.error.assert_any_call("Error closing DB connections: Cleanup failed")


if __name__ == "__main__":
    unittest.main()