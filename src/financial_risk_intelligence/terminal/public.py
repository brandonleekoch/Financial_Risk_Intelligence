"""HTTP safeguards for the portable demonstration."""

import re

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

MAX_BODY = 8192
MAX_QUERY = 2048
HASHED_ASSET = re.compile(r"/assets/[\w-]+-[\w-]{8}\.(?:js|css)")
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


class PublicHTTP:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def secured(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Content-Security-Policy"] = POLICY
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                asset = message["status"] in (200, 304) and HASHED_ASSET.fullmatch(
                    scope["path"]
                )
                headers["Cache-Control"] = (
                    "public, max-age=31536000, immutable" if asset else "no-store"
                )
            await send(message)

        if len(scope["query_string"]) > MAX_QUERY:
            await JSONResponse({"detail": "Query string too long"}, 414)(
                scope, receive, secured
            )
            return
        if scope["method"] == "POST":
            # Buffer at most 8 KiB, including requests without Content-Length.
            body = bytearray()
            while True:
                event = await receive()
                if event["type"] == "http.disconnect":
                    return
                chunk = event.get("body", b"")
                if len(body) + len(chunk) > MAX_BODY:
                    await JSONResponse({"detail": "Request body too large"}, 413)(
                        scope, receive, secured
                    )
                    return
                body.extend(chunk)
                if not event.get("more_body"):
                    break

            buffered = True

            async def replay():
                nonlocal buffered
                if buffered:
                    buffered = False
                    return {"type": "http.request", "body": bytes(body)}
                return await receive()

            await self.app(scope, replay, secured)
            return
        await self.app(scope, receive, secured)
