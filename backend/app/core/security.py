import hashlib
import hmac
import uuid
from fastapi import Header, HTTPException, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from app.config import settings


def require_operator(
    x_operator_key: str | None = Header(default=None, alias="X-Operator-Key"),
) -> str:
    """Authenticate operator requests using constant-time API key comparison.

    Assessment note: in production, replace with OIDC/JWT + RBAC memberships.
    """
    expected = settings.operator_api_key
    if not x_operator_key or not hmac.compare_digest(x_operator_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Operator-Key",
        )
    return "operator"


class MagicLinkService:
    """Signed, time-bounded, client-scoped tokens for read-only client digests."""

    def __init__(self, secret: str | None = None):
        self._serializer = URLSafeTimedSerializer(
            secret or settings.magic_link_secret,
            salt="growth-os-digest-v1",
        )

    def sign(self, *, client_id: uuid.UUID, digest_id: uuid.UUID) -> str:
        return self._serializer.dumps({"c": str(client_id), "d": str(digest_id)})

    def verify(self, token: str, *, max_age_seconds: int = 14 * 86400) -> tuple[uuid.UUID, uuid.UUID]:
        try:
            payload = self._serializer.loads(token, max_age=max_age_seconds)
            return uuid.UUID(payload["c"]), uuid.UUID(payload["d"])
        except (BadSignature, SignatureExpired, KeyError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired digest token",
            ) from exc

    @staticmethod
    def hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()


class ClientSessionService:
    """Signed, tenant-scoped bearer session tokens for the single-tenant Client Executive Portal."""

    def __init__(self, secret: str | None = None):
        self._serializer = URLSafeTimedSerializer(
            secret or settings.magic_link_secret,
            salt="growth-os-client-session-v1",
        )

    def sign(self, *, client_id: uuid.UUID, slug: str) -> str:
        return self._serializer.dumps({"cid": str(client_id), "slug": slug})

    def verify(self, token: str, *, max_age_seconds: int = 7 * 86400) -> tuple[uuid.UUID, str]:
        try:
            payload = self._serializer.loads(token, max_age=max_age_seconds)
            return uuid.UUID(payload["cid"]), str(payload["slug"])
        except (BadSignature, SignatureExpired, KeyError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired client session token",
            ) from exc


magic_links = MagicLinkService()
client_sessions = ClientSessionService()
