import os
import sys
from datetime import timezone, tzinfo

from pydantic import Field
from pydantic_settings import BaseSettings

# Check if running in a test environment
is_testing = os.environ.get("TESTING", "0") == "1" or "pytest" in sys.modules


class Settings(BaseSettings):
    # Local container based testing
    use_local_db: bool = Field(default=False, description="Use local database instead of RDS")

    # Lambda-related settings
    lambda_log_level: str = Field(default="DEBUG", description="Log level for AWS Lambda functions")
    tz: tzinfo = timezone.utc


# Create settings instance based on environment
settings = Settings(use_local_db=True) if is_testing else Settings()
