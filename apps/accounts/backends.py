from django.contrib.auth.backends import ModelBackend

from .models import ApprovalStatus


class ApprovedModelBackend(ModelBackend):
    """Block unapproved students and deactivated staff from authenticating."""

    def user_can_authenticate(self, user):
        if not super().user_can_authenticate(user):
            return False
        if getattr(user, "role", None) == "student":
            return user.approval_status == ApprovalStatus.APPROVED
        return True
