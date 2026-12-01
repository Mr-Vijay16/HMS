from .models import Notification, StudentAccount


def hms_globals(request):
    """Values needed by master.html on every page (bell count, role, etc.)."""
    user = getattr(request, "user", None)
    ctx = {"role": None, "unread_count": 0, "pending_registrations": 0, "display_name": ""}
    if not user or not user.is_authenticated:
        return ctx
    if user.is_staff:
        ctx["role"] = "admin"
        ctx["display_name"] = user.get_full_name() or user.username
        ctx["unread_count"] = Notification.objects.filter(for_admin=True, is_read=False).count()
        ctx["pending_registrations"] = StudentAccount.objects.filter(
            approval_status=StudentAccount.PENDING
        ).count()
    else:
        account = getattr(user, "student_account", None)
        if account and account.approval_status == StudentAccount.APPROVED:
            ctx["role"] = "student"
            ctx["display_name"] = account.student.student_name
            ctx["unread_count"] = Notification.objects.filter(
                student_account=account, for_admin=False, is_read=False
            ).count()
    return ctx
