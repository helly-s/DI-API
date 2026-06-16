class AppBaseException(Exception):
    status_code: int = 500
    error_code: str = "INTERNAL_ERROR"

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


class DocumentNotFoundException(AppBaseException):
    status_code = 404
    error_code = "DOCUMENT_NOT_FOUND"


class RateLimitExceededException(AppBaseException):
    status_code = 429
    error_code = "RATE_LIMIT_EXCEEDED"


class InvalidDocumentIdException(AppBaseException):
    status_code = 422
    error_code = "INVALID_DOCUMENT_ID"


class DuplicateSubmissionException(AppBaseException):
    status_code = 409
    error_code = "DUPLICATE_SUBMISSION_IN_PROGRESS"


class DatabaseException(AppBaseException):
    status_code = 503
    error_code = "DATABASE_UNAVAILABLE"


class CacheUnavailableException(AppBaseException):
    status_code = 503
    error_code = "CACHE_UNAVAILABLE"