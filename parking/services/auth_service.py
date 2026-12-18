from __future__ import annotations

from ..models import User
from ..repositories import Repository
from .errors import NotFoundError, PermissionDenied, ValidationError
from .external import PasswordHasher


class AuthService:
    """FR-01: authenticates members (Campus SSO, simulated by local credentials) and staff (local accounts),
    and restricts functions by role. Visitors never log in."""

    def __init__(self, users: Repository[User], hasher: PasswordHasher):
        self._users = users
        self._hasher = hasher

    def login(self, email: str, password: str) -> User:
        user = self.find_by_email(email)
        if user is None or not user.login(password, self._hasher):
            raise ValidationError("Wrong email or password")
        return user

    def find_by_email(self, email: str) -> User | None:
        email = (email or "").strip().lower()
        return self._users.first(lambda u: u.email == email)

    def get(self, user_id: str) -> User:
        user = self._users.get(user_id)
        if user is None:
            raise NotFoundError("User not found")
        return user

    def add_user(self, user: User) -> User:
        if self.find_by_email(user.email):
            raise ValidationError("An account with this email already exists")
        return self._users.add(user)

    def hash_password(self, password: str) -> str:
        return self._hasher.hash(password)


def require_role(user: User | None, *roles: str) -> User:
    """Role-based access control used by services and controllers (FR-01)."""
    if user is None:
        raise PermissionDenied("Please log in")
    if user.get_role() not in roles:
        raise PermissionDenied("Access denied: your role cannot use this function")
    return user
