"""Permanently remove a user and everything that belongs only to them.

What is deleted (the user's own data):
  - the account, its roles and email codes
  - their chat conversations, messages, citations and feedback
  - matters they own, with every draft, draft version and member in them
  - drafts they own in other people's matters
  - their membership of other people's matters

What is kept (records other people or the system rely on):
  - audit events: the actor is cleared (shown as a deleted user)
  - approvals on other people's drafts: the approver is cleared
  - edits to other people's drafts, law documents they uploaded, ingestion
    jobs and evaluation sets they started: attributed to the admin who
    removed the account, so those records stay valid

The deletion runs in one transaction: either everything goes, or nothing.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent
from app.models.citation import Citation
from app.models.conversation import Conversation
from app.models.draft_document import DraftDocument
from app.models.draft_version import DraftVersion
from app.models.email_otp import EmailOTP
from app.models.evaluation_set import EvaluationSet
from app.models.feedback import Feedback
from app.models.ingestion_job import IngestionJob
from app.models.knowledge_document import KnowledgeDocument
from app.models.matter import Matter
from app.models.matter_member import MatterMember
from app.models.message import Message
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole


class UserDeletionError(ValueError):
    """The deletion is not allowed (self-deletion, last admin, unknown user)."""


@dataclass
class DeletionSummary:
    user_id: str
    roles: list[str]
    deleted: dict[str, int] = field(default_factory=dict)
    reassigned: dict[str, int] = field(default_factory=dict)


def _roles_of(db: Session, user_id: uuid.UUID) -> list[str]:
    return list(db.scalars(
        select(Role.code).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)
    ))


def _count(result) -> int:
    return max(result.rowcount or 0, 0)


def delete_user_permanently(db: Session, *, target_id: uuid.UUID, admin: User) -> DeletionSummary:
    target = db.get(User, target_id)
    if target is None:
        raise UserDeletionError("User not found.")
    if target.id == admin.id:
        raise UserDeletionError("You cannot remove your own account.")

    roles = _roles_of(db, target.id)
    if "ADMIN" in roles:
        admins = db.scalar(
            select(func.count(func.distinct(UserRole.user_id)))
            .join(Role, Role.id == UserRole.role_id)
            .where(Role.code == "ADMIN")
        ) or 0
        if admins <= 1:
            raise UserDeletionError("The last administrator cannot be removed.")

    uid, aid = target.id, admin.id
    s = DeletionSummary(user_id=str(uid), roles=roles)
    d, r = s.deleted, s.reassigned

    try:
        # 1. Chats: citations and feedback point at messages, so they go first.
        conv_ids = select(Conversation.id).where(Conversation.owner_user_id == uid)
        msg_ids = select(Message.id).where(Message.conversation_id.in_(conv_ids))
        d["citations"] = _count(db.execute(delete(Citation).where(Citation.message_id.in_(msg_ids))))
        d["feedback"] = _count(db.execute(delete(Feedback).where(
            (Feedback.message_id.in_(msg_ids)) | (Feedback.user_id == uid))))
        d["messages"] = _count(db.execute(delete(Message).where(Message.conversation_id.in_(conv_ids))))
        d["conversations"] = _count(db.execute(delete(Conversation).where(Conversation.owner_user_id == uid)))

        # 2. Matters they own, with everything inside them.
        matter_ids = list(db.scalars(select(Matter.id).where(Matter.owner_user_id == uid)))
        own_draft_ids = list(db.scalars(select(DraftDocument.id).where(
            (DraftDocument.matter_id.in_(matter_ids)) | (DraftDocument.owner_user_id == uid))))
        d["draft_versions"] = _count(db.execute(delete(DraftVersion).where(DraftVersion.draft_id.in_(own_draft_ids))))
        d["drafts"] = _count(db.execute(delete(DraftDocument).where(DraftDocument.id.in_(own_draft_ids))))
        db.execute(update(Conversation).where(Conversation.matter_id.in_(matter_ids)).values(matter_id=None))
        db.execute(delete(MatterMember).where(MatterMember.matter_id.in_(matter_ids)))
        d["matters"] = _count(db.execute(delete(Matter).where(Matter.id.in_(matter_ids))))

        # 3. Their place in other people's matters and drafts.
        d["matter_memberships"] = _count(db.execute(delete(MatterMember).where(MatterMember.user_id == uid)))
        db.execute(update(MatterMember).where(MatterMember.granted_by == uid).values(granted_by=None))
        r["draft_approvals_cleared"] = _count(db.execute(
            update(DraftDocument).where(DraftDocument.approved_by_user_id == uid).values(approved_by_user_id=None)))
        r["draft_edits"] = _count(db.execute(
            update(DraftVersion).where(DraftVersion.edited_by_user_id == uid).values(edited_by_user_id=aid)))

        # 4. System records that must keep an owner.
        r["law_documents"] = _count(db.execute(
            update(KnowledgeDocument).where(KnowledgeDocument.uploaded_by == uid).values(uploaded_by=aid)))
        r["ingestion_jobs"] = _count(db.execute(
            update(IngestionJob).where(IngestionJob.initiated_by == uid).values(initiated_by=aid)))
        r["evaluation_sets"] = _count(db.execute(
            update(EvaluationSet).where(EvaluationSet.created_by == uid).values(created_by=aid)))
        r["audit_events_anonymised"] = _count(db.execute(
            update(AuditEvent).where(AuditEvent.actor_user_id == uid).values(actor_user_id=None)))
        db.execute(update(UserRole).where(UserRole.assigned_by == uid).values(assigned_by=None))

        # 5. The account itself.
        db.execute(delete(EmailOTP).where(EmailOTP.user_id == uid))
        db.execute(delete(UserRole).where(UserRole.user_id == uid))
        db.expunge(target)
        d["users"] = _count(db.execute(delete(User).where(User.id == uid)))
        db.flush()
    except Exception:
        db.rollback()
        raise
    return s
