"""Email + password accounts. Passwords are hashed with bcrypt; logins return a signed JWT."""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import uuid
from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import db
from .config import get_settings

log = logging.getLogger("chat-with-pdf")
_bearer = HTTPBearer(auto_error=False)
_fallback_secret: str | None = None


def _secret() -> str:
    global _fallback_secret
    s = get_settings().jwt_secret
    if s and s != "change-me":
        return s
    if _fallback_secret is None:
        _fallback_secret = secrets.token_urlsafe(48)
        log.warning("JWT_SECRET is not set: using a temporary secret. Everyone is logged out when the server restarts.")
    return _fallback_secret


def _prehash(password: str) -> bytes:
    # bcrypt only reads 72 bytes; pre-hashing lets long passphrases count in full.
    return base64.b64encode(hashlib.sha256(password.encode()).digest())


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_prehash(password), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_prehash(password), hashed.encode())
    except ValueError:
        return False


def create_token(user_id: str) -> str:
    days = get_settings().jwt_expire_days
    payload = {"sub": user_id, "iat": db.now(), "exp": db.now() + timedelta(days=days)}
    return jwt.encode(payload, _secret(), algorithm="HS256")


def public_user(u: dict) -> dict:
    return {"id": u["_id"], "email": u["email"], "name": u.get("name") or u["email"].split("@")[0],
            "created_at": db.iso(u.get("created_at"))}


def create_user(email: str, password: str, name: str | None) -> dict:
    database = db.get_db()
    email = email.strip().lower()
    if database.users.find_one({"email": email}):
        raise HTTPException(409, "An account with this email already exists. Log in instead.")
    user = {"_id": uuid.uuid4().hex, "email": email, "name": (name or "").strip() or None,
            "password_hash": hash_password(password), "created_at": db.now()}
    database.users.insert_one(user)
    return user


def authenticate(email: str, password: str) -> dict:
    user = db.get_db().users.find_one({"email": email.strip().lower()})
    if not user or not verify_password(password, user["password_hash"]):
        raise HTTPException(401, "Email or password is incorrect.")
    return user


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    if not creds:
        raise HTTPException(401, "Log in to continue.")
    try:
        payload = jwt.decode(creds.credentials, _secret(), algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Your login has expired. Log in again.")
    except jwt.PyJWTError:
        raise HTTPException(401, "Log in to continue.")
    user = db.get_db().users.find_one({"_id": payload.get("sub")})
    if not user:
        raise HTTPException(401, "Account not found. Log in again.")
    return user
