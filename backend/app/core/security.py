"""
Security / Auth Core
"""
from datetime import datetime, timedelta, timezone
import uuid
import hmac
from typing import Optional
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status, Header
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.config import settings
from app.database import get_db
from app.models.user import User, RevokedToken

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")
optional_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    to_encode["jti"] = str(uuid.uuid4())
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode["exp"] = expire
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode["exp"] = expire
    to_encode["type"] = "refresh"
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id: str = payload.get("sub")
        token_id = payload.get("jti")
        if user_id is None or not token_id or payload.get("type") == "refresh":
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    revoked = await db.execute(select(RevokedToken.jti).where(RevokedToken.jti == token_id))
    if revoked.scalar_one_or_none():
        raise credentials_exception
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise credentials_exception
    return user


def require_role(*roles: str):
    async def checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Required: {roles}",
            )
        return current_user
    return checker


require_admin = require_role("ADMIN")
require_security_or_admin = require_role("ADMIN", "SECURITY")


async def require_sensor_ingest(
    x_resq_iot_key: Optional[str] = Header(default=None),
    token: Optional[str] = Depends(optional_oauth2_scheme),
    db: AsyncSession = Depends(get_db),
):
    """Authorize telemetry with a configured device key or staff access token."""
    if settings.IOT_API_KEY and x_resq_iot_key and hmac.compare_digest(x_resq_iot_key, settings.IOT_API_KEY):
        return None
    if not token:
        raise HTTPException(status_code=401, detail="Provide X-ResQ-IoT-Key or a staff bearer token")
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("type") == "refresh" or not payload.get("jti"):
            raise HTTPException(status_code=401, detail="Invalid access token", headers={"WWW-Authenticate": "Bearer"})
        revoked = await db.execute(select(RevokedToken.jti).where(RevokedToken.jti == payload["jti"]))
        if revoked.scalar_one_or_none():
            raise HTTPException(status_code=401, detail="Invalid access token", headers={"WWW-Authenticate": "Bearer"})
        user_id = uuid.UUID(payload.get("sub", ""))
        user_result = await db.execute(select(User).where(User.id == user_id, User.is_active.is_(True)))
        user = user_result.scalar_one_or_none()
    except (JWTError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid access token", headers={"WWW-Authenticate": "Bearer"})
    if not user:
        raise HTTPException(status_code=401, detail="Invalid access token", headers={"WWW-Authenticate": "Bearer"})
    if user.role not in ("ADMIN", "SECURITY"):
        raise HTTPException(status_code=403, detail="Sensor ingestion requires a device key or staff account")
    return user
