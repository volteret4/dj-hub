"""One JSON request to a service on this computer or the local network (standard library only)."""
import json
import urllib.error
import urllib.request


class HttpError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def call(method, url, body=None, headers=None, timeout=30):
    """The decoded JSON answer (None when empty). Raises HttpError; status 0 means no answer at all."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method, headers={
        "Accept": "application/json", **({"Content-Type": "application/json"} if data else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise HttpError(error.code, error.read().decode(errors="replace")[:300] or error.reason) from None
    except (OSError, ValueError) as error:
        raise HttpError(0, str(getattr(error, "reason", error))) from None
    return json.loads(raw) if raw.strip() else None
