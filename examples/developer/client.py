"""Minimal server-side AGROVERSE Partner API v1 client."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class PartnerClient:
    def __init__(self, base_url: str, api_key: str):
        parsed = urllib.parse.urlsplit(base_url)
        if (parsed.username or parsed.password or parsed.query or parsed.fragment
                or not parsed.hostname or (parsed.scheme != "https" and not
                    (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}))):
            raise ValueError("Use HTTPS or a loopback development URL.")
        self.base = base_url.rstrip("/") + "/api/partner/v1"
        self.key = api_key
        self.opener = urllib.request.build_opener(NoRedirect())

    def request(self, method, path, *, params=None, body=None, idempotency_key=None):
        if path not in {"/products", "/suppliers", "/buyers", "/rfqs", "/shipments", "/research"}:
            raise ValueError("Unsupported endpoint")
        if method not in {"GET", "POST"} or (method == "POST" and not idempotency_key):
            raise ValueError("Writes require a stable idempotency key")
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        headers = {"X-API-Key": self.key, "Accept": "application/json"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        data = None if body is None else json.dumps(body).encode()
        if data is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(3):
            try:
                with self.opener.open(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=15) as res:
                    return json.load(res)
            except urllib.error.HTTPError as exc:
                if exc.code not in {429, 502, 503, 504} or attempt == 2:
                    raise
                try:
                    delay = min(5, max(0, int(exc.headers.get("Retry-After", 2 ** attempt))))
                except ValueError:
                    delay = 2 ** attempt
                time.sleep(delay)

    def products(self, query=""):
        offset = 0
        while True:
            page = self.request("GET", "/products", params={"q": query, "limit": 100, "offset": offset})
            yield from page["items"]
            offset += len(page["items"])
            if not page["items"] or offset >= page["total"]:
                return

