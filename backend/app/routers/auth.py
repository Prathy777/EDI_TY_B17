"""Auth router — register, login, me"""
from datetime import timedelta
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel, EmailStr, Field
from app.database import get_db
from app.models.user import User
from app.models.building import Building
from app.core.security import (
    hash_password, verify_password,
    create_access_token, create_refresh_token,
    get_current_user,
    oauth2_scheme,
)
from app.config import settings
from app.models.user import RevokedToken
from jose import JWTError, jwt

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    email: EmailStr
    password: str = Field(min_length=12, max_length=72)
    building_id: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user_id: str
    role: str
    name: str
    building_id: str | None = None


@router.post("/register", response_model=TokenResponse)
async def register(req: RegisterRequest, db: AsyncSession = Depends(get_db)):
    normalized_email = str(req.email).strip().lower()
    result = await db.execute(select(User).where(User.email == normalized_email))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")

    building = await db.execute(select(Building.id).where(Building.id == req.building_id))
    if building.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Building not found")

    user = User(
        name=req.name,
        email=normalized_email,
        password_hash=hash_password(req.password),
        building_id=req.building_id,
        role="USER",
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)

    access = create_access_token({"sub": str(user.id), "role": user.role})
    refresh = create_refresh_token({"sub": str(user.id)})
    return TokenResponse(
        access_token=access, refresh_token=refresh,
        user_id=str(user.id), role=user.role, name=user.name,
        building_id=user.building_id,
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.email == form_data.username.strip().lower()))
    user = result.scalar_one_or_none()
    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account disabled")

    access = create_access_token({"sub": str(user.id), "role": user.role})
    refresh = create_refresh_token({"sub": str(user.id)})
    return TokenResponse(
        access_token=access, refresh_token=refresh,
        user_id=str(user.id), role=user.role, name=user.name,
        building_id=user.building_id,
    )


@router.get("/me")
async def me(current_user: User = Depends(get_current_user)):
    return {
        "id": str(current_user.id),
        "name": current_user.name,
        "email": current_user.email,
        "role": current_user.role,
        "building_id": str(current_user.building_id) if current_user.building_id else None,
        "current_node": current_user.current_node,
    }


@router.post("/logout")
async def logout(token: str = Depends(oauth2_scheme), current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid access token")
    token_id = payload.get("jti")
    expires_at = payload.get("exp")
    if token_id and expires_at:
        db.add(RevokedToken(jti=token_id, expires_at=datetime.fromtimestamp(expires_at, timezone.utc)))
        await db.flush()
    return {"status": "logged_out"}
