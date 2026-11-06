"""Signed CDN URLs for HLS — §21 (REQ-VID-035, MEDIA_SIGNED_URL_TTL_SECONDS ≤ 900).

Bunny's advanced token authentication, path-based ("directory") form, following Bunny's own
reference implementation (BunnyWay/BunnyCDN.TokenAuthentication, ``python3/token.py``):

    token = "HS256-" + base64url_nopad(HMAC-SHA256(key, token_path + expires + signing_data))
    signing_data = sorted query parameters "k=v" joined with "&" (here: token_path=...)
    URL = https://<zone>/bcdn_token=<token>&token_path=<quoted>&expires=<expires>/<path>

With ``token_path`` set to the video's version directory, one token authorises the master
playlist, every rendition playlist and every segment under it: an HLS player resolves the
relative segment URLs against the playlist URL, so they carry the token without any player
change. The key comes from settings and is never logged.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
import urllib.parse


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def directory_token(key: str, token_path: str, expires: int) -> str:
    signing_data = f"token_path={token_path}"
    message = (token_path + str(expires) + signing_data).encode("utf-8")
    return "HS256-" + _b64url(hmac.new(key.encode("utf-8"), message, hashlib.sha256).digest())


def signed_playlist_url(
    base_url: str, key: str, path: str, *, ttl_seconds: int, now: int | None = None
) -> tuple[str, int]:
    """A URL for ``path`` (e.g. ``/videos/<id>/v3/master.m3u8``) valid for its directory."""
    if not path.startswith("/") or ".." in path:
        raise ValueError("path must be absolute and normalised")
    if not 0 < ttl_seconds <= 900:
        raise ValueError("signed URLs live at most 15 minutes")
    expires = (now if now is not None else int(time.time())) + ttl_seconds
    token_path = path.rsplit("/", 1)[0] + "/"
    token = directory_token(key, token_path, expires)
    quoted = urllib.parse.quote(token_path, safe="")
    return (
        f"{base_url.rstrip('/')}/bcdn_token={token}&token_path={quoted}&expires={expires}{path}",
        expires,
    )


_SESSION_LABEL = b"constitutionx/playback-session/v1"


def playback_session_mac(secret: str, body: bytes) -> bytes:
    """MAC for a playback-session token (``app/media/playback_session.py``), keyed by a key
    derived from ``JWT_SECRET`` for this purpose only, so it never equals the access-token key."""
    key = hmac.new(secret.encode("utf-8"), _SESSION_LABEL, hashlib.sha256).digest()
    return hmac.new(key, body, hashlib.sha256).digest()
