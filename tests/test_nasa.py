import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from requests.exceptions import RequestException
from requests.models import HTTPError

from services.nasa import NasaService


class TestNasaService(unittest.TestCase):
    """Test the NasaService class for fetching NASA APOD data."""

    def setUp(self):
        """Set up test fixtures."""
        self.mock_api_service = MagicMock()
        self.nasa_service = NasaService(api_service=self.mock_api_service)
        self.test_api_key = "test_api_key"

    def test_init_default_api_service(self):
        """Test NasaService initialization with default api_service."""
        service = NasaService()
        self.assertIsNotNone(service.api_service)
        self.assertEqual(service.base_url, "https://api.nasa.gov/planetary/apod")

    def test_init_custom_api_service(self):
        """Test NasaService initialization with custom api_service."""
        custom_service = MagicMock()
        service = NasaService(api_service=custom_service)
        self.assertEqual(service.api_service, custom_service)

    def test_get_apod_with_specific_date(self):
        """Test fetching APOD with a specific date."""
        test_date = "2023-01-15"
        expected_response = {
            "title": "Test Image",
            "url": "https://example.com/image.jpg",
            "explanation": "Test explanation",
        }
        self.mock_api_service.fetch.return_value = expected_response

        result = self.nasa_service.get_astronomy_picture_of_the_day(self.test_api_key, test_date)

        self.assertEqual(result, expected_response)
        self.mock_api_service.fetch.assert_called_once_with(
            url="https://api.nasa.gov/planetary/apod",
            params={"api_key": self.test_api_key, "date": test_date},
        )

    def test_get_apod_without_date(self):
        """Test fetching APOD without specifying a date (defaults to today)."""
        expected_response = {
            "title": "Today's Image",
            "url": "https://example.com/today.jpg",
        }
        self.mock_api_service.fetch.return_value = expected_response
        today = date.today().isoformat()

        result = self.nasa_service.get_astronomy_picture_of_the_day(self.test_api_key)

        self.assertEqual(result, expected_response)
        self.mock_api_service.fetch.assert_called_once_with(
            url="https://api.nasa.gov/planetary/apod",
            params={"api_key": self.test_api_key, "date": today},
        )

    def test_get_apod_with_none_date(self):
        """Test fetching APOD with explicitly None date."""
        expected_response = {"title": "Test"}
        self.mock_api_service.fetch.return_value = expected_response
        today = date.today().isoformat()

        result = self.nasa_service.get_astronomy_picture_of_the_day(self.test_api_key, None)

        self.assertEqual(result, expected_response)
        self.mock_api_service.fetch.assert_called_once_with(
            url="https://api.nasa.gov/planetary/apod",
            params={"api_key": self.test_api_key, "date": today},
        )

    def test_get_apod_http_error(self):
        """Test handling HTTPError from the API."""
        self.mock_api_service.fetch.side_effect = HTTPError("404 Not Found")

        with self.assertRaises(HTTPError):
            self.nasa_service.get_astronomy_picture_of_the_day(self.test_api_key, "2023-01-01")

    def test_get_apod_request_exception(self):
        """Test handling RequestException from the API."""
        self.mock_api_service.fetch.side_effect = RequestException("Connection failed")

        with self.assertRaises(RequestException):
            self.nasa_service.get_astronomy_picture_of_the_day(self.test_api_key, "2023-01-01")

    def test_get_apod_empty_response(self):
        """Test handling empty response from the API."""
        self.mock_api_service.fetch.return_value = {}

        result = self.nasa_service.get_astronomy_picture_of_the_day(self.test_api_key, "2023-01-01")

        self.assertEqual(result, {})

    def test_get_apod_with_different_api_keys(self):
        """Test fetching APOD with different API keys."""
        expected_response = {"title": "Test"}
        self.mock_api_service.fetch.return_value = expected_response
        test_date = "2023-01-01"

        # Test with different API keys
        keys = ["key1", "key2", "DEMO_KEY", ""]
        for key in keys:
            self.mock_api_service.fetch.reset_mock()
            result = self.nasa_service.get_astronomy_picture_of_the_day(key, test_date)
            self.assertEqual(result, expected_response)
            self.mock_api_service.fetch.assert_called_once()

    def test_get_apod_with_edge_case_dates(self):
        """Test fetching APOD with edge case dates."""
        expected_response = {"title": "Test"}
        self.mock_api_service.fetch.return_value = expected_response

        # Test with various date formats
        dates = ["1995-06-16", "2023-12-31", "2024-02-29"]  # First APOD, year end, leap year
        for test_date in dates:
            self.mock_api_service.fetch.reset_mock()
            result = self.nasa_service.get_astronomy_picture_of_the_day(self.test_api_key, test_date)
            self.assertEqual(result, expected_response)
            self.mock_api_service.fetch.assert_called_once()

    def test_get_apod_base_url_property(self):
        """Test that base_url is correctly set."""
        self.assertEqual(self.nasa_service.base_url, "https://api.nasa.gov/planetary/apod")

    @patch("services.nasa.logger")
    def test_get_apod_logs_info(self, mock_logger):
        """Test that the service logs the request."""
        expected_response = {"title": "Test"}
        self.mock_api_service.fetch.return_value = expected_response
        test_date = "2023-01-01"

        self.nasa_service.get_astronomy_picture_of_the_day(self.test_api_key, test_date)

        mock_logger.info.assert_called_once_with(f"Fetching NASA APOD for date: {test_date}")

    @patch("services.nasa.logger")
    def test_get_apod_logs_error_on_exception(self, mock_logger):
        """Test that the service logs errors when exceptions occur."""
        self.mock_api_service.fetch.side_effect = HTTPError("API Error")
        test_date = "2023-01-01"

        with self.assertRaises(HTTPError):
            self.nasa_service.get_astronomy_picture_of_the_day(self.test_api_key, test_date)

        mock_logger.error.assert_called_once()
        self.assertIn("Failed to fetch data from NASA APOD API", mock_logger.error.call_args[0][0])

    def test_get_apod_with_complex_response(self):
        """Test handling complex response with all possible fields."""
        expected_response = {
            "date": "2023-01-01",
            "explanation": "A detailed explanation of the astronomical phenomenon",
            "hdurl": "https://example.com/hd_image.jpg",
            "media_type": "image",
            "service_version": "v1",
            "title": "Cosmic Wonder",
            "url": "https://example.com/image.jpg",
            "copyright": "NASA/ESA",
        }
        self.mock_api_service.fetch.return_value = expected_response

        result = self.nasa_service.get_astronomy_picture_of_the_day(self.test_api_key, "2023-01-01")

        self.assertEqual(result, expected_response)
        self.assertIn("copyright", result)
        self.assertIn("hdurl", result)

    def test_get_apod_retries_on_transient_failure(self):
        """Test that transient failures are properly propagated (retry logic in api_service)."""
        # Simulate transient failure then success
        self.mock_api_service.fetch.side_effect = [
            RequestException("Temporary failure"),
        ]

        with self.assertRaises(RequestException):
            self.nasa_service.get_astronomy_picture_of_the_day(self.test_api_key, "2023-01-01")

        self.mock_api_service.fetch.assert_called_once()


if __name__ == "__main__":
    unittest.main()