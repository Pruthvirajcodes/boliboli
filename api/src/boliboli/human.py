"""Tickets that show a visitor spent a few seconds on the page before asking for real calls.

The page fetches a ticket when it opens and sends it with a request for real calls. The
ticket is the time it was issued, signed with a secret made at startup, so a restart
only means the page waits a few seconds again. Bots that post straight to the API have
no ticket, or one that is too young.
"""

import hashlib
import hmac
import secrets
import time

MIN_AGE = 5.0  # seconds on the page before real calls go out
MAX_AGE = 12 * 3600.0  # a tab left open overnight fetches a new one
_SECRET = secrets.token_bytes(32)


def _sign(issued: str) -> str:
    return hmac.new(_SECRET, issued.encode(), hashlib.sha256).hexdigest()[:32]


def issue(now: float | None = None) -> str:
    issued = str(int((time.time() if now is None else now) * 1000))
    return f"{issued}.{_sign(issued)}"


def old_enough(ticket: str, now: float | None = None) -> bool:
    """The ticket is ours and was issued at least MIN_AGE seconds ago."""
    issued, _, signature = ticket.partition(".")
    if not issued.isdigit() or not hmac.compare_digest(signature, _sign(issued)):
        return False
    age = (time.time() if now is None else now) - int(issued) / 1000
    return MIN_AGE <= age <= MAX_AGE
