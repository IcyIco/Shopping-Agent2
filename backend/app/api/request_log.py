from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

from app.core.telemetry import event, trace_id


class RequestLog:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = str(uuid4())
        token = trace_id.set(request_id)
        start, status, started, error = perf_counter(), 500, False, None

        async def transmit(message):
            nonlocal status, started
            if message["type"] == "http.response.start":
                started, status = True, message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, transmit)
        except Exception as exc:
            error = type(exc).__name__
            if started:
                raise
            await JSONResponse({"detail": "服务暂时不可用"}, status_code=500)(scope, receive, transmit)
        finally:
            route = getattr(scope.get("route"), "path", None)
            if not route:
                endpoint = scope.get("endpoint")
                route = next((r.path for r in scope["app"].routes if endpoint is not None
                              and getattr(r, "endpoint", None) is endpoint), None)
            if not route:
                route = "/media/catalog/{asset}" if scope.get("root_path", "").endswith("/media/catalog") else "<unmatched>"
            event("http", request_id=request_id, method=scope["method"], route=route, status=status,
                  duration_ms=round((perf_counter()-start)*1000, 2), error=error)
            trace_id.reset(token)
