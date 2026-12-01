from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils.html import format_html

from .models import (
    Complaint, Fee, Notification, Room, RoomAllocation, Student, StudentAccount,
    normalize_student_id, notify_admin,
)


class BootstrapMixin:
    """Adds compact Bootstrap 5 classes to every widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, (forms.Select, forms.SelectMultiple)):
                cls = "form-select form-select-sm"
            elif isinstance(w, forms.CheckboxInput):
                cls = "form-check-input"
            else:
                cls = "form-control form-control-sm"
            w.attrs["class"] = (w.attrs.get("class", "") + " " + cls).strip()


# ------------------------------ auth ---------------------------------------
class LoginForm(BootstrapMixin, forms.Form):
    username = forms.CharField(max_length=150)
    password = forms.CharField(widget=forms.PasswordInput)


class SignupForm(BootstrapMixin, forms.Form):
    username = forms.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
    email = forms.EmailField()
    student_id = forms.CharField(max_length=20, label="Student ID",
                                 help_text="Your ID as registered by the hostel office, e.g. ST001.")
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirm Password", widget=forms.PasswordInput)

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("This username is already taken.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists.")
        return email

    def clean_student_id(self):
        sid = normalize_student_id(self.cleaned_data["student_id"])
        try:
            student = Student.objects.get(student_id=sid)
        except Student.DoesNotExist:
            raise ValidationError("No student record found with this ID. Please contact the hostel office.")
        if StudentAccount.objects.filter(student=student).exists():
            raise ValidationError("An account is already registered for this Student ID.")
        self.student = student
        return sid

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2:
            if p1 != p2:
                self.add_error("password2", "Passwords do not match.")
            else:
                try:
                    password_validation.validate_password(
                        p1, User(username=data.get("username", ""), email=data.get("email", ""))
                    )
                except ValidationError as exc:
                    self.add_error("password1", exc)
        return data

    @transaction.atomic
    def save(self):
        d = self.cleaned_data
        user = User.objects.create_user(d["username"], d["email"], d["password1"])
        account = StudentAccount.objects.create(
            user=user, student=self.student, approval_status=StudentAccount.PENDING
        )
        notify_admin(
            Notification.REGISTRATION,
            "New registration request",
            f"{self.student.student_name} ({self.student.student_id}) has registered and is waiting for approval.",
            account=account,
        )
        return account


class StyledPasswordChangeForm(BootstrapMixin, PasswordChangeForm):
    pass


# ------------------------------ student ------------------------------------
class StudentForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Student
        fields = ["student_id", "student_name", "email", "phone_number", "course", "year"]

    def clean_student_id(self):
        return normalize_student_id(self.cleaned_data["student_id"])

    def clean_student_name(self):
        return self.cleaned_data["student_name"].strip()


class StudentProfileForm(BootstrapMixin, forms.ModelForm):
    """Students may only change their contact details."""

    class Meta:
        model = Student
        fields = ["email", "phone_number"]

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if self.user and User.objects.filter(email__iexact=email).exclude(pk=self.user.pk).exists():
            raise ValidationError("This email is used by another account.")
        return email

    def save(self, commit=True):
        student = super().save(commit)
        if commit and self.user:
            self.user.email = student.email
            self.user.save(update_fields=["email"])
        return student


class AdminProfileForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email"]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if email and User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This email is used by another account.")
        return email


# ------------------------------ room ---------------------------------------
class RoomForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Room
        fields = ["room_number", "room_type", "total_beds", "floor_number"]

    def clean_room_number(self):
        return self.cleaned_data["room_number"].strip().upper()

    def clean_total_beds(self):
        total = self.cleaned_data["total_beds"]
        if total is not None and total < 1:
            raise ValidationError("Total beds must be greater than zero.")
        if self.instance.pk and total is not None:
            occupied = self.instance.allocations.count()
            if total < occupied:
                raise ValidationError(
                    f"{occupied} student(s) are allocated to this room; total beds cannot be lower."
                )
        return total

    def save(self, commit=True):
        room = super().save(commit=False)
        occupied = room.allocations.count() if room.pk else 0
        room.available_beds = room.total_beds - occupied  # always derived, never typed by hand
        if commit:
            room.save()
        return room


# ------------------------------ allocation ---------------------------------
class StudentSearchWidget(forms.Widget):
    """Type a student ID or name; matches are listed below the box (see student_search.js)."""

    def render(self, name, value, attrs=None, renderer=None):
        field_id = (attrs or {}).get("id", f"id_{name}")
        label, pk = "", ""
        if value not in (None, ""):
            try:
                student = Student.objects.filter(pk=int(value)).first()
            except (TypeError, ValueError):
                student = None
            if student:
                label, pk = str(student), student.pk
        return format_html(
            '<div class="student-search position-relative" data-url="{}" data-current="{}">'
            '<input type="hidden" name="{}" value="{}">'
            '<input type="text" id="{}" class="form-control form-control-sm" autocomplete="off" '
            'placeholder="Type student ID or name..." value="{}">'
            '<div class="student-results list-group shadow position-absolute w-100"></div></div>',
            reverse("student_search"), pk, name, pk, field_id, label,
        )


class AllocationForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = RoomAllocation
        fields = ["student", "room"]
        widgets = {"student": StudentSearchWidget}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        inst = self.instance
        if inst.pk:
            rooms = Room.objects.filter(Q(available_beds__gt=0) | Q(pk=inst.room_id))
            students = Student.objects.filter(Q(allocations__isnull=True) | Q(pk=inst.student_id))
        else:
            rooms = Room.objects.filter(available_beds__gt=0)
            students = Student.objects.filter(allocations__isnull=True)
        self.fields["room"].queryset = rooms
        self.fields["room"].label_from_instance = (
            lambda r: f"{r.room_number} - {r.room_type} - Floor {r.floor_number} ({r.available_beds} free)"
        )
        self.fields["student"].queryset = students.distinct()

    def clean(self):
        data = super().clean()
        student, room = data.get("student"), data.get("room")
        if student and room:
            dup = RoomAllocation.objects.filter(student=student)
            if self.instance.pk:
                dup = dup.exclude(pk=self.instance.pk)
            if dup.exists():
                raise ValidationError("This student already has a room allocated.")
            same_room = self.instance.pk and self.instance.room_id == room.pk
            if room.available_beds <= 0 and not same_room:
                raise ValidationError(f"Room {room.room_number} has no free beds.")
        return data


# ------------------------------ fee ----------------------------------------
class FeeForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Fee
        fields = ["student", "amount", "status", "payment_date"]
        widgets = {"payment_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}
        help_texts = {"payment_date": "Leave blank for Pending. For Paid, blank = today."}

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount is not None and amount <= 0:
            raise ValidationError("Amount must be greater than zero.")
        return amount


# ------------------------------ complaint ----------------------------------
class ComplaintForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ["title", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}

    def clean_title(self):
        title = self.cleaned_data["title"].strip()
        if len(title) < 5:
            raise ValidationError("Title must be at least 5 characters.")
        return title

    def clean_description(self):
        desc = self.cleaned_data["description"].strip()
        if len(desc) < 10:
            raise ValidationError("Please describe the issue in at least 10 characters.")
        return desc


class ComplaintStatusForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ["status"]


# ------------------------------ reports ------------------------------------
REPORT_CHOICES = [
    ("students", "Student Report"),
    ("rooms", "Room Report"),
    ("fees", "Fee Report"),
    ("complaints", "Complaint Report"),
    ("allocations", "Room Allocation Report"),
]


class ReportForm(BootstrapMixin, forms.Form):
    report_type = forms.ChoiceField(choices=REPORT_CHOICES)
    from_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    to_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))

    def clean(self):
        data = super().clean()
        f, t = data.get("from_date"), data.get("to_date")
        if f and t and f > t:
            self.add_error("to_date", "To Date must be on or after From Date.")
        return data
