from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request


DEFAULT_MODEL = "deepseek-v4-flash"
DEFAULT_URL = "https://opencode.ai/zen/go/v1"
MAX_BODY = 2000


def endpoint_url(base_url, suffix):
    return base_url.rstrip("/") + "/" + suffix.lstrip("/")


def print_response(label, status, body):
    text = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else str(body)
    print(f"{label} HTTP {status}")
    print(text[:MAX_BODY])
    if len(text) > MAX_BODY:
        print(f"... truncated to {MAX_BODY} chars")


def request_json(label, method, url, key, payload=None):
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            print_response(label, resp.status, resp.read())
    except urllib.error.HTTPError as exc:
        print_response(label, exc.code, exc.read())
    except urllib.error.URLError as exc:
        print(f"{label} URL error: {exc.reason}")
    except Exception as exc:
        print(f"{label} error: {exc}")


def main():
    key = os.environ.get("LLM_KEY")
    model = os.environ.get("LLM_MODEL", DEFAULT_MODEL)
    base_url = os.environ.get("LLM_URL", DEFAULT_URL)
    if not key:
        print("LLM_KEY is required in the environment.", file=sys.stderr)
        return 2

    request_json("GET /models", "GET", endpoint_url(base_url, "models"), key)
    request_json(
        "POST /chat/completions",
        "POST",
        endpoint_url(base_url, "chat/completions"),
        key,
        {
            "model": model,
            "messages": [
                {"role": "system", "content": "Reply with a short health check."},
                {"role": "user", "content": "Say ok."},
            ],
            "temperature": 0,
            "max_tokens": 32,
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
