import logging
from time import perf_counter
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse

logger = logging.getLogger("uvicorn.error")


async def log_request(request: Request, call_next):
    request_id = str(uuid4())
    start = perf_counter()
    error = None
    try:
        response = await call_next(request)
    except Exception as exc:
        # Exception messages can contain SQL parameters, headers or user-supplied values.
        error = type(exc).__name__
        response = JSONResponse({"detail": "服务暂时不可用"}, status_code=500)
    elapsed_ms = (perf_counter() - start) * 1000
    route = getattr(request.scope.get("route"), "path", None)
    if route is None:
        # Starlette serves built-in documentation and mounts without attaching an APIRoute.
        endpoint = request.scope.get("endpoint")
        route = next((r.path for r in request.app.routes
                      if endpoint is not None and getattr(r, "endpoint", None) is endpoint), None)
        if route is None:
            route = "/media/catalog/{asset}" if request.scope.get("root_path") == "/media/catalog" else "<unmatched>"
    response.headers["X-Request-ID"] = request_id
    logger.log(logging.ERROR if error else logging.INFO,
               "request_id=%s route=%s status=%d duration_ms=%.2f%s",
               request_id, route, response.status_code, elapsed_ms, f" error={error}" if error else "")
    return response
