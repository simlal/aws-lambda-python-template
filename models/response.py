from enum import Enum
from http import HTTPStatus

from pydantic import BaseModel, Field


class ErrorType(Enum):
    INVALID_INPUT = HTTPStatus.BAD_REQUEST
    UNAUTHORIZED = HTTPStatus.UNAUTHORIZED
    RESOURCE_NOT_FOUND = HTTPStatus.NOT_FOUND
    VALIDATION_ERROR = HTTPStatus.UNPROCESSABLE_ENTITY
    TIMEOUT_ERROR = HTTPStatus.GATEWAY_TIMEOUT
    EXTERNAL_API_ERROR = HTTPStatus.BAD_GATEWAY
    DATABASE_ERROR = HTTPStatus.INTERNAL_SERVER_ERROR
    CONFIG_ERROR = HTTPStatus.INTERNAL_SERVER_ERROR
    CREDENTIALS_ERROR = HTTPStatus.INTERNAL_SERVER_ERROR
    INTERNAL_ERROR = HTTPStatus.INTERNAL_SERVER_ERROR
    UNKNOWN_ERROR = HTTPStatus.INTERNAL_SERVER_ERROR
    EVENT_PARSING_ERROR = HTTPStatus.BAD_REQUEST
    DATETIME_PROCESSING_ERROR = HTTPStatus.BAD_REQUEST

    @property
    def code(self) -> int:
        return self.value.value

    @property
    def phrase(self) -> str:
        return self.value.phrase


class ErrorResponse(BaseModel):
    error_code: int = Field(..., description="The HTTP status code representing the error")
    error_type: str = Field(..., description="A string representing the type of error")
    message: str = Field(..., description="A human-readable message describing the error")


class NasaApiResponse(BaseModel):
    data: dict = Field(..., description="The data returned from the NASA API")
    status: str = Field(..., description="The status of the API response")
    message: str = Field(..., description="A message providing additional context about the response")
