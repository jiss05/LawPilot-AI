"""Registration retries: an unverified account can register again."""

import uuid

import pytest

from app.core.security import verify_password
from app.models.role import Role
from app.models.user_role import UserRole
from app.schemas.auth import UserRegister
from app.services.auth_service import register_user


def _roles(db):
    for code in ("CLIENT", "LAWYER", "JUDGE"):
        if db.query(Role).filter(Role.code == code).one_or_none() is None:
            db.add(Role(id=uuid.uuid4(), code=code))
    db.flush()


def _form(email, pid="LAWYER00009", password="FirstPass123", name="Akhil"):
    return UserRegister(display_name=name, email=email, password=password,
                        requested_role="LAWYER", professional_id=pid)


def test_unverified_account_can_register_again(db):
    _roles(db)
    email = f"retry-{uuid.uuid4().hex[:6]}@example.com"
    first = register_user(db, _form(email))
    again = register_user(db, _form(email, password="SecondPass123", name="Akhil Saji"))
    assert again.id == first.id
    assert again.display_name == "Akhil Saji"
    assert verify_password("SecondPass123", again.password_hash)
    assert again.email_verified is False
    assert db.query(UserRole).filter(UserRole.user_id == again.id).count() == 1


def test_verified_account_still_rejected(db):
    _roles(db)
    email = f"taken-{uuid.uuid4().hex[:6]}@example.com"
    user = register_user(db, _form(email, pid="LAWYER00010"))
    user.email_verified = True
    user.is_active = True
    db.commit()
    with pytest.raises(ValueError, match="already exists"):
        register_user(db, _form(email, pid="LAWYER00011"))


def test_professional_id_of_another_user_still_rejected(db):
    _roles(db)
    register_user(db, _form(f"a-{uuid.uuid4().hex[:6]}@example.com", pid="LAWYER00012"))
    with pytest.raises(ValueError, match="professional ID"):
        register_user(db, _form(f"b-{uuid.uuid4().hex[:6]}@example.com", pid="LAWYER00012"))
