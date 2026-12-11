import unittest

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend.protection import InMemoryRateLimiter, RequestProtectionMiddleware


def create_protected_app(
    *,
    api_limit=2,
    image_limit=1,
    json_limit=1024,
    image_body_limit=1024,
):
    app = FastAPI()
    app.add_middleware(
        RequestProtectionMiddleware,
        limiter=InMemoryRateLimiter(
            api_requests_per_minute=api_limit,
            image_requests_per_minute=image_limit,
        ),
        json_request_bytes=json_limit,
        multipart_request_bytes=image_body_limit,
    )

    @app.post("/analyze")
    async def analyze(request: Request):
        await request.body()
        return {"ok": True}

    @app.post("/analyze/image")
    async def analyze_image(request: Request):
        await request.body()
        return {"ok": True}

    return app


class TestRequestProtection(unittest.TestCase):
    def test_rate_limit_rejects_excess_requests_and_ignores_forwarded_ip(self):
        client = TestClient(create_protected_app(api_limit=2))
        headers = {"X-Forwarded-For": "203.0.113.10"}

        self.assertEqual(
            client.post("/analyze", json={"message": "a"}, headers=headers).status_code,
            200,
        )
        headers["X-Forwarded-For"] = "198.51.100.12"
        self.assertEqual(
            client.post("/analyze", json={"message": "b"}, headers=headers).status_code,
            200,
        )
        response = client.post(
            "/analyze",
            json={"message": "c"},
            headers={"X-Forwarded-For": "192.0.2.5"},
        )

        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response.headers)
        self.assertEqual(response.json(), {"detail": "Too many requests."})

    def test_image_rate_limit_is_separate(self):
        client = TestClient(create_protected_app(api_limit=10, image_limit=1))

        self.assertEqual(
            client.post("/analyze", json={"message": "a"}).status_code,
            200,
        )
        self.assertEqual(client.post("/analyze/image", content=b"x").status_code, 200)
        self.assertEqual(client.post("/analyze/image", content=b"x").status_code, 429)

    def test_request_body_limit_returns_413(self):
        client = TestClient(create_protected_app(json_limit=8))

        response = client.post(
            "/analyze",
            content=b'{"message":"too large"}',
            headers={"Content-Type": "application/json"},
        )

        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json(), {"detail": "Request body too large."})

    def test_multipart_body_limit_returns_413(self):
        client = TestClient(create_protected_app(image_body_limit=8))

        response = client.post("/analyze/image", content=b"123456789")

        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json(), {"detail": "Request body too large."})


if __name__ == "__main__":
    unittest.main()
