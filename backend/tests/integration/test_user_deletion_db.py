"""Admin permanently removes a user: their data goes, shared records stay valid."""

import uuid

import pytest

from app.models.audit_event import AuditEvent
from app.models.conversation import Conversation
from app.models.draft_document import DraftDocument
from app.models.draft_version import DraftVersion
from app.models.feedback import Feedback
from app.models.matter import Matter
from app.models.matter_member import MatterMember
from app.models.message import Message
from app.models.user import User
from app.models.user_role import UserRole
from app.services.user_deletion import UserDeletionError, delete_user_permanently

from tests.integration.helpers import make_user


def _draft(db, matter, owner, editor=None):
    d = DraftDocument(id=uuid.uuid4(), matter_id=matter.id, owner_user_id=owner.id, title="Notice",
                      content="text", citations=[], status="draft", version=1)
    db.add(d); db.flush()
    db.add(DraftVersion(id=uuid.uuid4(), draft_id=d.id, version=1, title="Notice", content="text",
                        edited_by_user_id=(editor or owner).id))
    db.flush()
    return d


def test_remove_lawyer_deletes_own_data_and_keeps_shared_records(db):
    admin = make_user(db, "ADMIN")
    gone = make_user(db, "LAWYER")
    colleague = make_user(db, "LAWYER")

    # The lawyer's chat, with feedback.
    conv = Conversation(id=uuid.uuid4(), owner_user_id=gone.id, role_context="LAWYER")
    db.add(conv); db.flush()
    msg = Message(id=uuid.uuid4(), conversation_id=conv.id, sender_type="assistant", content="hi", status="completed")
    db.add(msg); db.flush()
    db.add(Feedback(id=uuid.uuid4(), user_id=gone.id, message_id=msg.id, rating=1)); db.flush()

    # A matter they own, shared with the colleague.
    own = Matter(id=uuid.uuid4(), title="Own matter", owner_user_id=gone.id)
    db.add(own); db.flush()
    db.add(MatterMember(matter_id=own.id, user_id=colleague.id, permission="review", granted_by=gone.id))
    own_draft = _draft(db, own, gone)

    # The colleague's matter, where the removed lawyer is a reviewer who edited and approved a draft.
    theirs = Matter(id=uuid.uuid4(), title="Colleague matter", owner_user_id=colleague.id)
    db.add(theirs); db.flush()
    db.add(MatterMember(matter_id=theirs.id, user_id=gone.id, permission="review", granted_by=colleague.id))
    kept = _draft(db, theirs, colleague, editor=gone)
    kept.approved_by_user_id = gone.id
    db.add(AuditEvent(actor_user_id=gone.id, action="draft.approved", target_type="draft_document", target_id=kept.id))
    db.flush()

    summary = delete_user_permanently(db, target_id=gone.id, admin=admin)
    db.commit()
    db.expire_all()

    assert db.get(User, gone.id) is None
    assert db.query(UserRole).filter(UserRole.user_id == gone.id).count() == 0
    assert db.get(Conversation, conv.id) is None and db.get(Message, msg.id) is None
    assert db.query(Feedback).filter(Feedback.user_id == gone.id).count() == 0
    assert db.get(Matter, own.id) is None and db.get(DraftDocument, own_draft.id) is None
    # The colleague keeps their matter and draft, with the links cleaned up.
    assert db.get(Matter, theirs.id) is not None
    kept_now = db.get(DraftDocument, kept.id)
    assert kept_now is not None and kept_now.approved_by_user_id is None
    assert db.query(DraftVersion).filter(DraftVersion.draft_id == kept.id).one().edited_by_user_id == admin.id
    assert db.query(MatterMember).filter(MatterMember.user_id == gone.id).count() == 0
    assert db.query(AuditEvent).filter(AuditEvent.actor_user_id == gone.id).count() == 0
    assert db.get(User, colleague.id) is not None
    assert summary.deleted["matters"] == 1 and summary.deleted["conversations"] == 1


def test_admin_cannot_remove_self(db):
    admin = make_user(db, "ADMIN")
    with pytest.raises(UserDeletionError, match="your own account"):
        delete_user_permanently(db, target_id=admin.id, admin=admin)


def test_last_admin_cannot_be_removed(db):
    only_admin = make_user(db, "ADMIN")
    from app.models.role import Role
    # Make sure no other admin exists in this transaction's view.
    others = (db.query(UserRole).join(Role, Role.id == UserRole.role_id)
              .filter(Role.code == "ADMIN", UserRole.user_id != only_admin.id).count())
    if others:
        pytest.skip("database already has other admins")
    acting = make_user(db, "LAWYER")  # the guard is on the target, not the actor's role
    with pytest.raises(UserDeletionError, match="last administrator"):
        delete_user_permanently(db, target_id=only_admin.id, admin=acting)


def test_unknown_user(db):
    admin = make_user(db, "ADMIN")
    with pytest.raises(UserDeletionError, match="not found"):
        delete_user_permanently(db, target_id=uuid.uuid4(), admin=admin)
