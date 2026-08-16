"""Skylight API client (OAuth2).

Skylight migrated to OAuth2 (Bearer tokens via /oauth/token). Their server does
NOT support the password grant (it returns ``unsupported_grant_type``), and the
web login is an authorization-code flow behind a popup, so there is no headless
email/password login. This client therefore authenticates with a user-supplied
``refresh_token`` (refresh_token grant). Skylight rotates the refresh token on
every refresh, so ``token_updated_cb`` is invoked whenever it changes so the
caller can persist the new value immediately.
"""

from __future__ import annotations

import json as _json
import time
from collections.abc import Callable
from datetime import date
from typing import Any

import aiohttp

from .const import (
    API_BASE_URL,
    LOGGER,
    OAUTH_CLIENT_ID,
    OAUTH_SCOPE,
    OAUTH_TOKEN_URL,
)


class SkylightAuthError(Exception):
    """Exception to indicate authentication failure."""


class SkylightConnectionError(Exception):
    """Exception to indicate connection failure."""


class SkylightClient:
    """Skylight API client using OAuth2 bearer tokens."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        frame_id: str,
        refresh_token: str | None = None,
        token_updated_cb: Callable[[str], None] | None = None,
    ) -> None:
        """Initialize the Skylight client."""
        self._session = session
        self._username = username
        self._password = password
        self._frame_id = frame_id
        self._refresh_token = refresh_token
        self._token_updated_cb = token_updated_cb
        self._access_token: str | None = None
        self._expires_at: float = 0.0

    @property
    def refresh_token(self) -> str | None:
        """Latest refresh token (Skylight rotates them; persist this)."""
        return self._refresh_token

    async def _token_request(self, payload: dict[str, Any]) -> None:
        """POST to the OAuth token endpoint and store the resulting tokens."""
        try:
            async with self._session.post(
                OAUTH_TOKEN_URL,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                text = await resp.text()
                if resp.status in (400, 401, 403):
                    raise SkylightAuthError(
                        f"OAuth token request rejected ({resp.status}): {text[:300]}"
                    )
                if resp.status != 200:
                    raise SkylightConnectionError(
                        f"Token request failed ({resp.status}): {text[:300]}"
                    )
                data = _json.loads(text)
        except aiohttp.ClientError as err:
            raise SkylightConnectionError(f"Connection error: {err}") from err

        self._access_token = data.get("access_token")
        if not self._access_token:
            raise SkylightAuthError("No access_token in token response")

        new_refresh = data.get("refresh_token")
        if new_refresh and new_refresh != self._refresh_token:
            self._refresh_token = new_refresh
            # Persist immediately — the token just rotated and is single-use.
            if self._token_updated_cb is not None:
                try:
                    self._token_updated_cb(new_refresh)
                except Exception:  # noqa: BLE001 - never let persistence break auth
                    LOGGER.debug("token_updated_cb raised", exc_info=True)

        expires_in = float(data.get("expires_in", 3600))
        self._expires_at = time.time() + expires_in - 120  # refresh 2 min early

    async def async_login(self) -> None:
        """Obtain tokens: refresh_token grant if available, else password grant."""
        if self._refresh_token:
            try:
                await self._token_request(
                    {
                        "grant_type": "refresh_token",
                        "client_id": OAUTH_CLIENT_ID,
                        "scope": OAUTH_SCOPE,
                        "refresh_token": self._refresh_token,
                    }
                )
                return
            except SkylightAuthError as err:
                LOGGER.warning(
                    "Skylight refresh_token rejected (%s); falling back to password grant",
                    err,
                )
                self._refresh_token = None
                if not (self._username and self._password):
                    raise

        # Password grant. Skylight currently rejects this with
        # unsupported_grant_type; kept as a best-effort fallback in case that
        # ever changes for some accounts.
        await self._token_request(
            {
                "grant_type": "password",
                "client_id": OAUTH_CLIENT_ID,
                "scope": OAUTH_SCOPE,
                "username": self._username,
                "password": self._password,
                "source": "js-mobile",
                "skylight_api_client_device_platform": "web",
            }
        )

    async def _ensure_token(self) -> None:
        """Ensure we have a non-expired access token."""
        if not self._access_token or time.time() >= self._expires_at:
            await self.async_login()

    async def _post_chore(self, payload: dict[str, Any]) -> tuple[int, str]:
        async with self._session.post(
            f"{API_BASE_URL}/frames/{self._frame_id}/chores",
            headers={
                "Authorization": f"Bearer {self._access_token}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=aiohttp.ClientTimeout(total=30),
        ) as response:
            return response.status, await response.text()

    async def async_create_chore(
        self,
        summary: str,
        emoji_icon: str | None = None,
        category_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a chore in Skylight."""
        await self._ensure_token()

        payload: dict[str, Any] = {
            "start": str(date.today()),
            "routine": False,
            "start_time": None,
            "recurrence_set": None,
            "summary": summary,
            "reward_points": None,
        }
        if emoji_icon:
            payload["emoji_icon"] = emoji_icon
        if category_id:
            payload["category_id"] = category_id
            payload["category_ids"] = [category_id]

        try:
            status, text = await self._post_chore(payload)
            if status == 401:
                # Token stale/invalid — re-auth once and retry.
                self._access_token = None
                await self.async_login()
                status, text = await self._post_chore(payload)

            if status not in (200, 201):
                raise SkylightConnectionError(
                    f"Failed to create chore ({status}): {text[:300]}"
                )
            try:
                return _json.loads(text)
            except ValueError:
                return {"raw": text}
        except aiohttp.ClientError as err:
            raise SkylightConnectionError(f"Connection error: {err}") from err

    async def async_validate_connection(self) -> bool:
        """Validate the connection by attempting to authenticate."""
        try:
            await self.async_login()
            return True
        except (SkylightAuthError, SkylightConnectionError):
            return False
