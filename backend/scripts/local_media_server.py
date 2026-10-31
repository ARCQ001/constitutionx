"""Local CDN stand-in for development — §21 (REQ-VID-031–033); not a hosted CDN.

Serves ``MEDIA_LOCAL_ROOT`` (the local object-storage stand-in) over HTTP **only** for requests
that carry a valid, unexpired Bunny-style directory token, checked with the same code that
signs them (``app/media/signing.py``). A request outside the token's directory, with a wrong
or expired token, or for anything that is not a file under the root is refused (403 / 404);
directory listings are never served. It is a separate process: FastAPI still never serves
video bytes. Run from ``backend/`` with the development environment::

    python -m scripts.local_media_server --port 8002

Refuses to start outside development or without ``MEDIA_STORAGE_PROVIDER=local``.
"""

from __future__ import annotations

import argparse
import hmac
import re
import sys
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.core.config import Environment, get_settings
from app.media.signing import directory_token

TOKEN = re.compile(r"^/bcdn_token=([^&/]+)&token_path=([^&/]+)&expires=(\d+)(/.+)$")
TYPES = {
    ".m3u8": "application/vnd.apple.mpegurl",
    ".ts": "video/mp2t",
    ".jpg": "image/jpeg",
    ".vtt": "text/vtt",
}


def authorise(raw_path: str, key: str, root: Path, now: int | None = None) -> Path | None:
    """The file a signed request may read, or None."""
    match = TOKEN.match(raw_path.split("?", 1)[0])
    if not match:
        return None
    token, quoted_dir, expires, path = match.groups()
    token_path = urllib.parse.unquote(quoted_dir)
    if int(expires) < (now if now is not None else int(time.time())):
        return None
    expected = directory_token(key, token_path, int(expires))
    if not hmac.compare_digest(token, expected):
        return None
    path = urllib.parse.unquote(path)
    if not path.startswith(token_path) or ".." in path.split("/"):
        return None
    file = (root / path.lstrip("/")).resolve()
    if root not in file.parents or not file.is_file() or file.suffix not in TYPES:
        return None
    return file


def handler(key: str, root: Path) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 — http.server's name
            file = authorise(self.path, key, root)
            if file is None:
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            data = file.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", TYPES[file.suffix])
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "private, max-age=60")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002, ARG002
            # Status only: request lines carry tokens, which are never logged.
            sys.stderr.write(f"media {args[1] if len(args) > 1 else ''}\n")

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8002)
    args = parser.parse_args()
    s = get_settings()
    if s.app_env is not Environment.DEVELOPMENT or s.media_storage_provider != "local":
        sys.stderr.write("refused: development with MEDIA_STORAGE_PROVIDER=local only\n")
        return 78
    if not (s.media_signing_key and s.media_local_root):
        sys.stderr.write("refused: MEDIA_SIGNING_KEY and MEDIA_LOCAL_ROOT are required\n")
        return 78
    root = Path(s.media_local_root).resolve()
    server = ThreadingHTTPServer(
        (args.host, args.port), handler(s.media_signing_key.get_secret_value(), root)
    )
    sys.stderr.write(f"local media server on {args.host}:{args.port}\n")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
