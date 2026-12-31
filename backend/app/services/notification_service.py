"""Tells people that something they work on changed.

`notify` adds rows inside the caller's transaction, so a notification exists exactly when the change does. The person
who made the change isn't told about it. Titles hold a number and what happened, never what someone wrote.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Select, func, select, update
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal
from app.models import Member, Notification, User
from app.models.enums import Role
from app.schemas.notification import MarkReadRequest, NotificationList, NotificationOut
from app.services.audit_service import AuditActor

LIST_SIZE = 30


# --- who to tell ---

def member(member_id: UUID) -> Select:
    return select(User.id).join(Member, Member.user_id == User.id).where(Member.id == member_id)


def clinic(organization_id: UUID | None) -> Select:
    return select(User.id).where(User.role == Role.PROVIDER.value, User.organization_id == organization_id)


def staff(role: Role) -> Select:
    return select(User.id).where(User.role == role.value)


def person(user_id: UUID | None) -> Select:
    return select(User.id).where(User.id == user_id)


def notify(db: Session, actor: AuditActor, audience: Select, kind: str, title: str, link: str,
           *, but_not: UUID | None = None) -> None:
    people = audience.where(User.account_status == "ACTIVE", User.id != actor.user_id)
    db.add_all(Notification(user_id=user_id, kind=kind, title=title[:200], link=link)
               for user_id in db.scalars(people) if user_id != but_not)


# --- the signed-in user's own ---

def list_mine(db: Session, principal: Principal) -> NotificationList:
    mine = Notification.user_id == principal.user_id
    rows = db.scalars(select(Notification).where(mine).order_by(Notification.created_at.desc(), Notification.id)
                      .limit(LIST_SIZE))
    unread = db.scalar(select(func.count()).select_from(Notification).where(mine, Notification.read_at.is_(None)))
    return NotificationList(unread_count=unread or 0, items=[
        NotificationOut(notification_id=n.id, kind=n.kind, title=n.title, link=n.link, read=n.read_at is not None,
                        created_at=n.created_at) for n in rows])


def mark_read(db: Session, principal: Principal, body: MarkReadRequest) -> NotificationList:
    change = update(Notification).where(Notification.user_id == principal.user_id, Notification.read_at.is_(None))
    if not body.all:
        change = change.where(Notification.id.in_(body.notification_ids))  # someone else's id changes nothing
    db.execute(change.values(read_at=datetime.now(UTC)))
    db.commit()
    return list_mine(db, principal)
