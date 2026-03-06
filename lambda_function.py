import json
import logging
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Optional

from pydantic import ValidationError
from requests.exceptions import RequestException
from requests.models import HTTPError

from models.event import ApiGatewayEvent
from models.exceptions import (
    CredentialsSetupError,
    DbRelatedError,
    EventParsingError,
    ExternalApiError,
    LambdaValidationError,
)
from models.response import ErrorType, NasaApiResponse
from services.aws import SecretsManagerWrapper
from services.db import MysqlDriver
from services.migrations import MigrationRepository
from services.nasa import NasaService
from utils.config import settings
from utils.logger import configure_logger

logger = configure_logger(Path(__file__).stem)


class DateTimeEncoder(json.JSONEncoder):
    """Custom JSON encoder to handle date and datetime objects."""

    def default(self, o):
        if isinstance(o, (datetime, date)):
            return o.isoformat()
        return super().default(o)


class LambdaResponseFormatter:
    """Utility class to format Lambda responses consistently."""

    @staticmethod
    def success(data: Dict[str, Any], request_id: str, status_code: int = 200) -> Dict[str, Any]:
        response_body = {
            "timestamp": datetime.now(settings.tz).isoformat(),
            "requestId": request_id,
            "success": True,
            "data": data,
        }
        return {
            "statusCode": status_code,
            "headers": {
                "Content-Type": "application/json",
                "X-Request-ID": request_id,
            },
            "body": json.dumps(response_body, cls=DateTimeEncoder),
        }

    @staticmethod
    def error(
        message: str,
        error_type: ErrorType = ErrorType.INTERNAL_ERROR,
        details: Optional[Dict[str, Any]] = None,
        request_id: str = "unknown",
    ) -> Dict[str, Any]:
        error_body = {
            "success": False,
            "timestamp": datetime.now(settings.tz).isoformat(),
            "requestId": request_id,
            "error": {
                "type": error_type.name,
                "message": message,
                "code": error_type.code,
            },
        }
        if details:
            error_body["error"]["details"] = details

        if settings.lambda_log_level == "DEBUG":
            error_body["error"]["stacktrace"] = traceback.format_exc()

        logger.error(f"Error {error_type.name}: {message} (Request ID: {request_id})")

        return {
            "statusCode": error_type.code,
            "headers": {
                "Content-Type": "application/json",
                "X-Request-ID": request_id,
            },
            "body": json.dumps(error_body, cls=DateTimeEncoder),
        }


class LambdaManager:
    """Main orchestrator for the Lambda function logic."""

    def __init__(self, event: Dict[str, Any], context: Any):
        self.event = event
        self.context = context
        self.request_id = getattr(context, "aws_request_id", "unknown")
        self.secrets_manager = None
        self.db_driver = None

    def execute(self) -> Dict[str, Any]:
        """Execute the main Lambda logic and return the formatted response."""
        try:
            logger.info(f"Starting execution for request: {self.request_id}")

            # 1. Initialization & Secrets
            self.secrets_manager = self._init_secrets_manager()
            self._configure_logging_from_secrets()

            # 2. Validation
            event_data = self._parse_and_validate_event()
            self._validate_api_key()

            # 3. Data Retrieval (NASA API)
            nasa_data = self._fetch_nasa_data(event_data)

            # 4. Database Operations
            migrations = self._fetch_db_migrations()

            # 5. Success Response
            return LambdaResponseFormatter.success(
                data={
                    "message": "Lambda execution successful",
                    "latest_migrations": migrations,
                    "nasa_apod": nasa_data,
                },
                request_id=self.request_id,
            )

        except EventParsingError as e:
            return LambdaResponseFormatter.error(str(e), ErrorType.EVENT_PARSING_ERROR, request_id=self.request_id)
        except LambdaValidationError as e:
            return LambdaResponseFormatter.error(str(e), ErrorType.UNAUTHORIZED, request_id=self.request_id)
        except CredentialsSetupError as e:
            return LambdaResponseFormatter.error(str(e), ErrorType.CREDENTIALS_ERROR, request_id=self.request_id)
        except DbRelatedError as e:
            return LambdaResponseFormatter.error(str(e), ErrorType.DATABASE_ERROR, request_id=self.request_id)
        except ExternalApiError as e:
            return LambdaResponseFormatter.error(str(e), ErrorType.EXTERNAL_API_ERROR, request_id=self.request_id)
        except Exception as e:
            logger.exception(f"Unhandled exception: {e}")
            return LambdaResponseFormatter.error("Internal Server Error", ErrorType.INTERNAL_ERROR, request_id=self.request_id)
        finally:
            self._cleanup()

    def _init_secrets_manager(self) -> SecretsManagerWrapper:
        try:
            return SecretsManagerWrapper()
        except Exception as e:
            raise CredentialsSetupError(f"Failed to initialize Secrets Manager: {e}") from e

    def _configure_logging_from_secrets(self):
        log_level_name = self.secrets_manager.secrets.get("LAMBDA_LOG_LEVEL", settings.lambda_log_level)
        level = getattr(logging, log_level_name.upper(), logging.INFO)
        logger.setLevel(level)
        for handler in logger.handlers:
            handler.setLevel(level)

    def _parse_and_validate_event(self) -> ApiGatewayEvent:
        try:
            return ApiGatewayEvent.from_event(self.event)
        except Exception as e:
            raise EventParsingError(f"Invalid event data: {e}") from e

    def _validate_api_key(self):
        # SECURE: We no longer return the expected key in the error response
        expected_key = self.secrets_manager.secrets.get("LOGISTICS_API_GATEWAY_KEY")
        received_key = self.event.get("headers", {}).get("x-api-key")

        if not expected_key:
            raise CredentialsSetupError("API Gateway key not found in secrets")

        if expected_key != received_key:
            # TODO: Consider logging the masked received key for debugging
            raise LambdaValidationError("Unauthorized: Invalid API Key")

    def _fetch_nasa_data(self, event_data: ApiGatewayEvent) -> Dict[str, Any]:
        nasa_service = NasaService()
        api_key = self.secrets_manager.secrets.get("NASA_API_KEY", "DEMO_KEY")
        apod_date = event_data.query_string_parameters.get("someDate")

        try:
            raw_data = nasa_service.get_astronomy_picture_of_the_day(api_key, apod_date)
            # Validate with Pydantic model
            validated_response = NasaApiResponse(
                data=raw_data,
                status="success",
                message="Fetched from NASA successfully",
            )
            return validated_response.model_dump()
        except (HTTPError, RequestException, ValidationError) as e:
            raise ExternalApiError(f"NASA API error: {e}") from e

    def _fetch_db_migrations(self) -> list:
        try:
            self.db_driver = (
                MysqlDriver(dotenv_file=Path(".env"))
                if settings.use_local_db
                else MysqlDriver(secrets_manager=self.secrets_manager)
            )
            repo = MigrationRepository(self.db_driver)
            return repo.get_latest_migrations(limit=5)
        except Exception as e:
            raise DbRelatedError(f"Database error: {e}") from e

    def _cleanup(self):
        if self.db_driver:
            try:
                self.db_driver.close_all()
            except Exception as e:
                logger.error(f"Error closing DB connections: {e}")


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Entry point for the Lambda function."""
    manager = LambdaManager(event, context)
    return manager.execute()
