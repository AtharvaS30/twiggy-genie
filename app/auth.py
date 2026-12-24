"""Passwords and bearer tokens. Only hashes are stored."""
import hashlib
import hmac
import secrets

from app.db import Session, Token, User


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + ":" + digest.hex()


def check_password(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.split(":")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with Session.begin() as s:
        s.add(Token(token_hash=_digest(token), user_id=user_id))
    return token


def user_for_token(token: str) -> User | None:
    with Session() as s:
        row = s.get(Token, _digest(token))
        return s.get(User, row.user_id) if row else None
