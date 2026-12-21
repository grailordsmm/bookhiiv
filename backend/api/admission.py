"""Private staging admission. Only the configured reverse proxy supplies client IPs."""

import ipaddress
import json
import os
import shutil
from tempfile import TemporaryFile
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from ..jobs.store import QUEUE_LIMIT, Problem, check, digest


def staging():
    return os.getenv("BOOKHIIV_PROFILE") == "staging"


def configured():
    origin = urlsplit(os.getenv("BOOKHIIV_ORIGIN", ""))
    return (
        origin.scheme == "https"
        and origin.hostname
        and not origin.path
        and not os.getenv("BOOKHIIV_LOCAL_TOKEN")
        and os.getenv("BOOKHIIV_LOCAL_WEB") != "1"
        and os.getenv("TURNSTILE_SECRET")
        and os.getenv("TURNSTILE_SITE_KEY")
        and os.getenv("BOOKHIIV_PROXY")
    )


def ready(store):
    try:
        with TemporaryFile(dir=store.root):
            pass
        return bool(
            configured()
            and shutil.disk_usage(store.root).free
            >= int(os.getenv("BOOKHIIV_MIN_FREE", "536870912"))
            and store.db.get("bh:standard")
            and store.db.get("bh:cleanup")
            and not store.db.exists("bh:overdue")
            and store.depth() < QUEUE_LIMIT
        )
    except OSError:
        return False


def verify(value, ip):
    check(0 < len(value) <= 2048, 403, "challenge", "Repeat verification.")
    body = urlencode(
        {"secret": os.environ["TURNSTILE_SECRET"], "response": value, "remoteip": ip}
    ).encode()
    try:
        with urlopen(
            Request(
                "https://challenges.cloudflare.com/turnstile/v0/siteverify", data=body
            ),
            timeout=5,
        ) as r:
            result = json.loads(r.read(16384))
    except (OSError, ValueError) as exc:
        raise Problem(503, "challenge", "Verification unavailable.") from exc
    check(
        isinstance(result, dict)
        and result.get("success") is True
        and result.get("hostname") == urlsplit(os.environ["BOOKHIIV_ORIGIN"]).hostname
        and result.get("action") == "upload",
        403,
        "challenge",
        "Repeat verification.",
    )


def admit(store, request):
    check(
        configured()
        and request.client
        and request.client.host == os.getenv("BOOKHIIV_PROXY")
        and request.headers.get("host")
        == urlsplit(os.environ["BOOKHIIV_ORIGIN"]).netloc,
        403,
        "proxy",
        "Invalid gateway.",
    )
    try:
        ip = str(ipaddress.ip_address(request.headers.get("x-bookhiiv-ip", "")))
    except ValueError as exc:
        raise Problem(403, "proxy", "Invalid gateway.") from exc
    route = request.url.path.split("/")[2]
    if route == "jobs" and request.method == "POST":
        route = request.url.path.split("/")[-1]
    budgets = {
        "upload": 6,
        "cover": 10,
        "convert": 12,
        "analyze": 8,
        "retry": 6,
        "ticket": 30,
        "download": 30,
        "preview": 60,
    }
    bucket = route if route in budgets else "general"
    limit = budgets.get(bucket, 240)
    session = request.cookies.get("bh_csrf", "")
    for kind, identity, ceiling in [("ip", ip, 2 * limit), ("session", session, limit)]:
        if not identity:
            continue
        key = f"bh:rate:{kind}:{bucket}:" + digest(identity.encode())
        with store.db.pipeline() as p:
            count, _ = p.incr(key).expire(key, 60, nx=True).execute()
        check(
            count <= ceiling, 429, "rate", "Too many requests. Try again in a minute."
        )
    if route in ("upload", "convert", "retry", "analyze"):
        check(
            ready(store), 503, "capacity", "Conversion service temporarily unavailable."
        )
    return ip
