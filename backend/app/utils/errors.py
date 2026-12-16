class ServiceError(Exception):
    """Only fixed, user-facing details belong in this exception."""

    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


class InvalidUpload(ServiceError):
    def __init__(self, detail: str):
        super().__init__(400, detail)
