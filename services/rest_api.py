import asyncio
import json
import time
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Union

import aiohttp
import requests
from dotenv import load_dotenv
from requests.models import Response

from services.aws import SecretsManagerWrapper
from utils.logger import configure_logger

logger = configure_logger(Path(__file__).stem)


class _ThrottlerService:
    def __init__(self, rate_per_sec: int):
        self.rate_per_sec = rate_per_sec
        self.current = 0
        self.lock = asyncio.Lock()  # Initializes the async lock

    async def throttle(self):
        # Avoid race conditions with the lock and exceed the rate limit
        async with self.lock:
            if self.current >= self.rate_per_sec:
                await asyncio.sleep(1)
                self.current = 0
            self.current += 1


class ExternalApiService:
    def __init__(
        self,
        secrets_manager: Optional[SecretsManagerWrapper] = None,
        dotenv_file: Optional[str] = None,
        baseurl: Optional[str] = None,
    ) -> None:
        self.dotenv_file = dotenv_file
        self._secrets_manager = secrets_manager
        self._baseurl = baseurl

    @property
    def dotenv_file(self) -> Path | None:
        return self._dotenv_file

    @dotenv_file.setter
    def dotenv_file(self, dotenv_file: str | Path | None) -> None:
        if dotenv_file is None and Path(".env").exists():
            dotenv_file = ".env"
        if dotenv_file is not None:
            dotenv_file = Path(dotenv_file)
            if not dotenv_file.exists():
                raise FileNotFoundError(f"Could not find {dotenv_file}")

        self._dotenv_file = dotenv_file
        # Update the env vars
        if self._dotenv_file:
            load_dotenv(self._dotenv_file)

    @property
    def secrets_manager(self) -> SecretsManagerWrapper | None:
        return self._secrets_manager

    @property
    def baseurl(self) -> str | None:
        return self._baseurl

    def _read_json_file(self, json_filepath: str | Path) -> dict:
        if isinstance(json_filepath, str):
            json_filepath = Path(json_filepath)
        if not json_filepath.exists():
            raise FileExistsError(f"File {json_filepath} does not exists.")
        with Path.open(json_filepath, "r") as jf:
            return json.load(jf)

    def fetch(
        self,
        url: str,
        params: Optional[dict] = None,
        headers: Optional[dict] = None,
        timeout: int = 5,
        retries: int = 3,
    ) -> Any:
        for i in range(retries):
            try:
                response = requests.get(url, params, headers=headers, timeout=timeout)

                # Backoff for rate limiting apis
                if self._hit_rate_limit(response):
                    continue
                # Deal with timeout mostly and other errs
                response.raise_for_status()

                # Prevent 429 from rate limiting apis:
                self._prevent_rate_limit(response)

            except (
                requests.exceptions.HTTPError,
                requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
                requests.exceptions.RequestException,
            ) as e:
                if i < retries - 1:
                    logger.warning(f"Raised exception for err: {e}")
                    logger.info(f"Retrying request to {url}...")
                    continue
                else:
                    logger.error(f"No more retries, could not retrieve {url}. Error: {e}")
                    raise

            try:
                logger.debug(f"Response headers: {response.headers}")
                return response.json()
            except json.JSONDecodeError as e:
                logger.error(f"Error decoding JSON response from {url}: {e}")
                raise

    async def async_fetch(
        self,
        session: aiohttp.ClientSession,
        url: str,
        params: Optional[dict] = None,
        headers: Optional[dict] = None,
        timeout: int = 30,
        retries: int = 3,
    ) -> Any:
        for i in range(retries):
            try:
                async with session.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as response:
                    return await response.json()
            except (
                aiohttp.ClientResponseError,
                asyncio.TimeoutError,
                aiohttp.ClientError,
            ) as e:
                if isinstance(e, aiohttp.ClientResponseError):
                    logger.error(f"The server returned a HTTP error for {url}: {e}")
                elif isinstance(e, asyncio.TimeoutError):
                    logger.error(f"The request to {url} timed out.")
                elif isinstance(e, aiohttp.ClientError):
                    logger.error(f"An unexpected error occurred with {url}: {e}")

                if i < retries - 1:
                    logger.info(f"Retrying get request to {url}...")
                    continue  # Retry the request
                else:
                    logger.error(f"No more retries, could not retrieve {url}.")
                    return None
            except json.JSONDecodeError as e:
                logger.error(f"Error decoding JSON response from {url}: {e}")
                return None

    def post(
        self,
        url: str,
        data: dict[str, Any] | str,
        params: Optional[dict] = None,
        headers: Optional[dict] = None,
        timeout: int = 5,
        retries: int = 3,
    ) -> Any:
        for i in range(retries):
            response = None
            try:
                response = requests.post(url, data=data, params=params, headers=headers, timeout=timeout)

                # Backoff for rate limiting apis
                if self._hit_rate_limit(response):
                    continue

                # Deal with timeout mostly and other errs
                response.raise_for_status()

                # Prevent 429 from rate limiting apis:
                self._prevent_rate_limit(response)
            except (
                requests.exceptions.HTTPError,
                requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
                requests.exceptions.RequestException,
            ) as e:
                if i < retries - 1:
                    logger.info(f"Retrying post request to {url}...")
                    continue
                else:
                    logger.error(f"No more retries, could not post {url}.")
                    logger.error(f"Error: {e}.\n Response: {response.text if response else 'None'}")
                    raise

            try:
                return response.json()
            except json.JSONDecodeError as e:
                logger.error(f"Error decoding JSON response from {url}: {e}")
                raise

    async def async_post(
        self,
        session: aiohttp.ClientSession,
        url: str,
        data: dict[str, Any] | str,
        params: Optional[dict] = None,
        headers: Optional[dict] = None,
        timeout: int = 30,
        retries: int = 3,
    ) -> Any:
        for i in range(retries):
            try:
                async with session.post(
                    url,
                    data=data,
                    params=params,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as response:
                    return await response.json()
            except (
                aiohttp.ClientResponseError,
                asyncio.TimeoutError,
                aiohttp.ClientError,
            ) as e:
                if isinstance(e, aiohttp.ClientResponseError):
                    logger.error(f"The server returned a HTTP error for {url}: {e}")
                elif isinstance(e, asyncio.TimeoutError):
                    logger.error(f"The request to {url} timed out.")
                elif isinstance(e, aiohttp.ClientError):
                    logger.error(f"An unexpected error occurred with {url}: {e}")

                if i < retries - 1:
                    logger.info(f"Retrying post request to {url}...")
                    continue

    def delete(
        self,
        url: str,
        data: Optional[dict | str] = None,
        params: Optional[dict] = None,
        headers: Optional[dict] = None,
        timeout: int = 5,
        retries: int = 3,
    ) -> Any:
        for i in range(retries):
            response = None
            try:
                response = requests.delete(url, data=data, params=params, headers=headers, timeout=timeout)

                # Backoff for rate limiting apis
                if self._hit_rate_limit(response):
                    continue

                # Deal with timeout mostly and other errs
                response.raise_for_status()

                # Prevent 429 from rate limiting apis:
                self._prevent_rate_limit(response)
            except (
                requests.exceptions.HTTPError,
                requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
                requests.exceptions.RequestException,
            ) as e:
                if i < retries - 1:
                    logger.info(f"Retrying delete request to {url}...")
                    continue
                else:
                    logger.error(f"No more retries, could not delete {url}.")
                    logger.error(f"Error: {e}.\n Response: {response.text if response else 'None'}")
                    raise

            try:
                return response.json()
            except json.JSONDecodeError as e:
                logger.error(f"Error decoding JSON response from {url}: {e}")
                raise

    def _hit_rate_limit(self, response: Response) -> bool:
        if response.status_code == 429:
            reset_time = int(response.headers.get("X-Rate-Limit-Reset", 3))
            logger.warning(f"Rate limit reached. Sleeping for {reset_time} seconds...")
            time.sleep(reset_time)
            return True
        return False

    def _prevent_rate_limit(self, response: Response) -> None:
        remaining_reqs = int(response.headers.get("X-Rate-Limit-Remaining", 1))
        if remaining_reqs == 0:
            reset_time = int(response.headers.get("X-Rate-Limit-Reset", 3))
            logger.warning(f"Rate limit close to exhaustion. Sleeping for {reset_time} seconds...")
            time.sleep(reset_time)
