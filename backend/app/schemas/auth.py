from pydantic import BaseModel,EmailStr,Field,ConfigDict


class UserRegister(BaseModel):
  email:EmailStr
  full_name:str=Field(min_length=2,max_length=100)
  password:str=Field(min_length=8,max_length=128)


class UserLogin(BaseModel):
  email:EmailStr
  password:str=Field(min_length=8,max_length=128)


class UserResponse(BaseModel):
  id:int
  email:EmailStr
  full_name:str
  is_active:bool

  model_config=ConfigDict(from_attributes=True)



class TokenResponse(BaseModel):
  access_token:str
  token_type:str="bearer"
