"""Constants for the Skylight integration."""

import logging

LOGGER = logging.getLogger(__package__)

DOMAIN = "skylight"

# Configuration constants
CONF_FRAME_ID = "frame_id"
CONF_REFRESH_TOKEN = "refresh_token"

# Service constants
SERVICE_CREATE_CHORE = "create_chore"
ATTR_SUMMARY = "summary"
ATTR_EMOJI_ICON = "emoji_icon"
ATTR_CATEGORY_ID = "category_id"

# API constants
API_BASE_URL = "https://app.ourskylight.com/api"

# OAuth2 constants. Skylight migrated to OAuth2 (Bearer tokens via /oauth/token);
# the old /api/sessions email+password login no longer works.
OAUTH_TOKEN_URL = "https://app.ourskylight.com/oauth/token"
OAUTH_CLIENT_ID = "skylight-mobile"
OAUTH_SCOPE = "everything"
