import time


class RequestLoggingMiddleware:
    """Prints: METHOD  /path  status  time-in-ms for every request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.perf_counter()
        response = self.get_response(request)
        elapsed_ms = (time.perf_counter() - start) * 1000
        print(
            f"[REQUEST] {request.method:<6} {request.path} "
            f"-> {response.status_code} ({elapsed_ms:.2f} ms)",
            flush=True,
        )
        return response
