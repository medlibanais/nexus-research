"""Application error hierarchy and the uniform API error envelope.

Every error returned by the API has the shape::

    {"error": {"code": "...", "message": "...", "request_id": "...", "details": {...}}}

Stack traces and infrastructure details are never included.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    status_code = 500
    code = "internal_error"
    message = "An unexpected error occurred."

    def __init__(self, message: str | None = None, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message
        self.details = details or {}


class ValidationFailed(AppError):
    status_code = 422
    code = "validation_failed"
    message = "The request is invalid."


class NotFound(AppError):
    status_code = 404
    code = "not_found"
    message = "The requested resource does not exist."


class Unauthorized(AppError):
    status_code = 401
    code = "unauthorized"
    message = "Authentication is required."


class Forbidden(AppError):
    status_code = 403
    code = "forbidden"
    message = "You are not allowed to perform this action."


class Conflict(AppError):
    status_code = 409
    code = "conflict"
    message = "The request conflicts with the current state of the resource."


class RateLimited(AppError):
    status_code = 429
    code = "rate_limited"
    message = "Too many requests. Please slow down."


class ConfigurationError(AppError):
    status_code = 400
    code = "invalid_configuration"
    message = "The configuration is invalid."


class FeatureUnavailable(AppError):
    status_code = 503
    code = "feature_unavailable"
    message = "This feature is not available in the current deployment."


def error_body(
    code: str, message: str, request_id: str | None, details: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "request_id": request_id, "details": details or {}}}
