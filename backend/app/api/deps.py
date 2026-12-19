from rich.console import HighlighterType
from fastapi import Depends,HTTPException,status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import jwt


from app.db.session import get_db
from app.models.user import User
from app.core.security import decode_access_token


OAuth2_scheme=OAuth2PasswordBearer(
      tokenUrl="/api/v1/auth/login"
)


async def get_current_user(
  token:str=Depends(OAuth2_scheme),
  db:AsyncSession=Depends(get_db)
)->User:
  
  credentials_exception=HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="invalid or expired authentiacation token",
    headers={"www-Authenticate":"bearer"}
  )

  try:
    payload=decode_access_token(token)
    user_id=payload.get("sub")
    
    if user_id is None:
      raise credentials_exception
    
    user_id=int(user_id)

  except(jwt.InvalidTokenError,ValueError,TypeError):
    raise credentials_exception

  result =await db.execute(
    select(User).where(User.id==user_id)
  )

  user=result.scalar_one_or_none()

  if user is None or not user.is_active:
    raise credentials_exception
  return user