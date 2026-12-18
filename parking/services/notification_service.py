from __future__ import annotations

from ..models import Notification, SecurityOfficer, Administrator, User
from ..repositories import Repository
from .clock import Clock
from .external import MessageSender


class NotificationService:
    """UC-26 Send Notification. Email to members, SMS or email to visitor contacts, screen alerts to Security Staff."""

    def __init__(self, notifications: Repository[Notification], users: Repository[User], sender: MessageSender,
                 clock: Clock):
        self._notifications = notifications
        self._users = users
        self._sender = sender
        self._clock = clock

    def notify_user(self, user: User, message: str) -> Notification:
        return self._send(Notification(user.email, "EMAIL", message, user_id=user.id))

    def notify_contact(self, contact: str, message: str) -> Notification:
        channel = "EMAIL" if "@" in contact else "SMS"
        return self._send(Notification(contact, channel, message))

    def notify_admins(self, message: str) -> None:
        for admin in self._users.find(lambda u: isinstance(u, Administrator)):
            self._send(Notification(admin.email, "EMAIL", message, user_id=admin.id))

    def alert_security(self, message: str) -> None:
        for officer in self._users.find(lambda u: isinstance(u, SecurityOfficer)):
            self._send(Notification(officer.email, "ALERT", message, user_id=officer.id))

    def retry_failed(self) -> int:
        """Messages that failed (UC-07 7a) are sent again later."""
        failed = self._notifications.find(lambda n: not n.delivered)
        for n in failed:
            n.send(self._sender, self._clock.now())
            self._notifications.update(n)
        return len(failed)

    def for_user(self, user_id: str, channel: str | None = None) -> list[Notification]:
        return self._newest_first(
            n for n in self._notifications.all() if n.user_id == user_id and (channel is None or n.channel == channel))

    def outbox(self) -> list[Notification]:
        return self._newest_first(self._notifications.all())

    @staticmethod
    def _newest_first(items) -> list[Notification]:
        """Newest first; messages sent in the same second keep their sending order."""
        indexed = list(enumerate(items))
        return [n for _, n in sorted(indexed, key=lambda p: (p[1].sent_at, p[0]), reverse=True)]

    def _send(self, notification: Notification) -> Notification:
        notification.send(self._sender, self._clock.now())
        return self._notifications.add(notification)
