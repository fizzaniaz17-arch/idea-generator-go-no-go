import secrets

from fastapi import HTTPException

from services.common.schemas import StudentProfile
from services.common.storage import (
    authenticate_user,
    create_session,
    create_user,
    load_profile,
    load_session_user,
    revoke_session,
    store_profile,
)


def register_account(email, password):
    try:
        user_id = create_user(email, password)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    token = secrets.token_urlsafe(32)
    create_session(token, user_id)
    return {"token": token, "user_id": user_id}


def login_account(email, password):
    user_id = authenticate_user(email, password)
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = secrets.token_urlsafe(32)
    create_session(token, user_id)
    return {"token": token, "user_id": user_id}


def get_profile(user_id, interests=None):
    return load_profile(user_id) or StudentProfile(
        user_id=user_id,
        interests=interests or [],
    ).model_dump()


def update_profile(user_id, profile):
    profile.user_id = user_id
    store_profile(profile)
    return profile


def _bearer_token(authorization):
    if not authorization:
        raise HTTPException(status_code=401, detail="Authorization required")
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="Invalid authorization header")
    return token.strip()


def authenticated_user_id(authorization):
    token = _bearer_token(authorization)
    user_id = load_session_user(token)
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user_id


def logout_account(authorization):
    token = _bearer_token(authorization)
    if not load_session_user(token):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    revoke_session(token)
    return {"status": "signed_out"}
