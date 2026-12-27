"""Error taxonomy shared by REST responses, task results and the extension."""

from __future__ import annotations

from enum import StrEnum


class ErrorCode(StrEnum):
    EXTENSION_OFFLINE = "extension_offline"
    NOT_LOGGED_IN = "not_logged_in"
    RATE_LIMITED = "rate_limited"
    CAPTCHA_REQUIRED = "captcha_required"
    TIMEOUT = "timeout"
    PARSE_ERROR = "parse_error"
    UNSUPPORTED = "unsupported"
    UNKNOWN_PLATFORM = "unknown_platform"
    BAD_REQUEST = "bad_request"
    EXTENSION_ERROR = "extension_error"
    UPDATE_UNAVAILABLE = "update_unavailable"
    NOT_FOUND = "not_found"
    CURSOR_EXPIRED = "cursor_expired"
    INTERNAL = "internal"


HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.EXTENSION_OFFLINE: 503,
    ErrorCode.NOT_LOGGED_IN: 401,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.CAPTCHA_REQUIRED: 423,
    ErrorCode.TIMEOUT: 504,
    ErrorCode.PARSE_ERROR: 502,
    ErrorCode.UNSUPPORTED: 404,
    ErrorCode.UNKNOWN_PLATFORM: 404,
    ErrorCode.BAD_REQUEST: 400,
    ErrorCode.EXTENSION_ERROR: 502,
    ErrorCode.UPDATE_UNAVAILABLE: 503,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.CURSOR_EXPIRED: 410,
    ErrorCode.INTERNAL: 500,
}


DEFAULT_HINTS: dict[ErrorCode, str] = {
    ErrorCode.EXTENSION_OFFLINE: "Open Chrome with the SocialLens extension enabled, then check /api/v1/status or run `sociallens doctor`.",
    ErrorCode.NOT_LOGGED_IN: "Sign in to this platform in Chrome (see login_url in /api/v1/status), then retry.",
    ErrorCode.RATE_LIMITED: "Wait for the cooldown or call POST /api/v1/{platform}/resume (MCP `resume`) after verifying in Chrome.",
    ErrorCode.CAPTCHA_REQUIRED: "Complete the verification/captcha for this platform in Chrome, then call POST /api/v1/{platform}/resume (MCP `resume`).",
    ErrorCode.CURSOR_EXPIRED: "The pagination cursor expired or its tab was replaced; restart from page 1 without cursor.",
    ErrorCode.PARSE_ERROR: "The site's response layout may have changed; inspect data/traces/ or run health check.",
    ErrorCode.TIMEOUT: "The page did not respond in time; if multiple platforms time out while online, check diagnosis or restart Chrome.",
}


class SocialLensError(Exception):
    def __init__(self, code: ErrorCode | str, message: str = "", details: dict | None = None, hint: str | None = None):
        self.code = ErrorCode(code) if code in ErrorCode.__members__.values() else ErrorCode.INTERNAL
        self.raw_code = str(code)
        self.message = message or self.code.value
        self.details = details or {}
        self.hint = hint or (self.details.get("hint") if isinstance(self.details, dict) else None) or DEFAULT_HINTS.get(self.code)
        super().__init__(self.message)

    @property
    def http_status(self) -> int:
        return HTTP_STATUS.get(self.code, 500)

    def to_dict(self) -> dict:
        d: dict = {"code": self.raw_code, "message": self.message}
        if self.hint:
            d["hint"] = self.hint
        if self.details:
            d["details"] = self.details
        return d
