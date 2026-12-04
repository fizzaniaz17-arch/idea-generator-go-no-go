from fastapi import APIRouter, Header

from services.common.schemas import LoginRequest, RegisterRequest, StudentProfile
from services.gateway.src.services.accounts import (
    authenticated_user_id,
    get_profile,
    login_account,
    logout_account,
    register_account,
    update_profile,
)

router = APIRouter()


@router.post("/auth/register")
def register(payload: RegisterRequest):
    return register_account(payload.email, payload.password)


@router.post("/auth/login")
def login(payload: LoginRequest):
    return login_account(payload.email, payload.password)


@router.post("/auth/logout")
def logout(authorization: str | None = Header(default=None)):
    return logout_account(authorization)


@router.get("/profile")
def read_profile(authorization: str | None = Header(default=None)):
    user_id = authenticated_user_id(authorization)
    return get_profile(user_id)


@router.put("/profile")
def write_profile(
    payload: StudentProfile,
    authorization: str | None = Header(default=None),
):
    user_id = authenticated_user_id(authorization)
    return update_profile(user_id, payload)
