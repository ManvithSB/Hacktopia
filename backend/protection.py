import asyncio
from collections import OrderedDict, deque
from math import ceil
from time import monotonic
from typing import Deque, Dict, Optional

from starlette.responses import JSONResponse

MAX_IMAGE_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_JSON_REQUEST_BYTES = 1024 * 1024
MAX_MULTIPART_REQUEST_BYTES = MAX_IMAGE_UPLOAD_BYTES + 128 * 1024


class InMemoryRateLimiter:
    def __init__(
        self,
        *,
        api_requests_per_minute: int = 60,
        image_requests_per_minute: int = 6,
        window_seconds: float = 60.0,
        max_clients: int = 4096,
    ) -> None:
        self.api_requests_per_minute = api_requests_per_minute
        self.image_requests_per_minute = image_requests_per_minute
        self.window_seconds = window_seconds
        self.max_clients = max_clients
        self._requests: OrderedDict[str, Dict[str, Deque[float]]] = OrderedDict()
        self._lock = asyncio.Lock()

    def reset(self) -> None:
        self._requests.clear()

    async def check(self, client: str, *, is_image: bool) -> Optional[int]:
        now = monotonic()
        limits = [("api", self.api_requests_per_minute)]
        if is_image:
            limits.append(("image", self.image_requests_per_minute))

        async with self._lock:
            buckets = self._requests.get(client)
            if buckets is not None:
                for category, _ in limits:
                    requests = buckets.get(category)
                    if requests is None:
                        continue
                    while requests and now - requests[0] >= self.window_seconds:
                        requests.popleft()
                    if not requests:
                        del buckets[category]
                if not buckets:
                    del self._requests[client]
                    buckets = None

            if buckets is None:
                while len(self._requests) >= self.max_clients:
                    self._requests.popitem(last=False)
                buckets = {}
                self._requests[client] = buckets
            else:
                self._requests.move_to_end(client)

            retry_after = 0.0
            for category, limit in limits:
                requests = buckets.get(category)
                if requests is not None and len(requests) >= limit:
                    retry_after = max(
                        retry_after,
                        self.window_seconds - (now - requests[0]),
                    )

            if retry_after > 0:
                return max(1, ceil(retry_after))

            for category, _ in limits:
                buckets.setdefault(category, deque()).append(now)

        return None


class RequestProtectionMiddleware:
    def __init__(
        self,
        app,
        *,
        limiter: InMemoryRateLimiter,
        json_request_bytes: int = MAX_JSON_REQUEST_BYTES,
        multipart_request_bytes: int = MAX_MULTIPART_REQUEST_BYTES,
    ) -> None:
        self.app = app
        self.limiter = limiter
        self.json_request_bytes = json_request_bytes
        self.multipart_request_bytes = multipart_request_bytes

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "")
        protected_route = method == "POST" and path in {
            "/analyze",
            "/analyze/image",
        }

        if protected_route:
            peer = scope.get("client")
            client = str(peer[0]) if peer else "unknown"
            is_image = path == "/analyze/image"
            retry_after = await self.limiter.check(client, is_image=is_image)
            if retry_after is not None:
                response = JSONResponse(
                    {"detail": "Too many requests."},
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                )
                await response(scope, receive, send)
                return

            max_body_bytes = (
                self.multipart_request_bytes
                if is_image
                else self.json_request_bytes
            )
        else:
            max_body_bytes = None

        if max_body_bytes is None:
            await self.app(scope, receive, send)
            return

        bytes_received = 0
        response_started = False

        async def receive_limited():
            nonlocal bytes_received
            message = await receive()
            if message["type"] == "http.request":
                bytes_received += len(message.get("body", b""))
                if bytes_received > max_body_bytes:
                    raise RequestBodyTooLarge
            return message

        async def track_response(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive_limited, track_response)
        except RequestBodyTooLarge:
            if not response_started:
                response = JSONResponse(
                    {"detail": "Request body too large."},
                    status_code=413,
                )
                await response(scope, receive, send)


class RequestBodyTooLarge(Exception):
    pass
