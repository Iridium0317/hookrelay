import hashlib
import hmac


def sign(secret: str, body: bytes) -> str:
    """Receivers recompute this to check that the request came from HookRelay."""
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
