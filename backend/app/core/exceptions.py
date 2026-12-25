from __future__ import annotations

from typing import Any


class SkipTrafficError(Exception):
    """Base application exception with HTTP status and machine-readable code."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "internal_error",
        status_code: int = 500,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class ValidationError(SkipTrafficError):
    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="validation_error", status_code=422, details=details)


class NotFoundError(SkipTrafficError):
    def __init__(self, message: str, *, code: str = "not_found") -> None:
        super().__init__(message, code=code, status_code=404)


class ConflictError(SkipTrafficError):
    def __init__(self, message: str, *, code: str = "conflict") -> None:
        super().__init__(message, code=code, status_code=409)


class UnauthorizedError(SkipTrafficError):
    def __init__(self, message: str = "Authentication required") -> None:
        super().__init__(message, code="unauthorized", status_code=401)


class ForbiddenError(SkipTrafficError):
    def __init__(self, message: str = "Access denied") -> None:
        super().__init__(message, code="forbidden", status_code=403)


class ExternalServiceError(SkipTrafficError):
    def __init__(
        self,
        service: str,
        message: str,
        *,
        status_code: int = 503,
        details: dict[str, Any] | None = None,
    ) -> None:
        payload = {"service": service, **(details or {})}
        super().__init__(
            f"{service} error: {message}",
            code=f"{service}_unavailable",
            status_code=status_code,
            details=payload,
        )


class ServiceNotConfiguredError(SkipTrafficError):
    def __init__(self, service: str, missing_vars: list[str]) -> None:
        super().__init__(
            f"{service} is not configured. Set required environment variables: {', '.join(missing_vars)}",
            code=f"{service}_not_configured",
            status_code=503,
            details={"service": service, "missing_env": missing_vars},
        )
