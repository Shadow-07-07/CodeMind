"""Workspace accounts. The server alone assigns workspace identifiers."""

import hashlib
import secrets
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import time
from uuid import uuid4

from app.config import get_settings
from app.utils.errors import ServiceError

INVITE_TTL = 24 * 3600
SESSION_TTL = 12 * 3600


@dataclass(frozen=True)
class Identity:
    username: str
    member_id: str | None = None
    session_digest: bytes | None = None
    personal: bool = False
    workspace_name: str = ""
    has_key: bool = False


OWNER = Identity("owner")
current_identity: ContextVar[Identity | None] = ContextVar("identity", default=None)


@contextmanager
def accounts():
    db = sqlite3.connect(get_settings().vector_store_path / "accounts.sqlite3")
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("""CREATE TABLE IF NOT EXISTS members (
            id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL,
            invite BLOB, deadline INTEGER, salt BLOB, password_hash BLOB,
            failures INTEGER DEFAULT 0, retry_after INTEGER DEFAULT 0
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            digest BLOB PRIMARY KEY, member TEXT NOT NULL REFERENCES members(id)
            ON DELETE CASCADE, expires INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS personal (
            account TEXT PRIMARY KEY REFERENCES members(id) ON DELETE CASCADE,
            name TEXT NOT NULL, google_sub TEXT UNIQUE, token_hash BLOB UNIQUE,
            key_blob BLOB
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS google_logins (
            nonce_hash BLOB PRIMARY KEY, expires INTEGER NOT NULL
        )""")
        with db:
            yield db
    finally:
        db.close()


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=32768, r=8, p=3, maxmem=64 << 20
    )


def identify(bearer: str) -> Identity | None:
    settings = get_settings()
    token = settings.workspace_token.get_secret_value()
    if (
        not token
        and settings.access_mode == "shared"
        and settings.app_env == "development"
    ):
        return OWNER
    if token and secrets.compare_digest(bearer.encode(), token.encode()):
        return OWNER
    if settings.access_mode == "shared":
        return None
    digest = _digest(bearer)
    with accounts() as db:
        if bearer.startswith("cm_") and len(bearer) == 46:
            row = db.execute(
                """SELECT username, id, name, key_blob IS NOT NULL
                   FROM members JOIN personal ON account=id WHERE token_hash=?""",
                (digest,),
            ).fetchone()
            session = None
        elif len(bearer) == 43:
            row = db.execute(
                """SELECT username, id, name, key_blob IS NOT NULL
                   FROM members JOIN sessions ON id=member LEFT JOIN personal ON account=id
                   WHERE digest=? AND expires>?""",
                (digest, int(time())),
            ).fetchone()
            session = digest
        else:
            return None
    if not row or (row[2] and settings.access_mode != "self_service"):
        return None
    return Identity(row[0], row[1], session, bool(row[2]), row[2] or "", bool(row[3]))


def _new_session(db, member_id):
    now = int(time())
    session = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
    db.execute(
        "INSERT INTO sessions VALUES (?, ?, ?)",
        (_digest(session), member_id, now + SESSION_TTL),
    )
    return {"token": session, "expires_in": SESSION_TTL}


def accept(username, code, password):
    invalid = ServiceError(400, "This invitation is invalid, expired or already used.")
    with accounts() as db:
        digest = _digest(code)
        row = db.execute(
            "SELECT id FROM members WHERE username=? AND invite=? AND deadline>?",
            (username, digest, int(time())),
        ).fetchone()
        if not row:
            raise invalid
        salt = secrets.token_bytes(16)
        hashed = _password(password, salt)
        # Recheck inside the write transaction. Only one concurrent claim may win.
        changed = db.execute(
            """UPDATE members SET salt=?, password_hash=?, invite=NULL, deadline=NULL
               WHERE id=? AND invite=? AND deadline>?""",
            (salt, hashed, row[0], digest, int(time())),
        )
        if not changed.rowcount:
            raise invalid
        return _new_session(db, row[0])


def login(username, password):
    now = int(time())
    with accounts() as db:
        row = db.execute(
            """SELECT id, salt, password_hash, retry_after, account FROM members LEFT JOIN personal ON account=id
               WHERE username=? AND password_hash IS NOT NULL""",
            (username,),
        ).fetchone()
        # Do comparable password work even when a username has no account.
        hashed = _password(password, row[1] if row else bytes(16))
        if (
            row
            and row[3] <= now
            and (not row[4] or get_settings().access_mode == "self_service")
        ):
            db.execute("BEGIN IMMEDIATE")
            if secrets.compare_digest(hashed, row[2]):
                changed = db.execute(
                    "UPDATE members SET failures=0, retry_after=0 WHERE id=? AND retry_after<=?",
                    (row[0], now),
                )
                if changed.rowcount:
                    return _new_session(db, row[0])
            else:
                db.execute(
                    """UPDATE members SET failures=(failures+1)%5,
                    retry_after=CASE WHEN failures>=4 THEN ? ELSE 0 END
                    WHERE id=? AND retry_after<=?""",
                    (now + 60, row[0], now),
                )
    raise ServiceError(
        401, "Sign-in failed. Check your details or try again in a minute."
    )


def invite(username):
    if username == OWNER.username:
        raise ServiceError(409, "Choose another username.")
    code = secrets.token_urlsafe(32)
    deadline = int(time()) + INVITE_TTL
    with accounts() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM members WHERE deadline<=?", (int(time()),))
        if db.execute("SELECT 1 FROM members WHERE username=?", (username,)).fetchone():
            raise ServiceError(
                409, "That username already has access or a pending invitation."
            )
        db.execute(
            "INSERT INTO members(id,username,invite,deadline) VALUES (?,?,?,?)",
            (uuid4().hex, username, _digest(code), deadline),
        )
    return {"username": username, "code": code, "expires": deadline}


def members():
    with accounts() as db:
        rows = db.execute(
            """SELECT id, username, deadline, account FROM members LEFT JOIN personal ON account=id
               WHERE deadline IS NULL OR deadline>? ORDER BY username""",
            (int(time()),),
        ).fetchall()
    return [
        {
            "id": mid,
            "username": name,
            "expires": expires,
            **({"personal": True} if account else {}),
        }
        for mid, name, expires, account in rows
    ]


def revoke(member_id):
    with accounts() as db:
        if not db.execute("DELETE FROM members WHERE id=?", (member_id,)).rowcount:
            raise ServiceError(404, "Member or invitation no longer exists.")
    return {"revoked": True}


def logout():
    with accounts() as db:
        db.execute(
            "DELETE FROM sessions WHERE digest=?",
            (current_identity.get().session_digest,),
        )
    return {"signed_out": True}
