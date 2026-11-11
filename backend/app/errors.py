from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError


class ApiError(HTTPException):
    def __init__(self, status_code: int, code: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(status_code=status_code, detail=code, headers=headers)


def unauthorized(code: str = "not_authenticated") -> ApiError:
    return ApiError(status.HTTP_401_UNAUTHORIZED, code, headers={"WWW-Authenticate": "Bearer"})


def forbidden(code: str = "forbidden") -> ApiError:
    return ApiError(status.HTTP_403_FORBIDDEN, code)


def not_found(code: str = "not_found") -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, code)


def conflict(code: str) -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, code)


def violated_constraint(exc: IntegrityError) -> str | None:
    cause = getattr(exc.orig, "__cause__", None)
    return getattr(cause, "constraint_name", None)
