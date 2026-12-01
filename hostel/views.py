import io
from datetime import datetime
from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Prefetch, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import (
    AdminProfileForm, AllocationForm, ComplaintForm, ComplaintStatusForm, FeeForm, LoginForm,
    ReportForm, RoomForm, SignupForm, StudentForm, StudentProfileForm, StyledPasswordChangeForm,
)
from .models import (
    Complaint, Fee, Notification, Room, RoomAllocation, Student, StudentAccount,
    notify_admin, notify_student,
)

PER_PAGE = 10


# ==========================================================================
# Access-control decorators (server-side; never rely on hidden buttons)
# ==========================================================================
def _approved_account(user):
    acct = getattr(user, "student_account", None)
    return acct if acct is not None and acct.approval_status == StudentAccount.APPROVED else None


def admin_required(view):
    """Only logged-in staff users."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse("admin_login"))
        if not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def student_required(view):
    """Only logged-in, APPROVED students. Sets request.student / request.student_account."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if request.user.is_staff:
            return redirect("admin_dashboard")
        acct = _approved_account(request.user)
        if acct is None:
            logout(request)
            messages.warning(request, "Your account is not approved for student services.")
            return redirect("login")
        request.student_account = acct
        request.student = acct.student
        return view(request, *args, **kwargs)
    return wrapper


def any_role_required(view):
    """Admin OR approved student (used by pages both roles can open)."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if request.user.is_staff:
            request.student = request.student_account = None
            return view(request, *args, **kwargs)
        acct = _approved_account(request.user)
        if acct is None:
            logout(request)
            messages.warning(request, "Your account is not approved for student services.")
            return redirect("login")
        request.student_account = acct
        request.student = acct.student
        return view(request, *args, **kwargs)
    return wrapper


def safe_next(request, default):
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return redirect(nxt)
    return redirect(default)


def paginate(request, queryset, per_page=PER_PAGE):
    paginator = Paginator(queryset, per_page)
    page = paginator.get_page(request.GET.get("page"))
    page.elided = list(paginator.get_elided_page_range(page.number, on_each_side=1, on_ends=1))
    params = request.GET.copy()
    params.pop("page", None)
    return page, params.urlencode()


def render_form(request, form, template, title, back_url, icon="bi-pencil-square", submit="Save"):
    return render(request, template, {
        "form": form, "page_title": title, "back_url": back_url, "icon": icon, "submit_label": submit,
    })


def confirm_delete(request, label, warning, back_url, action_label="Delete"):
    return render(request, "confirm_delete.html", {
        "label": label, "warning": warning, "back_url": back_url, "action_label": action_label,
    })


# ==========================================================================
# Public / authentication
# ==========================================================================
def homepage(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "homepage.html")


def login_view(request, role="student"):
    """One view, two pages: /login/ (students) and /admin-login/ (admins)."""
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = authenticate(
            request, username=form.cleaned_data["username"].strip(), password=form.cleaned_data["password"]
        )
        if user is None:
            messages.error(request, "Invalid username or password.")
        elif role == "admin":
            if user.is_staff:
                login(request, user)
                return _after_login(request, "admin_dashboard")
            messages.error(request, "This is not an administrator account. Please use Student Login.")
        elif user.is_staff:
            messages.error(request, "Administrators must sign in from the Admin Login page.")
        else:
            acct = getattr(user, "student_account", None)
            if acct is None:
                messages.error(request, "This account is not linked to a student record.")
            elif acct.approval_status == StudentAccount.PENDING:
                messages.warning(request, "Your registration is still pending admin approval.")
            elif acct.approval_status == StudentAccount.REJECTED:
                messages.error(request, "Your registration was rejected. Please contact the hostel office.")
            else:
                login(request, user)
                return _after_login(request, "student_dashboard")
    return render(request, "login.html", {"form": form, "role_mode": role})


def _after_login(request, default):
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return redirect(nxt)
    return redirect(default)


def signup_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Registration submitted. You can log in once the admin approves it.")
        return redirect("login")
    return render(request, "signup.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect("login")


def dashboard(request):
    if not request.user.is_authenticated:
        return redirect("login")
    return redirect("admin_dashboard" if request.user.is_staff else "student_dashboard")


# ==========================================================================
# Dashboards
# ==========================================================================
@admin_required
def admin_dashboard(request):
    rooms = Room.objects.aggregate(total=Sum("total_beds"), free=Sum("available_beds"))
    total_beds, free_beds = rooms["total"] or 0, rooms["free"] or 0
    fees = Fee.objects.aggregate(collected=Sum("amount", filter=Q(status=Fee.PAID)))
    ctx = {
        "total_students": Student.objects.count(),
        "total_rooms": Room.objects.count(),
        "available_beds": free_beds,
        "total_beds": total_beds,
        "occupied_beds": total_beds - free_beds,
        "total_allocations": RoomAllocation.objects.count(),
        "total_complaints": Complaint.objects.count(),
        "pending_complaints": Complaint.objects.filter(status=Complaint.PENDING).count(),
        "fees_collected": fees["collected"] or 0,
        "fees_paid": Fee.objects.filter(status=Fee.PAID).count(),
        "fees_pending": Fee.objects.filter(status=Fee.PENDING).count(),
        "recent_registrations": StudentAccount.objects.select_related("student", "user").order_by("-id")[:5],
        "recent_complaints": Complaint.objects.select_related("student")[:5],
    }
    return render(request, "admin_dashboard.html", ctx)


@student_required
def student_dashboard(request):
    s = request.student
    rooms = Room.objects.aggregate(free=Sum("available_beds"))
    ctx = {
        "student": s,
        "total_rooms": Room.objects.count(),
        "available_beds": rooms["free"] or 0,
        "my_complaints": s.complaints.count(),
        "pending_complaints": s.complaints.filter(status=Complaint.PENDING).count(),
        "allocation": s.current_allocation,
        "fee_due": s.fees.filter(status=Fee.PENDING).aggregate(t=Sum("amount"))["t"] or 0,
        "fee_due_count": s.fees.filter(status=Fee.PENDING).count(),
    }
    return render(request, "student_dashboard.html", ctx)


# ==========================================================================
# Students (admin)
# ==========================================================================
@admin_required
def student_list(request):
    qs = Student.objects.all()
    q = request.GET.get("q", "").strip()
    course = request.GET.get("course", "")
    year = request.GET.get("year", "")
    if q:
        qs = qs.filter(Q(student_name__icontains=q) | Q(student_id__icontains=q))
    if course:
        qs = qs.filter(course=course)
    if year.isdigit():
        qs = qs.filter(year=int(year))
    page, querystring = paginate(request, qs)
    return render(request, "student_list.html", {
        "page": page, "qs": querystring, "q": q, "course": course, "year": year,
        "courses": Student.objects.order_by("course").values_list("course", flat=True).distinct(),
        "years": Student.objects.order_by("year").values_list("year", flat=True).distinct(),
    })


@admin_required
def add_student(request):
    form = StudentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        s = form.save()
        messages.success(request, f"Student {s.student_id} added.")
        return redirect("student_list")
    return render_form(request, form, "add_student.html", "Add Student", "student_list", "bi-person-plus", "Add Student")


@admin_required
def student_search(request):
    """JSON for the live student search box (admin only, session auth, GET)."""
    q = request.GET.get("q", "").strip()
    qs = Student.objects.all()
    if q:
        qs = qs.filter(Q(student_name__icontains=q) | Q(student_id__icontains=q))
    if request.GET.get("available"):  # only students without a room (plus the one currently selected)
        current = request.GET.get("current", "")
        cond = Q(allocations__isnull=True)
        if current.isdigit():
            cond |= Q(pk=int(current))
        qs = qs.filter(cond).distinct()
    results = [{"id": s.pk, "label": str(s)} for s in qs.order_by("student_id")[:8]]
    return JsonResponse({"results": results})


@admin_required
def student_details(request, pk):
    s = get_object_or_404(Student, pk=pk)
    return render(request, "student_details.html", {
        "s": s,
        "allocation": s.current_allocation,
        "account": getattr(s, "account", None),
        "fees": s.fees.all()[:5],
        "complaints": s.complaints.all()[:5],
    })


@admin_required
def update_student(request, pk):
    s = get_object_or_404(Student, pk=pk)
    form = StudentForm(request.POST or None, instance=s)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Student updated.")
        return redirect("student_details", pk=s.pk)
    return render_form(request, form, "update_student.html", f"Update Student - {s.student_id}", "student_list")


@admin_required
def delete_student(request, pk):
    s = get_object_or_404(Student, pk=pk)
    if request.method == "POST":
        with transaction.atomic():
            acct = getattr(s, "account", None)
            user = acct.user if acct else None
            s.delete()  # cascades fees, complaints, allocations (beds are released by a signal)
            if user:
                user.delete()
        messages.success(request, "Student and related records deleted.")
        return redirect("student_list")
    return confirm_delete(request, str(s),
                          "Their allocation, fees, complaints and login account will also be removed.",
                          "student_list")


# ==========================================================================
# Registrations (admin)
# ==========================================================================
@admin_required
def registration_list(request):
    status = request.GET.get("status", StudentAccount.PENDING)
    qs = StudentAccount.objects.select_related("student", "user").order_by("-id")
    if status in dict(StudentAccount.STATUS_CHOICES):
        qs = qs.filter(approval_status=status)
    page, querystring = paginate(request, qs)
    return render(request, "registration_list.html", {"page": page, "qs": querystring, "status": status})


@admin_required
@require_POST
def registration_action(request, pk, action):
    acct = get_object_or_404(StudentAccount.objects.select_related("student"), pk=pk)
    if action == "approve":
        new, verb = StudentAccount.APPROVED, "approved"
    elif action == "reject":
        new, verb = StudentAccount.REJECTED, "rejected"
    else:
        raise PermissionDenied
    if acct.approval_status != new:
        acct.approval_status = new
        acct.save(update_fields=["approval_status"])
        notify_student(Notification.REGISTRATION, f"Registration {verb}",
                       f"Your hostel registration has been {verb} by the admin.", acct)
        Notification.objects.filter(
            for_admin=True, notification_type=Notification.REGISTRATION, student_account=acct
        ).update(is_read=True)
        messages.success(request, f"{acct.student.student_name}'s registration {verb}.")
    return safe_next(request, "registration_list")


# ==========================================================================
# Rooms
# ==========================================================================
@any_role_required
def room_list(request):
    qs = Room.objects.all()
    q = request.GET.get("q", "").strip()
    rtype = request.GET.get("room_type", "")
    floor = request.GET.get("floor", "")
    if q:
        qs = qs.filter(room_number__icontains=q)
    if rtype in dict(Room.TYPE_CHOICES):
        qs = qs.filter(room_type=rtype)
    if floor.lstrip("-").isdigit():
        qs = qs.filter(floor_number=int(floor))
    page, querystring = paginate(request, qs)
    return render(request, "room_list.html", {
        "page": page, "qs": querystring, "q": q, "room_type": rtype, "floor": floor,
        "floors": Room.objects.order_by("floor_number").values_list("floor_number", flat=True).distinct(),
        "types": Room.TYPE_CHOICES,
    })


@any_role_required
def room_details(request, pk):
    room = get_object_or_404(Room, pk=pk)
    ctx = {"room": room}
    if request.user.is_staff:  # occupant names are admin-only (privacy)
        ctx["allocations"] = room.allocations.select_related("student")
    elif request.student.current_allocation and request.student.current_allocation.room_id == room.pk:
        ctx["is_my_room"] = True
    return render(request, "room_details.html", ctx)


@admin_required
def add_room(request):
    form = RoomForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Room added.")
        return redirect("room_list")
    return render_form(request, form, "add_room.html", "Add Room", "room_list", "bi-door-open", "Add Room")


@admin_required
def update_room(request, pk):
    room = get_object_or_404(Room, pk=pk)
    form = RoomForm(request.POST or None, instance=room)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Room updated. Available beds were recalculated.")
        return redirect("room_details", pk=room.pk)
    return render_form(request, form, "update_room.html", f"Update Room {room.room_number}", "room_list")


@admin_required
def delete_room(request, pk):
    room = get_object_or_404(Room, pk=pk)
    count = room.allocations.count()
    if count:
        messages.error(request, f"Room {room.room_number} has {count} active allocation(s). Remove or move them first.")
        return redirect("room_details", pk=room.pk)
    if request.method == "POST":
        room.delete()
        messages.success(request, "Room deleted.")
        return redirect("room_list")
    return confirm_delete(request, str(room), "This cannot be undone.", "room_list")


# ==========================================================================
# Allocations (admin)
# ==========================================================================
@admin_required
def allocation_list(request):
    q = request.GET.get("q", "").strip()
    rooms = Room.objects.filter(allocations__isnull=False)
    if q:
        rooms = rooms.filter(
            Q(room_number__icontains=q)
            | Q(allocations__student__student_name__icontains=q)
            | Q(allocations__student__student_id__icontains=q)
        )
    rooms = rooms.distinct().prefetch_related(
        Prefetch("allocations", queryset=RoomAllocation.objects.select_related("student").order_by("student__student_id"))
    )
    page, querystring = paginate(request, rooms, 6)
    return render(request, "allocation_list.html", {"page": page, "qs": querystring, "q": q})


@admin_required
def allocate_room(request):
    form = AllocationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            form.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Room allocated.")
            return redirect("allocation_list")
    if not Room.objects.filter(available_beds__gt=0).exists():
        messages.warning(request, "No rooms with free beds are available.")
    return render_form(request, form, "allocate_room.html", "Allocate Room", "allocation_list", "bi-key", "Allocate")


@admin_required
def allocation_details(request, pk):
    return render(request, "allocation_details.html", {
        "a": get_object_or_404(RoomAllocation.objects.select_related("student", "room"), pk=pk)
    })


@admin_required
def update_allocation(request, pk):
    alloc = get_object_or_404(RoomAllocation, pk=pk)
    form = AllocationForm(request.POST or None, instance=alloc)
    if request.method == "POST" and form.is_valid():
        try:
            form.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Allocation updated; bed counts adjusted.")
            return redirect("allocation_details", pk=alloc.pk)
    return render_form(request, form, "update_allocation.html", "Update Allocation", "allocation_list")


@admin_required
def delete_allocation(request, pk):
    alloc = get_object_or_404(RoomAllocation.objects.select_related("student", "room"), pk=pk)
    if request.method == "POST":
        alloc.delete()  # signal frees the bed
        messages.success(request, "Allocation removed and bed released.")
        return redirect("allocation_list")
    return confirm_delete(request, f"{alloc.student.student_id} in room {alloc.room.room_number}",
                          "The bed will become available again.", "allocation_list", "Remove")


# ==========================================================================
# Fees
# ==========================================================================
@any_role_required
def fee_list(request):
    qs = Fee.objects.select_related("student")
    if not request.user.is_staff:
        qs = qs.filter(student=request.student)  # ownership
    status = request.GET.get("status", "")
    if status in dict(Fee.STATUS_CHOICES):
        qs = qs.filter(status=status)
    q = request.GET.get("q", "").strip() if request.user.is_staff else ""
    if q:
        qs = qs.filter(Q(student__student_name__icontains=q) | Q(student__student_id__icontains=q))
    d_from, d_to = parse_date(request.GET.get("from", "")), parse_date(request.GET.get("to", ""))
    if d_from:
        qs = qs.filter(payment_date__gte=d_from)
    if d_to:
        qs = qs.filter(payment_date__lte=d_to)
    base = Fee.objects.all() if request.user.is_staff else Fee.objects.filter(student=request.student)
    stats = base.aggregate(collected=Sum("amount", filter=Q(status=Fee.PAID)),
                           paid=Count("id", filter=Q(status=Fee.PAID)),
                           pending=Count("id", filter=Q(status=Fee.PENDING)))
    page, querystring = paginate(request, qs)
    return render(request, "fee_list.html", {
        "page": page, "qs": querystring, "status": status, "q": q, "stats": stats,
        "statuses": Fee.STATUS_CHOICES, "d_from": d_from, "d_to": d_to,
    })


@admin_required
def add_fee(request):
    form = FeeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Fee record added.")
        return redirect("fee_list")
    return render_form(request, form, "add_fee.html", "Add Fee", "fee_list", "bi-cash-coin", "Add Fee")


@admin_required
def update_fee(request, pk):
    fee = get_object_or_404(Fee, pk=pk)
    form = FeeForm(request.POST or None, instance=fee)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Fee record updated.")
        return redirect("fee_list")
    return render_form(request, form, "update_fee.html", "Update Fee", "fee_list")


@admin_required
@require_POST
def mark_fee_paid(request, pk):
    fee = get_object_or_404(Fee, pk=pk)
    if fee.status != Fee.PAID:
        fee.status = Fee.PAID
        fee.payment_date = timezone.localdate()
        fee.save()
        messages.success(request, f"Fee of {fee.amount} for {fee.student.student_id} marked as paid.")
    return safe_next(request, "fee_list")


@admin_required
def delete_fee(request, pk):
    fee = get_object_or_404(Fee.objects.select_related("student"), pk=pk)
    if request.method == "POST":
        fee.delete()
        messages.success(request, "Fee record deleted.")
        return redirect("fee_list")
    return confirm_delete(request, f"fee of {fee.amount} for {fee.student.student_id}", "This cannot be undone.", "fee_list")


# ==========================================================================
# Complaints
# ==========================================================================
@any_role_required
def complaint_list(request):
    qs = Complaint.objects.select_related("student")
    if not request.user.is_staff:
        qs = qs.filter(student=request.student)  # ownership
    status = request.GET.get("status", "")
    if status in dict(Complaint.STATUS_CHOICES):
        qs = qs.filter(status=status)
    q = request.GET.get("q", "").strip() if request.user.is_staff else ""
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(student__student_name__icontains=q) | Q(student__student_id__icontains=q))
    page, querystring = paginate(request, qs)
    return render(request, "complaint_list.html", {
        "page": page, "qs": querystring, "status": status, "q": q, "statuses": Complaint.STATUS_CHOICES,
    })


@student_required
def add_complaint(request):
    form = ComplaintForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        c = form.save(commit=False)
        c.student = request.student
        c.save()
        notify_admin(Notification.COMPLAINT, "New complaint",
                     f"{request.student.student_name} ({request.student.student_id}) raised: {c.title}",
                     account=request.student_account, complaint=c)
        messages.success(request, "Complaint submitted.")
        return redirect("complaint_details", pk=c.pk)
    return render_form(request, form, "add_complaint.html", "Raise Complaint", "complaint_list", "bi-chat-left-text", "Submit")


@any_role_required
def complaint_details(request, pk):
    qs = Complaint.objects.select_related("student")
    if not request.user.is_staff:
        qs = qs.filter(student=request.student)  # another student's id -> 404
    return render(request, "complaint_details.html", {"c": get_object_or_404(qs, pk=pk)})


@admin_required
def update_complaint(request, pk):
    c = get_object_or_404(Complaint.objects.select_related("student"), pk=pk)
    old = c.status
    form = ComplaintStatusForm(request.POST or None, instance=c)
    if request.method == "POST" and form.is_valid():
        c = form.save()
        if c.status != old:
            acct = getattr(c.student, "account", None)
            if acct:
                notify_student(Notification.COMPLAINT, "Complaint status updated",
                               f'Your complaint "{c.title}" is now {c.status}.', acct, complaint=c)
            messages.success(request, f"Status changed to {c.status}.")
        else:
            messages.info(request, "Status unchanged.")
        return redirect("complaint_details", pk=c.pk)
    return render(request, "update_complaint.html", {"form": form, "c": c})


@admin_required
def delete_complaint(request, pk):
    c = get_object_or_404(Complaint, pk=pk)
    if request.method == "POST":
        c.delete()
        messages.success(request, "Complaint deleted.")
        return redirect("complaint_list")
    return confirm_delete(request, str(c), "This cannot be undone.", "complaint_list")


@student_required
def withdraw_complaint(request, pk):
    c = get_object_or_404(Complaint, pk=pk, student=request.student)
    if c.status != Complaint.PENDING:
        messages.error(request, "Only pending complaints can be withdrawn.")
        return redirect("complaint_details", pk=c.pk)
    if request.method == "POST":
        c.delete()
        messages.success(request, "Complaint withdrawn.")
        return redirect("complaint_list")
    return confirm_delete(request, str(c), "The admin will no longer see this complaint.", "complaint_list", "Withdraw")


# ==========================================================================
# Notifications
# ==========================================================================
def _notification_qs(request):
    if request.user.is_staff:
        return Notification.objects.filter(for_admin=True)
    return Notification.objects.filter(student_account=request.student_account, for_admin=False)


@any_role_required
def notifications(request):
    qs = _notification_qs(request).select_related("student_account__student", "complaint")
    if request.method == "POST":  # mark read (only inside the user's own queryset)
        if request.POST.get("all"):
            qs.filter(is_read=False).update(is_read=True)
        else:
            qs.filter(pk=request.POST.get("id")).update(is_read=True)
        return safe_next(request, "notifications")
    page, querystring = paginate(request, qs)
    return render(request, "admin_notifications.html", {"page": page, "qs": querystring})


# ==========================================================================
# Profile & password
# ==========================================================================
@any_role_required
def profile(request):
    if request.user.is_staff:
        form = AdminProfileForm(request.POST or None, instance=request.user)
        if request.method == "POST" and form.is_valid():
            form.save()
            messages.success(request, "Profile updated.")
            return redirect("profile")
        return render(request, "admin_profile.html", {"form": form})
    form = StudentProfileForm(request.POST or None, instance=request.student, user=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile updated.")
        return redirect("profile")
    return render(request, "student_profile.html", {"form": form, "student": request.student,
                                                   "allocation": request.student.current_allocation})


@any_role_required
def reset_password(request):
    form = StyledPasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)  # keep the user logged in
        messages.success(request, "Password changed successfully.")
        return redirect("dashboard")
    return render_form(request, form, "reset_password.html", "Reset Password", "dashboard", "bi-shield-lock", "Change Password")


# ==========================================================================
# Reports (admin)
# ==========================================================================
def _d(value):
    return value.strftime("%d-%m-%Y") if value else "Not Paid Yet"


REPORT_META = {
    "students": ("Student Report", ["Student ID", "Student Name", "Email", "Phone Number", "Course", "Year"],
                 [1, 2, 3, 2, 2, 1]),
    "rooms": ("Room Report", ["Room Number", "Room Type", "Floor Number", "Total Beds", "Occupied Beds", "Available Beds"],
              [1, 1, 1, 1, 1, 1]),
    "fees": ("Fee Report", ["Student ID", "Student Name", "Amount", "Payment Date", "Status"], [1, 2, 1, 1, 1]),
    "complaints": ("Complaint Report",
                   ["Complaint ID", "Student ID", "Student Name", "Title", "Description", "Complaint Date", "Status"],
                   [1, 1, 1.5, 2, 4, 1.3, 1.2]),
    "allocations": ("Room Allocation Report", ["Student ID", "Student Name", "Room Number", "Allocation Date"],
                    [1, 2, 1, 1]),
    "pending_fees": ("Pending Fee List", ["Student ID", "Student Name", "Phone Number", "Course", "Amount Due"],
                     [1, 2, 1.5, 1.5, 1]),
}


def build_report(rtype, d_from=None, d_to=None):
    title, headers, weights = REPORT_META[rtype]
    rows = []
    if rtype == "students":
        rows = [[s.student_id, s.student_name, s.email, s.phone_number, s.course, s.year]
                for s in Student.objects.all()]
    elif rtype == "rooms":
        rows = [[r.room_number, r.room_type, r.floor_number, r.total_beds, r.occupied_beds, r.available_beds]
                for r in Room.objects.all()]
    elif rtype == "fees":
        qs = Fee.objects.select_related("student").order_by("student__student_id", "-id")
        if d_from:
            qs = qs.filter(payment_date__gte=d_from)
        if d_to:
            qs = qs.filter(payment_date__lte=d_to)
        rows = [[f.student.student_id, f.student.student_name, f"{f.amount:.2f}", _d(f.payment_date), f.status]
                for f in qs]
    elif rtype == "complaints":
        qs = Complaint.objects.select_related("student").order_by("id")
        if d_from:
            qs = qs.filter(complaint_date__gte=d_from)
        if d_to:
            qs = qs.filter(complaint_date__lte=d_to)
        rows = [[c.pk, c.student.student_id, c.student.student_name, c.title, c.description,
                 _d(c.complaint_date), c.status] for c in qs]
    elif rtype == "pending_fees":
        qs = Fee.objects.filter(status=Fee.PENDING).select_related("student").order_by("student__student_id", "id")
        rows = [[f.student.student_id, f.student.student_name, f.student.phone_number,
                 f.student.course, f"{f.amount:.2f}"] for f in qs]
    elif rtype == "allocations":
        qs = RoomAllocation.objects.select_related("student", "room")
        if d_from:
            qs = qs.filter(allocation_date__gte=d_from)
        if d_to:
            qs = qs.filter(allocation_date__lte=d_to)
        rows = [[a.student.student_id, a.student.student_name, a.room.room_number, _d(a.allocation_date)]
                for a in qs]
    return title, headers, weights, rows


def _period_text(d_from, d_to):
    if d_from or d_to:
        return f"Period: {_d(d_from) if d_from else 'start'} to {_d(d_to) if d_to else 'today'}"
    return "Period: all records"


def excel_response(title, headers, rows, period):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ncol = len(headers)
    ws.append([f"Hostel Management System - {title}"])
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncol)
    ws["A1"].font = Font(bold=True, size=14, color="FFFFFF")
    ws["A1"].fill = PatternFill("solid", fgColor="4058ED")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 26
    ws.append([f"{period}   |   Generated: {timezone.localtime():%d-%m-%Y %H:%M}"])
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncol)
    ws["A2"].font = Font(italic=True, size=9)
    ws.append(headers)
    thin = Side(style="thin", color="BBBBBB")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for cell in ws[3]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="683B91")
        cell.alignment = Alignment(horizontal="center")
        cell.border = border
    for row in rows:
        ws.append(row)
    for r in ws.iter_rows(min_row=4, max_row=ws.max_row):
        for cell in r:
            cell.border = border
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for i in range(1, ncol + 1):
        longest = max([len(str(ws.cell(row=r, column=i).value or "")) for r in range(3, ws.max_row + 1)] + [10])
        ws.column_dimensions[get_column_letter(i)].width = min(longest + 3, 60)
    ws.freeze_panes = "A4"
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(),
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="{title.lower().replace(" ", "_")}.xlsx"'
    return resp


def pdf_response(title, headers, weights, rows, period):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title=title)
    styles = getSampleStyleSheet()
    cell = ParagraphStyle("cell", parent=styles["Normal"], fontSize=8, leading=10)
    head = ParagraphStyle("head", parent=cell, textColor=colors.white, fontName="Helvetica-Bold")
    data = [[Paragraph(escape(h), head) for h in headers]]
    data += [[Paragraph(escape(str(v)), cell) for v in row] for row in rows]
    total = sum(weights)
    widths = [doc.width * w / total for w in weights]
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4058ed")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bbbbbb")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f4fb")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    doc.build([
        Paragraph(f"Hostel Management System - {escape(title)}", styles["Title"]),
        Paragraph(f"{escape(period)} &nbsp;|&nbsp; Generated: {timezone.localtime():%d-%m-%Y %H:%M} "
                  f"&nbsp;|&nbsp; Records: {len(rows)}", styles["Normal"]),
        Spacer(1, 6 * mm), table,
    ])
    resp = HttpResponse(buf.getvalue(), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{title.lower().replace(" ", "_")}.pdf"'
    return resp


@admin_required
def reports(request):
    ctx = {"form": ReportForm(request.GET or None, initial={"report_type": "students"})}
    if request.GET.get("action") in ("generate", "excel", "pdf"):
        form = ReportForm(request.GET)
        ctx["form"] = form
        if form.is_valid():
            d = form.cleaned_data
            title, headers, weights, rows = build_report(d["report_type"], d["from_date"], d["to_date"])
            if d["report_type"] == "pending_fees":
                total = Fee.objects.filter(status=Fee.PENDING).aggregate(t=Sum("amount"))["t"] or 0
                period = f"All pending fees | Total due: Rs. {total:.2f}"
            else:
                period = _period_text(d["from_date"], d["to_date"])
            action = request.GET["action"]
            if action != "generate" and rows:
                if action == "excel":
                    return excel_response(title, headers, rows, period)
                return pdf_response(title, headers, weights, rows, period)
            if action != "generate":
                messages.warning(request, "There is no data for this report, so nothing was downloaded.")
            ctx.update(title=title, headers=headers, rows=rows, period=period, generated=True,
                       date_filtered=d["report_type"] in ("fees", "complaints", "allocations"))
    return render(request, "reports.html", ctx)
