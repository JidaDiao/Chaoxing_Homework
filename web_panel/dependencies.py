import os
import time
from typing import Generator

from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from . import crud
from .database import SessionLocal
from .security_utils import ALGORITHM, SECRET_KEY

ACCESS_TOKEN_EXPIRE_MINUTES = 30
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token", auto_error=False)


def get_db() -> Generator:
    with SessionLocal() as db:
        yield db


def local_bypass(request: Request) -> bool:
    return (
        os.getenv("DISABLE_AUTH", "false").lower() == "true"
        and request.client is not None
        and request.client.host in {"127.0.0.1", "::1", "localhost"}
        and not any(h in request.headers for h in ("forwarded", "x-forwarded-for", "x-real-ip"))
    )


def get_current_user(
    request: Request, token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)
):
    unauthorized = HTTPException(401, "Invalid credentials", headers={"WWW-Authenticate": "Bearer"})
    if local_bypass(request):
        username = os.getenv("ADMIN_USER", "admin")
    else:
        if "authorization" not in request.headers:
            token = request.cookies.get("access_token")
        if not token:
            raise unauthorized
        try:
            claims = jwt.decode(
                token, SECRET_KEY, algorithms=[ALGORITHM], options={"require_exp": True, "require_sub": True}
            )
            if not isinstance(claims["exp"], (int, float)) or claims["exp"] <= time.time():
                raise unauthorized
            username = claims["sub"]
        except (JWTError, ValueError, TypeError, OverflowError):
            raise unauthorized from None
    user = crud.get_user(db, username)
    if not user:
        raise unauthorized
    return user


def require_admin(current_user=Depends(get_current_user)):
    if current_user.username != os.getenv("ADMIN_USER", "admin"):
        raise HTTPException(403, "仅管理员可操作")
    return current_user
