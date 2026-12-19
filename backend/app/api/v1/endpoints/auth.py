from fastapi.openapi.utils import status_code_ranges
from fastapi import APIRouter,Depends,HTTPException,status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import(
  UserRegister,
  UserLogin,
  UserResponse,
  TokenResponse

)

from app.core.security import(
  hash_password,
  verify_password,
  create_access_token
)

from app.api.deps import get_current_user

router=APIRouter()

@router.post(
  "/register",  
  response_model=UserResponse,
  status_code=status.HTTP_201_CREATED,
)

async def register(
  payload:UserRegister,
  db:AsyncSession =Depends(get_db),
):

   #check whether email alredy exist
   result=await db.execute(select(User).where(User.email==payload.email))
   existing_user=result.scalar_one_or_none()

   if existing_user:
    raise HTTPException(
      status_code=status.HTTP_409_CONFLICT,
      detail="Email already registered",
    )

   new_user=User(
     email=payload.email,
     full_name=payload.full_name,
     hashed_password=hash_password(payload.hash_password),
     is_active=True,
   )

   db.add(new_user)
   await db.commit()
   await db.refresh(new_user)

   return new_user

@router.post(
  "/login",
   response_model=TokenResponse
)

async def login(
  payload:UserLogin,
  db:AsyncSession=Depends(get_db),
):
   result=await db.execute(
    select(User).where(User.email==payload.email)
   )

   user=result.scalar_one_or_none()

   #verify email and password

   if not user or not verify_password(
    payload.password,
    user.hashed_password,
   ):

      raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="invalid password or email",
        headers={"www-authenticate":"Bearer"}

      )

   if not user.is_active:
    raise HTTPException(
      status_code=status.HTTP_403_FORBIDDEN,
      detail="account is inactive",
    )

  #generate JWT access token
   access_token=create_access_token(
    subject=str(user.id)
   )

   return TokenResponse(
    access_token=access_token,
    token_type="bearer",
   )


 #get logged in user

@router.get("/me",response_model=UserResponse)
async def get_me(
  current_user:User=Depends(get_current_user),
):
 return current_user


@router.post("/logout")
async def logout(
  current_user:User=Depends(get_current_user)
):

  return {
    "message":"logout successfull.discard you access token "
  }




