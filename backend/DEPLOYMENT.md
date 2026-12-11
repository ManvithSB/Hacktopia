# ScamShield backend deployment

## Render Web Service

Use the repository root as the service root, select the Docker runtime, and set
the Dockerfile path to `./Dockerfile`. Render builds the Dockerfile automatically;
there is no separate Docker build command. The image installs the Python
requirements and Tesseract OCR with English language data.

The container starts Uvicorn on `0.0.0.0` and uses Render's `PORT` value (with
10000 as a local fallback). Render supplies `PORT`; no application secret or
other required environment variable is currently needed.

To allow a browser frontend hosted outside localhost, set the optional
`SCAMSHIELD_CORS_ORIGINS` environment variable to a comma-separated list of
exact origins, for example `https://scamshield.example`. If unset, the existing
development origin `http://localhost:5173` is allowed.

## Request protections

`POST /analyze` is limited to 1 MiB and 60 requests per minute per ASGI peer
address. `POST /analyze/image` is limited to a 10 MiB image, 128 KiB of multipart
overhead, and 6 requests per minute per ASGI peer address. Requests exceeding
the endpoint body cap receive HTTP 413; rate-limited requests receive HTTP 429.
The in-memory limits are process-local, reset on restart, and do not require a
database. The limiter uses the ASGI peer address and deliberately does not trust
forwarded-IP headers; verify how the hosting proxy exposes client addresses
before relying on per-client fairness.

Image dimensions are bounded before image decoding, OCR is limited to one
concurrent job, and an individual Tesseract invocation times out after 10
seconds. The Free service filesystem is ephemeral, but the backend does not
persist uploaded images or analysis data.
