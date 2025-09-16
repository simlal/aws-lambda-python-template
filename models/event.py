from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class ApiGatewayEvent(BaseModel):
    path_parameters: Dict[str, Any] = Field(default_factory=dict, alias="pathParameters")
    query_string_parameters: Dict[str, Any] = Field(default_factory=dict, alias="queryStringParameters")
    body: Optional[Dict[str, Any]] = None

    @classmethod
    def from_event(cls, event: dict) -> "ApiGatewayEvent":
        return cls(
            path_parameters=event.get("pathParameters"),
            query_string_parameters=event.get("queryStringParameters"),
            body=event.get("body"),
        )
