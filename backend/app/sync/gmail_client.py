import asyncio
import logging
import random
from typing import Any, Dict, Optional
import httpx

from app.auth.oauth import get_valid_access_token

logger = logging.getLogger(__name__)

GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


class GmailRateLimitError(Exception):
    pass


class GmailAuthRequiredError(Exception):
    pass


class GmailClient:
    """
    Client for interacting with Gmail API with exponential backoff for rate limits.
    """
    def __init__(self, max_retries: int = 5, base_delay: float = 1.0):
        self.max_retries = max_retries
        self.base_delay = base_delay

    async def _execute_request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        timeout: float = 30.0,
    ) -> Dict[str, Any]:
        """
        Execute an HTTP request to the Gmail API with automatic token injection
        and exponential backoff on 429 / 5xx responses.
        """
        access_token = await get_valid_access_token()
        if not access_token:
            raise GmailAuthRequiredError("No valid Gmail access token. Account not connected.")

        url = f"{GMAIL_API_BASE}/{endpoint.lstrip('/')}"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        }

        retries = 0
        async with httpx.AsyncClient(timeout=timeout) as client:
            while True:
                try:
                    response = await client.request(
                        method=method,
                        url=url,
                        headers=headers,
                        params=params,
                    )

                    # Handle successful response
                    if response.status_code == 200:
                        return response.json()

                    # Handle 404 (e.g. expired historyId)
                    if response.status_code == 404:
                        logger.warning(f"Gmail API 404 for {endpoint}")
                        raise httpx.HTTPStatusError("Resource not found or historyId expired", request=response.request, response=response)

                    # Handle 401 Unauthorized (token may have just expired)
                    if response.status_code == 401:
                        logger.warning("Gmail API returned 401 Unauthorized. Refreshing token...")
                        new_token = await get_valid_access_token()
                        if new_token and new_token != access_token:
                            headers["Authorization"] = f"Bearer {new_token}"
                            retries += 1
                            if retries <= self.max_retries:
                                continue
                        raise GmailAuthRequiredError("Gmail token expired or revoked.")

                    # Handle 429 Too Many Requests or 5xx Server Errors (Rate limits)
                    if response.status_code == 429 or response.status_code >= 500:
                        retries += 1
                        if retries > self.max_retries:
                            logger.error(f"Exceeded max retries for Gmail API: status {response.status_code}")
                            response.raise_for_status()

                        # Exponential backoff with full jitter
                        delay = min(60.0, self.base_delay * (2 ** (retries - 1)) + random.uniform(0.1, 0.5))
                        logger.warning(
                            f"Gmail API returned {response.status_code}. "
                            f"Backing off for {delay:.2f}s (retry {retries}/{self.max_retries})..."
                        )
                        await asyncio.sleep(delay)
                        continue

                    # Other client errors
                    response.raise_for_status()

                except (httpx.ConnectError, httpx.ReadTimeout, httpx.WriteTimeout) as e:
                    retries += 1
                    if retries > self.max_retries:
                        raise
                    delay = min(60.0, self.base_delay * (2 ** (retries - 1)) + random.uniform(0.1, 0.5))
                    logger.warning(f"Network error calling Gmail API: {e}. Retrying in {delay:.2f}s...")
                    await asyncio.sleep(delay)

    async def get_profile(self) -> Dict[str, Any]:
        """Fetch user Gmail profile (includes current historyId)."""
        return await self._execute_request("GET", "profile")

    async def list_messages(
        self,
        query: str,
        max_results: int = 100,
        page_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Query messages matching a search query filter."""
        params: Dict[str, Any] = {
            "q": query,
            "maxResults": min(max_results, 500),
        }
        if page_token:
            params["pageToken"] = page_token

        return await self._execute_request("GET", "messages", params=params)

    async def list_history(
        self,
        start_history_id: str,
        page_token: Optional[str] = None,
        max_results: int = 100,
    ) -> Dict[str, Any]:
        """Fetch mailbox history changes since start_history_id."""
        params: Dict[str, Any] = {
            "startHistoryId": start_history_id,
            "historyTypes": ["messageAdded"],
            "maxResults": min(max_results, 500),
        }
        if page_token:
            params["pageToken"] = page_token

        return await self._execute_request("GET", "history", params=params)

    async def get_message_summary(self, message_id: str) -> Dict[str, Any]:
        """Fetch minimal message metadata (ID, threadId, internalDate, snippet)."""
        params = {
            "format": "minimal",
        }
        return await self._execute_request("GET", f"messages/{message_id}", params=params)
