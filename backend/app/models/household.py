from sqlalchemy import (
  Column,
  Integer,
  String,
  Float,
  Boolean,
  DateTime,
  ForeignKey
)

from sqlalchemy.sql import func

from app.db.base import Base

class Household(Base):
  __tablename__ ="households"
  id=Column(Integer,primary_key=True,index=True)
  user_id=Column(
    Integer,
    ForeignKey('users.id',ondelete="CASCADE"),
    nullable=False,
    unique=True,
    index=True
  )

  household_name=Column(String(100),default="my Home")

  city=Column(String(100),nullable=False)

  room_area=Column(Float,nullable=False)
  ceiling_height=Column(Float,default=10.0)

  occupants=Column(Integer,nullable=False)

  windows_count=Column(Integer,default=1)

  ventilation_type=Column(String(20),default="natural")

  has_purifier=Column(Boolean,default=False)
  purifier_cadr=Column(Float,nullable=True)

  smoking_inside=Column(Boolean,default=False)
  cooking_inside=Column(Boolean,default=True)

  created_at=Column(
    DateTime(timezone=True),
    server_default=func.now()
  )

