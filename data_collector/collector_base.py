"""
Base collector with HTTP client, retry logic, rate limiting, and logging.
"""

import logging
import time
from typing import Any, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)


class CollectorBase:
    """Base class for all data collectors."""

    def __init__(self, name: str):
        self.name = name
        self.logger = logging.getLogger(f"collector.{name}")
        self.session = self._build_session()

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        session.headers.update({"User-Agent": config.USER_AGENT})

        retry_strategy = Retry(
            total=config.HTTP_MAX_RETRIES,
            backoff_factor=config.HTTP_BACKOFF_BASE,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        return session

    def get(self, url: str, params: Optional[dict] = None) -> Any:
        """HTTP GET with timeout and logging."""
        self.logger.debug(f"GET {url} params={params}")
        try:
            resp = self.session.get(url, params=params, timeout=config.HTTP_TIMEOUT)
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.JSONDecodeError:
            return resp.text
        except requests.exceptions.RequestException as e:
            self.logger.error(f"Request failed: {url} -> {e}")
            raise

    def get_text(self, url: str, params: Optional[dict] = None) -> str:
        """HTTP GET returning raw text (for scraping)."""
        self.logger.debug(f"GET (text) {url}")
        try:
            resp = self.session.get(url, params=params, timeout=config.HTTP_TIMEOUT)
            resp.raise_for_status()
            return resp.text
        except requests.exceptions.RequestException as e:
            self.logger.error(f"Request failed: {url} -> {e}")
            raise

    def collect(self) -> dict:
        """Override in subclass. Returns collected data dict."""
        raise NotImplementedError
