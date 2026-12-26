import time
from collections import OrderedDict
from math import ceil

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class RateLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        max_requests: int = 60,
        window_seconds: int = 60,
        max_clients: int = 10_000,
    ):
        self.app = app
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_clients = max_clients
        self.requests: OrderedDict[str, tuple[float, int]] = OrderedDict()

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope["path"]
        if (
            scope["method"] == "OPTIONS"
            or path in {"/health", "/docs", "/redoc", "/openapi.json"}
        ):
            await self.app(scope, receive, send)
            return

        client = scope.get("client")
        client_ip = client[0] if client else "unknown"
        now = time.monotonic()
        window_start, request_count = self.requests.get(client_ip, (now, 0))

        if now - window_start >= self.window_seconds:
            window_start, request_count = now, 0

        if request_count >= self.max_requests:
            retry_after = max(1, ceil(self.window_seconds - (now - window_start)))
            response = JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded"},
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(self.max_requests),
                    "X-RateLimit-Remaining": "0",
                },
            )
            await response(scope, receive, send)
            return

        request_count += 1
        self.requests[client_ip] = (window_start, request_count)
        self.requests.move_to_end(client_ip)
        if len(self.requests) > self.max_clients:
            self.requests.popitem(last=False)

        remaining = self.max_requests - request_count

        async def send_with_rate_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower()
                    not in {b"x-ratelimit-limit", b"x-ratelimit-remaining"}
                ]
                headers.extend(
                    [
                        (b"x-ratelimit-limit", str(self.max_requests).encode()),
                        (b"x-ratelimit-remaining", str(remaining).encode()),
                    ]
                )
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_rate_headers)
