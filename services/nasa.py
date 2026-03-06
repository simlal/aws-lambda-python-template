from datetime import date
from typing import Any, Dict, Optional

from requests.exceptions import RequestException
from requests.models import HTTPError

from models.response import NasaApiResponse
from services.rest_api import ExternalApiService
from utils.logger import configure_logger

logger = configure_logger(__name__)


class NasaService:
    """Service to interact with NASA APIs."""

    def __init__(self, api_service: Optional[ExternalApiService] = None):
        self.api_service = api_service or ExternalApiService()
        self.base_url = "https://api.nasa.gov/planetary/apod"

    def get_astronomy_picture_of_the_day(self, api_key: str, apod_date: Optional[str] = None) -> Dict[str, Any]:
        """
        Fetch the Astronomy Picture of the Day (APOD) from NASA.

        Args:
            api_key: NASA API key
            apod_date: Date in YYYY-MM-DD format (default is today)

        Returns:
            Dict containing APOD data

        Raises:
            HTTPError: If the API request fails
            RequestException: For other request-related errors
        """
        if not apod_date:
            apod_date = date.today().isoformat()

        params = {"api_key": api_key, "date": apod_date}

        try:
            logger.info(f"Fetching NASA APOD for date: {apod_date}")
            response_data = self.api_service.fetch(url=self.base_url, params=params)
            return response_data
        except (HTTPError, RequestException) as e:
            logger.error(f"Failed to fetch data from NASA APOD API: {e}")
            raise
