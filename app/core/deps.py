from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pymongo.database import Database

from app.core.database import get_db
from app.core.mongo_utils import serialize, to_object_id
from app.core.security import decode_access_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")
optional_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


def get_current_user(token: str = Depends(oauth2_scheme), db: Database = Depends(get_db)) -> dict:
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    user = db.users.find_one({"_id": to_object_id(payload["sub"])})
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return serialize(user)


def get_current_user_optional(
    token: str | None = Depends(optional_oauth2_scheme), db: Database = Depends(get_db)
) -> dict | None:
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload:
        return None
    user = db.users.find_one({"_id": to_object_id(payload["sub"])})
    return serialize(user) if user else None


def require_candidate(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "candidate":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Candidate access required")
    if user.get("suspended"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Your account is suspended due to repeated policy violations")
    return user


def require_recruiter(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "recruiter":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Recruiter access required")
    return user
