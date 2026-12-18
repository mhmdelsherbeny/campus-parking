from ..models.entity import DomainError


class ValidationError(DomainError):
    """Input or business-rule failure; the message is shown to the user."""


class NotFoundError(DomainError):
    pass


class PermissionDenied(DomainError):
    pass


class PaymentFailed(DomainError):
    pass
