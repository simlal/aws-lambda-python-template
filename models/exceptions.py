class LambdaConfigError(Exception):
    """Exception raised for configuration errors in the Lambda function."""

    pass


class CredentialsSetupError(Exception):
    """Exception raised for errors in setting up credentials."""

    pass


class DbRelatedError(Exception):
    """Exception raised for database-related errors."""

    pass


class EventParsingError(Exception):
    """Exception raised for errors in parsing the event object."""

    pass


class LambdaLogicError(Exception):
    """Exception raised for errors in the Lambda function's business logic."""

    pass


class LambdaValidationError(Exception):
    """Exception raised for input validation errors."""

    pass


class ExternalApiError(Exception):
    """Exception raised for errors related to external API calls."""

    pass
