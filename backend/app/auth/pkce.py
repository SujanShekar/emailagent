import base64
import hashlib
import secrets
from typing import Tuple


def generate_code_verifier(length: int = 64) -> str:
    """
    Generate a cryptographically secure random PKCE code verifier.
    Per RFC 7636, length must be between 43 and 128 characters.
    """
    token = secrets.token_bytes(length)
    return base64.urlsafe_b64encode(token).rstrip(b"=").decode("ascii")


def generate_code_challenge(code_verifier: str) -> str:
    """
    Calculate the S256 code challenge for the given code verifier.
    Per RFC 7636: BASE64URL-ENCODE(SHA256(code_verifier)) without padding.
    """
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def generate_pkce_pair() -> Tuple[str, str]:
    """Generate (code_verifier, code_challenge) for OAuth 2.0 PKCE flow."""
    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)
    return verifier, challenge
