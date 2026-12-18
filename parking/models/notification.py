from __future__ import annotations

from datetime import datetime

from .entity import Entity, iso, new_id, to_dt


class Notification(Entity):
    """Email/SMS message to a user or a visitor contact; channel 'ALERT' goes to Security Staff screens."""

    def __init__(self, recipient: str, channel: str, message: str, sent_at: datetime | None = None,
                 user_id: str | None = None, delivered: bool = False, notification_id: str | None = None):
        self._notification_id = notification_id or new_id("N")
        self.recipient = recipient
        self.channel = channel
        self.message = message
        self.sent_at = sent_at
        self.user_id = user_id
        self.delivered = delivered

    @property
    def id(self) -> str:
        return self._notification_id

    def send(self, sender, now: datetime) -> bool:
        """Delivers through the channel's sender (email/SMS service). Failed sends can be retried later."""
        self.delivered = sender.deliver(self.recipient, self.channel, self.message)
        self.sent_at = now
        return self.delivered

    def to_dict(self) -> dict:
        return {"notification_id": self.id, "recipient": self.recipient, "channel": self.channel,
                "message": self.message, "sent_at": iso(self.sent_at), "user_id": self.user_id,
                "delivered": self.delivered}

    @classmethod
    def from_dict(cls, d: dict) -> "Notification":
        return cls(d["recipient"], d["channel"], d["message"], to_dt(d["sent_at"]), d["user_id"], d["delivered"],
                   d["notification_id"])
