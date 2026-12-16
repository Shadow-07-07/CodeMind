"""Private, self-service workspaces and bring-your-own-key routing."""

import secrets
import sqlite3
from time import time
from uuid import uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from google.auth import exceptions
from google.auth.transport.requests import Request
from google.oauth2 import id_token

from app.config import get_settings
from app.services.accounts import (
    accounts,
    current_identity,
    _digest,
    _password,
    _new_session,
)
from app.utils.errors import ServiceError


def _new_account(db, username, name, *, sub=None, salt=None, hashed=None):
    count = db.execute("SELECT count(*) FROM personal").fetchone()[0]
    if count >= get_settings().max_personal_accounts:
        raise ServiceError(409, "Registration is full. Contact the deployment owner.")
    member = uuid4().hex
    if username == "owner":
        raise ServiceError(409, "Choose another username.")
    try:
        db.execute(
            "INSERT INTO members(id,username,salt,password_hash) VALUES (?,?,?,?)",
            (member, username, salt, hashed),
        )
    except sqlite3.IntegrityError:
        raise ServiceError(409, "Choose another username.") from None
    token = "cm_" + secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO personal(account,name,google_sub,token_hash) VALUES (?,?,?,?)",
        (member, name, sub, _digest(token)),
    )
    return {**_new_session(db, member), "workspace_token": token}


def register(username, name, password):
    salt = secrets.token_bytes(16)
    hashed = _password(password, salt)
    with accounts() as db:
        db.execute("BEGIN IMMEDIATE")
        return _new_account(db, username, name, salt=salt, hashed=hashed)


def google_sign_in(credential, nonce):
    audience = get_settings().google_client_id
    if not audience:
        raise ServiceError(404, "Google sign-in is disabled.")
    invalid = ServiceError(401, "Google sign-in failed. Try signing in again.")
    try:
        request = Request()
        claims = id_token.verify_oauth2_token(
            credential,
            lambda url, **kwargs: request(url, timeout=8, **kwargs),
            audience,
        )
    except exceptions.TransportError:
        raise ServiceError(
            503, "Google verification is unavailable. Try again."
        ) from None
    except (ValueError, TypeError, KeyError, exceptions.GoogleAuthError):
        raise invalid from None
    sub = claims.get("sub")
    if (
        not isinstance(sub, str)
        or not sub
        or claims.get("nonce") != nonce
        or claims.get("aud") != audience
    ):
        raise invalid
    with accounts() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM google_logins WHERE expires<?", (int(time()),))
        used = db.execute(
            "INSERT OR IGNORE INTO google_logins VALUES (?,?)",
            (_digest(nonce), claims["exp"]),
        )
        if not used.rowcount:
            raise invalid
        existing = db.execute(
            "SELECT account FROM personal WHERE google_sub=?", (sub,)
        ).fetchone()
        if existing:
            return _new_session(db, existing[0])
        # Never auto-link by display name or email.
        return _new_account(db, "google-" + uuid4().hex[:16], "My workspace", sub=sub)


def _cipher():
    return AESGCM(
        bytes.fromhex(get_settings().key_encryption_secret.get_secret_value())
    )


def set_key(value):
    identity = current_identity.get()
    blob = None
    if value is not None:
        key = value.strip()
        if (
            not 20 <= len(key) <= 256
            or not key.isascii()
            or not key.isprintable()
            or " " in key
        ):
            raise ServiceError(400, "Enter a valid Gemini API key.")
        nonce = secrets.token_bytes(12)
        blob = nonce + _cipher().encrypt(
            nonce, key.encode(), identity.member_id.encode()
        )
    with accounts() as db:
        db.execute(
            "UPDATE personal SET key_blob=? WHERE account=?", (blob, identity.member_id)
        )
    return {"configured": blob is not None}


def provider_key():
    identity = current_identity.get()
    settings = get_settings()
    if identity is None and settings.access_mode == "self_service":
        raise ServiceError(401, "Sign in to access a workspace.")
    if not identity or not identity.personal:
        return settings.google_genai_api_key
    with accounts() as db:
        row = db.execute(
            "SELECT key_blob FROM personal WHERE account=?", (identity.member_id,)
        ).fetchone()
    if not row or not row[0]:
        raise ServiceError(403, "Add your Gemini API key in workspace settings first.")
    blob = row[0]
    try:
        return (
            _cipher()
            .decrypt(blob[:12], blob[12:], identity.member_id.encode())
            .decode()
        )
    except (InvalidTag, ValueError):
        raise ServiceError(
            503, "Cannot unlock your Gemini key. Replace it in workspace settings."
        ) from None


def rotate_token():
    token = "cm_" + secrets.token_urlsafe(32)
    with accounts() as db:
        db.execute(
            "UPDATE personal SET token_hash=? WHERE account=?",
            (_digest(token), current_identity.get().member_id),
        )
    return {"workspace_token": token}


def rename(name):
    with accounts() as db:
        db.execute(
            "UPDATE personal SET name=? WHERE account=?",
            (name, current_identity.get().member_id),
        )
    return {"workspace_name": name}
