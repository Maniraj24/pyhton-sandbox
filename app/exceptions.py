class AppError(Exception):
    def __init__(self, detail: str, status_code: int):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class ResourceNotFoundError(AppError):
    def __init__(self, detail: str):
        super().__init__(detail, status_code=404)


class ConflictError(AppError):
    def __init__(self, detail: str):
        super().__init__(detail, status_code=409)
