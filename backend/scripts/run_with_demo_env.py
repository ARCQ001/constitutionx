"""Run one command with backend/.env.demo loaded into ITS environment only.

Usage (from backend/):  python -I scripts/run_with_demo_env.py <command> [args...]

Refuses unless DATABASE_URL and DEMO_DATABASE_URL both name constitutionx_demo on a
loopback host, and REDIS_URL is logical database 1 on a loopback host. Prints a sanitized
target line (database, port, Redis db) - never a URL, user or password. backend/.env is not
touched; process variables override it for this child only.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy.engine import make_url

LOOPBACK = {"localhost", "127.0.0.1", "::1"}

values = {k: v for k, v in dotenv_values(".env.demo").items() if v is not None}
db = make_url(values["DATABASE_URL"])
demo = make_url(values["DEMO_DATABASE_URL"])
redis = make_url(values["REDIS_URL"])
problems = []
if db.database != "constitutionx_demo" or demo.database != "constitutionx_demo":
    problems.append("the demo URLs do not both name constitutionx_demo")
if db.host not in LOOPBACK or demo.host not in LOOPBACK or redis.host not in LOOPBACK:
    problems.append("a demo service is not on a loopback host")
if (redis.database or "0") != "1":
    problems.append("REDIS_URL is not logical database 1")
if db.render_as_string(hide_password=False) != demo.render_as_string(hide_password=False):
    problems.append("DATABASE_URL and DEMO_DATABASE_URL differ")
# migration 0014 is in the code but not approved for the demo database: never migrate from here
if any("alembic" in part.lower() for part in sys.argv[1:]):
    problems.append(
        "migrations are not run through this wrapper (0014 awaits the owner's approval)"
    )
if problems:
    sys.stderr.write("run_with_demo_env refused: " + "; ".join(problems) + "\n")
    raise SystemExit(2)
sys.stderr.write(
    f"[demo target: database {db.database} port {db.port} (loopback); redis db 1 (loopback)]\n"
)
env = {**os.environ, **values}
# Same-Wi-Fi (LAN) mode: start-demo.ps1 -Lan passes the laptop's LAN media address so signed
# video URLs name an address the phone can reach. Only a private-network http address is
# accepted; nothing else in .env.demo can be overridden from outside.
lan_media = os.environ.get("CX_LAN_MEDIA_BASE_URL")
if lan_media:
    import ipaddress
    import urllib.parse

    parsed = urllib.parse.urlsplit(lan_media)
    try:
        private = ipaddress.ip_address(parsed.hostname or "").is_private
    except ValueError:
        private = False
    if parsed.scheme != "http" or not private or parsed.path not in ("", "/"):
        sys.stderr.write("run_with_demo_env refused: CX_LAN_MEDIA_BASE_URL is not a LAN address\n")
        raise SystemExit(2)
    env["MEDIA_CDN_BASE_URL"] = lan_media.rstrip("/")
    sys.stderr.write(f"[LAN media base: {env['MEDIA_CDN_BASE_URL']}]\n")
command = sys.argv[1:]
command[0] = shutil.which(command[0]) or str(Path(command[0]).resolve())
# the operator's own command line, run with the demo environment
raise SystemExit(subprocess.call(command, env=env))  # noqa: S603
