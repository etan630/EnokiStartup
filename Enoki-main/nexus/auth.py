"""JWT authentication and password hashing utilities."""

from __future__ import annotations

import datetime
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.hash import bcrypt
from sqlalchemy.orm import Session

from nexus.config import JWT_SECRET
from nexus.db.connection import SessionLocal
from nexus.db.models import User, Tenant

TOKEN_EXPIRY_HOURS = 24

_bearer = HTTPBearer()


def hash_password(plain: str) -> str:
    return bcrypt.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.verify(plain, hashed)


def create_token(user_id: int, tenant_slug: str, role: str) -> str:
    payload = {
        "sub": str(user_id),
        "tenant": tenant_slug,
        "role": role,
        "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=TOKEN_EXPIRY_HOURS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def decode_token(token: str) -> dict:
    try:
        claims = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        claims["sub"] = int(claims["sub"])
        return claims
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")


class CurrentUser:
    """Lightweight container returned by get_current_user dependency."""
    def __init__(self, user_id: int, email: str, name: str, role: str,
                 tenant_id: int, tenant_slug: str, tenant_schema: str):
        self.user_id = user_id
        self.email = email
        self.name = name
        self.role = role
        self.tenant_id = tenant_id
        self.tenant_slug = tenant_slug
        self.tenant_schema = tenant_schema


def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(_bearer),
) -> CurrentUser:
    """FastAPI dependency: extract and validate the JWT, return user context."""
    claims = decode_token(creds.credentials)
    session = SessionLocal()
    try:
        user = session.query(User).get(claims["sub"])
        if not user:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
        tenant = session.query(Tenant).get(user.tenant_id)
        if not tenant:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tenant not found")
        return CurrentUser(
            user_id=user.id,
            email=user.email,
            name=user.name,
            role=user.role,
            tenant_id=tenant.id,
            tenant_slug=tenant.slug,
            tenant_schema=tenant.schema_name,
        )
    finally:
        session.close()


def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """FastAPI dependency: ensure the authenticated user has admin role."""
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")
    return user
