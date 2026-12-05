from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import FamilyMember, User


@dataclass
class Identity:
    user: User
    family_id: str
    member: FamilyMember

    @property
    def can_approve(self) -> bool:
        return bool(self.member.can_approve)

    @property
    def is_owner(self) -> bool:
        return self.member.role == "owner"


def get_identity(
    db: Session = Depends(get_db),
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    authorization: str | None = Header(default=None),
) -> Identity:
    user = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        user = db.scalar(select(User).where(User.api_token == token))
    if user is None and x_user_id:
        user = db.get(User, x_user_id)
    if user is None and settings.demo_mode:
        user = db.scalar(select(User).where(User.email == settings.default_user_email))
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail={"code": "unauthenticated", "message_ka": "მომხმარებელი ვერ დადგინდა."})
    member = db.scalar(select(FamilyMember).where(FamilyMember.user_id == user.id))
    if not member:
        raise HTTPException(status_code=403, detail={"code": "no_family", "message_ka": "მომხმარებელს ოჯახი არ აქვს."})
    return Identity(user=user, family_id=member.family_id, member=member)
