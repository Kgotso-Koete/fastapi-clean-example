from typing import Final

AUTH_COOKIE_NAME: Final[str] = "auth_token"
SIGN_UP_ENDPOINT: Final[str] = "/api/v1/account/signup/"
LOG_IN_ENDPOINT: Final[str] = "/api/v1/account/login/"
LOG_OUT_ENDPOINT: Final[str] = "/api/v1/account/logout/"
CHANGE_PASSWORD_ENDPOINT: Final[str] = "/api/v1/account/password/"
PROFILE_ENDPOINT: Final[str] = "/api/v1/account/profile/"
# The password reset (docs/plans/17-security.md, Step 4b).
PASSWORD_RESET_ENDPOINT: Final[str] = "/api/v1/account/password-reset/"
PASSWORD_RESET_CONFIRM_ENDPOINT: Final[str] = "/api/v1/account/password-reset/confirm/"
# Deleting my account (docs/plans/17-security.md, Step 5d).
DELETE_ACCOUNT_ENDPOINT: Final[str] = "/api/v1/account/delete/"
