"""Skylight API client."""

from __future__ import annotations

import base64
from datetime import date
from typing import Any

import aiohttp

from .const import API_BASE_URL


class SkylightAuthError(Exception):
    """Exception to indicate authentication failure."""


class SkylightConnectionError(Exception):
    """Exception to indicate connection failure."""


class SkylightClient:
    """Skylight API client."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        frame_id: str,
    ) -> None:
        """Initialize the Skylight client."""
        self._session = session
        self._username = username
        self._password = password
        self._frame_id = frame_id
        self._user_id: str | None = None
        self._user_token: str | None = None

    async def async_login(self) -> None:
        """Authenticate with Skylight API and get user token."""
        try:
            async with self._session.post(
                f"{API_BASE_URL}/sessions",
                json={
                    "email": self._username,
                    "name": "",
                    "phone": "",
                    "password": self._password,
                    "resettingPassword": "false",
                    "textMeTheApp": "true",
                    "agreedToMarketing": "true",
                },
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                if response.status == 401:
                    raise SkylightAuthError("Invalid username or password")
                if response.status != 200:
                    raise SkylightConnectionError(
                        f"Login failed with status {response.status}"
                    )

                data = await response.json()
                self._user_id = data["data"]["id"]
                self._user_token = data["data"]["attributes"]["token"]

        except aiohttp.ClientError as err:
            raise SkylightConnectionError(f"Connection error: {err}") from err
        except KeyError as err:
            raise SkylightAuthError(f"Unexpected response format: {err}") from err

    def _get_auth_token(self) -> str:
        """Generate Base64 auth token from user ID and token."""
        if not self._user_id or not self._user_token:
            raise SkylightAuthError("Not authenticated")

        pre_auth_string = f"{self._user_id}:{self._user_token}"
        return base64.b64encode(pre_auth_string.encode()).decode()

    async def async_create_chore(
        self,
        summary: str,
        emoji_icon: str | None = None,
        category_id: str | None = None,
        reward_points: int | None = None,
    ) -> dict[str, Any]:
        """Create a chore in Skylight.

        Args:
            summary: The chore summary/title
            emoji_icon: Optional emoji icon for the chore
            category_id: Optional category ID to assign the chore
            reward_points: Optional number of reward stars for the chore

        Returns:
            The created chore data from the API

        """
        # Ensure we're authenticated
        if not self._user_id or not self._user_token:
            await self.async_login()

        # Build the request payload
        payload: dict[str, Any] = {
            "start": str(date.today()),
            "routine": False,
            "start_time": None,
            "recurrence_set": None,
            "summary": summary,
            "reward_points": reward_points,
        }

        if emoji_icon:
            payload["emoji_icon"] = emoji_icon

        if category_id:
            payload["category_id"] = category_id
            payload["category_ids"] = [category_id]

        try:
            async with self._session.post(
                f"{API_BASE_URL}/frames/{self._frame_id}/chores",
                headers={
                    "Authorization": f"Basic {self._get_auth_token()}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                if response.status == 401:
                    # Try to re-authenticate and retry once
                    await self.async_login()
                    return await self.async_create_chore(
                        summary, emoji_icon, category_id, reward_points
                    )

                if response.status not in (200, 201):
                    text = await response.text()
                    raise SkylightConnectionError(
                        f"Failed to create chore: {response.status} - {text}"
                    )

                return await response.json()

        except aiohttp.ClientError as err:
            raise SkylightConnectionError(f"Connection error: {err}") from err

    async def async_validate_connection(self) -> bool:
        """Validate the connection by attempting to login."""
        try:
            await self.async_login()
            return True
        except (SkylightAuthError, SkylightConnectionError):
            return False

