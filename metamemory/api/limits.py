"""在 JSON 解析之前限制实际读取的请求体，覆盖 Content-Length 和分块传输。"""


class RequestSizeLimit:
    def __init__(self, app, max_bytes=1_048_576):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        from starlette.exceptions import HTTPException
        from starlette.responses import JSONResponse

        try:
            length = int(dict(scope.get("headers", [])).get(b"content-length", b"0"))
        except ValueError:
            return await JSONResponse({"error": "INVALID_CONTENT_LENGTH"}, status_code=400)(scope, receive, send)
        if length < 0 or length > self.max_bytes:
            return await JSONResponse({"error": "BODY_TOO_LARGE"}, status_code=413)(scope, receive, send)
        consumed = 0

        async def limited():
            nonlocal consumed
            message = await receive()
            consumed += len(message.get("body", b""))
            if consumed > self.max_bytes:
                raise HTTPException(status_code=413, detail="BODY_TOO_LARGE")
            return message

        return await self.app(scope, limited, send)
