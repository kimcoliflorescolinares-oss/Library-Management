"""Signed, revocable QR credential helpers.

Neither the student QR nor the entrance QR contains personal data or
passwords: each carries an opaque UUID token plus an HMAC signature.
"""
import hashlib
import uuid

from django.conf import settings
from django.core import signing

STUDENT_SALT = "csap.librix.student-qr"
ENTRANCE_SALT = "csap.librix.entrance-qr"


def student_payload(token) -> str:
    return signing.dumps(
        {"type": "student", "token": str(token), "v": settings.STUDENT_QR_TOKEN_VERSION},
        salt=STUDENT_SALT,
        compress=True,
    )


def entrance_payload(token, issued_at=None) -> str:
    """Signed entrance token; validated with a short max_age on the server."""
    data = {"type": "entrance", "token": str(token)}
    if issued_at is not None:
        data["iat"] = issued_at
    return signing.dumps(data, salt=ENTRANCE_SALT, compress=True)


def read_student_token(raw: str) -> uuid.UUID:
    """Return the UUID inside a student QR payload.

    Raises signing.BadSignature / ValueError when the code is forged or unreadable.
    Tokens are revocable rather than time-limited, so no max_age is applied.
    """
    data = signing.loads(raw, salt=STUDENT_SALT)
    if data.get("type") != "student":
        raise signing.BadSignature("Wrong credential type")
    return uuid.UUID(data["token"])


def read_entrance_token(raw: str) -> uuid.UUID:
    """Return the UUID inside an entrance QR payload, enforcing expiry."""
    data = signing.loads(
        raw, salt=ENTRANCE_SALT, max_age=settings.LIBRARY_QR_TOKEN_TTL
    )
    if data.get("type") != "entrance":
        raise signing.BadSignature("Wrong credential type")
    return uuid.UUID(data["token"])


def fingerprint(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
