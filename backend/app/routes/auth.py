from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

from app.config import get_settings
from app.services import accounts, personal
from app.utils.errors import ServiceError


def require_invites():
    if get_settings().access_mode == "shared":
        raise ServiceError(404, "Invitations are disabled.")


def require_owner():
    if accounts.current_identity.get() is not accounts.OWNER:
        raise ServiceError(403, "Only the owner can manage access.")


router = APIRouter(prefix="/auth", dependencies=[Depends(require_invites)])
owner = APIRouter(dependencies=[Depends(require_owner)])


class Username(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            to_lower=True,
            pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{2,31}$",
        ),
    ]


class Login(Username):
    password: SecretStr = Field(min_length=1, max_length=128)


class Accept(Login):
    code: SecretStr = Field(min_length=43, max_length=43)
    password: SecretStr = Field(min_length=15, max_length=128)


class Revoke(BaseModel):
    id: str = Field(pattern="^[a-f0-9]{32}$")


@router.post("/accept")
def accept(data: Accept):
    return accounts.accept(
        data.username, data.code.get_secret_value(), data.password.get_secret_value()
    )


@router.post("/login")
def login(data: Login):
    return accounts.login(data.username, data.password.get_secret_value())


@router.post("/logout")
def logout():
    return accounts.logout()


@owner.get("/members")
def list_members():
    return accounts.members()


@owner.post("/invite")
def invite(data: Username):
    return accounts.invite(data.username)


@owner.post("/revoke")
def revoke(data: Revoke):
    return accounts.revoke(data.id)


router.include_router(owner)


def require_public():
    if get_settings().access_mode != "self_service":
        raise ServiceError(404, "Registration is disabled.")


def require_dashboard():
    identity = accounts.current_identity.get()
    if not identity or not identity.personal or not identity.session_digest:
        raise ServiceError(403, "Sign in with your account to manage this workspace.")


class Register(Login):
    password: SecretStr = Field(min_length=15, max_length=128)
    workspace_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ]


class WorkspaceName(BaseModel):
    workspace_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ]


class GoogleLogin(BaseModel):
    credential: SecretStr = Field(min_length=1, max_length=8192)
    nonce: str = Field(pattern=r"^[a-zA-Z0-9_-]{32,64}$")


class GeminiKey(BaseModel):
    key: SecretStr | None


@router.post("/register", dependencies=[Depends(require_public)])
def register(data: Register):
    return personal.register(
        data.username, data.workspace_name, data.password.get_secret_value()
    )


@router.post("/google", dependencies=[Depends(require_public)])
def google(data: GoogleLogin):
    return personal.google_sign_in(data.credential.get_secret_value(), data.nonce)


dashboard = APIRouter(
    prefix="/personal",
    dependencies=[Depends(require_public), Depends(require_dashboard)],
)


@dashboard.post("/key")
def key(data: GeminiKey):
    return personal.set_key(
        data.key.get_secret_value() if data.key is not None else None
    )


@dashboard.post("/token")
def token():
    return personal.rotate_token()


@dashboard.post("/name")
def rename(data: WorkspaceName):
    return personal.rename(data.workspace_name)


router.include_router(dashboard)
