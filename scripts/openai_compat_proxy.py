from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


MAX_ERROR_BODY = 1000


def _target_url(base_url, path):
    clean_path = path.split("?", 1)[0]
    if clean_path.startswith("/v1/"):
        clean_path = clean_path[3:]
    return base_url.rstrip("/") + "/" + clean_path.lstrip("/")


class ProxyHandler(BaseHTTPRequestHandler):
    server_version = "OpenAICompatProxy/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("[proxy] " + fmt % args + "\n")

    def do_GET(self):
        self._forward(None)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        self._forward(body)

    def _forward(self, body):
        target = _target_url(self.server.target_base_url, self.path)
        headers = {
            "Authorization": "Bearer " + self.server.llm_key,
            "Content-Type": self.headers.get("Content-Type", "application/json"),
            "Accept": self.headers.get("Accept", "application/json"),
            "User-Agent": "Mozilla/5.0",
        }
        request = urllib.request.Request(
            target,
            data=body,
            headers=headers,
            method=self.command,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.server.timeout) as response:
                payload = response.read()
                self.log_message("%s %s -> %s", self.command, self.path, response.status)
                self.send_response(response.status)
                self.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            self.log_message("%s %s -> HTTP %s", self.command, self.path, exc.code)
            self.send_response(exc.code)
            self.send_header("Content-Type", exc.headers.get("Content-Type", "application/json"))
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload[:MAX_ERROR_BODY])
        except Exception as exc:
            self.log_message("%s %s -> %s", self.command, self.path, type(exc).__name__)
            payload = json.dumps({"error": {"message": type(exc).__name__}}).encode("utf-8")
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Header-normalizing OpenAI-compatible proxy.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--target", default=os.environ.get("LLM_URL"))
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args(argv)

    key = (os.environ.get("LLM_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
    if not key:
        print("LLM_KEY or OPENAI_API_KEY is required.", file=sys.stderr)
        return 2
    target = (args.target or "").strip()
    if not target:
        print("LLM_URL or --target is required.", file=sys.stderr)
        return 2

    server = ThreadingHTTPServer((args.host, args.port), ProxyHandler)
    server.llm_key = key
    server.target_base_url = target
    server.timeout = args.timeout
    print(f"[proxy] listening on http://{args.host}:{args.port}/v1 -> {server.target_base_url}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
