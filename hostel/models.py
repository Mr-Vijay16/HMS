import re
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models, transaction
from django.db.models import F, Q
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone


def normalize_student_id(value):
    """'st1', ' ST-01 ', '1' -> 'ST001'. Anything unusual is only upper-cased."""
    v = re.sub(r"[\s\-_]", "", str(value or "")).upper()
    if v.isdigit():
        v = "ST" + v
    m = re.fullmatch(r"ST(\d+)", v)
    if m:
        v = "ST" + m.group(1).zfill(3)
    return v


UG_COURSES = ["B.Tech CSE", "B.Tech ECE", "B.Tech EEE", "B.Tech MECH", "B.Tech CIVIL", "B.Sc", "B.Com", "BBA"]
PG_COURSES = ["MCA", "MBA"]
MAX_YEAR = {"UG": 4, "PG": 2}


# --------------------------------------------------------------------------
# Student
# --------------------------------------------------------------------------
class Student(models.Model):
    LEVEL_CHOICES = [("UG", "UG"), ("PG", "PG")]

    student_id = models.CharField(
        max_length=20,
        unique=True,
        validators=[RegexValidator(r"^ST\d{3,}$", "Student ID must look like ST001.")],
    )
    student_name = models.CharField(max_length=100)
    email = models.EmailField()
    phone_number = models.CharField(
        max_length=15,
        validators=[RegexValidator(r"^\+?\d{10,13}$", "Enter a valid phone number (10-13 digits).")],
    )
    program_level = models.CharField(max_length=2, choices=LEVEL_CHOICES, default="UG")
    course = models.CharField(max_length=100)  # the "branch"
    year = models.IntegerField(validators=[MinValueValidator(1), MaxValueValidator(6)])
    enrollment_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["student_id"]

    def __str__(self):
        return f"{self.student_id} - {self.student_name}"

    def save(self, *args, **kwargs):
        self.student_id = normalize_student_id(self.student_id)
        if self.course in PG_COURSES:
            self.program_level = "PG"
        elif self.course in UG_COURSES:
            self.program_level = "UG"
        super().save(*args, **kwargs)

    @property
    def current_allocation(self):
        return self.allocations.select_related("room").first()


class StudentAccount(models.Model):
    PENDING, APPROVED, REJECTED = "Pending", "Approved", "Rejected"
    STATUS_CHOICES = [(PENDING, "Pending"), (APPROVED, "Approved"), (REJECTED, "Rejected")]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student_account")
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name="account")
    approval_status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)

    def __str__(self):
        return f"{self.user.username} ({self.approval_status})"

    @property
    def approved(self):
        return self.approval_status == self.APPROVED


# --------------------------------------------------------------------------
# Room
# --------------------------------------------------------------------------
class Room(models.Model):
    AC, NON_AC = "AC", "Non-AC"
    TYPE_CHOICES = [(AC, "AC"), (NON_AC, "Non-AC")]

    room_number = models.CharField(max_length=10, unique=True)
    room_type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    total_beds = models.IntegerField(validators=[MinValueValidator(1)])
    available_beds = models.IntegerField(default=0, validators=[MinValueValidator(0)])
    floor_number = models.IntegerField(validators=[MinValueValidator(0)])

    class Meta:
        ordering = ["room_number"]
        constraints = [
            models.CheckConstraint(check=Q(total_beds__gt=0), name="room_total_beds_gt_0"),
            models.CheckConstraint(check=Q(available_beds__gte=0), name="room_available_gte_0"),
            models.CheckConstraint(
                check=Q(available_beds__lte=F("total_beds")), name="room_available_lte_total"
            ),
        ]

    def __str__(self):
        return f"Room {self.room_number}"

    def clean(self):
        if self.total_beds is not None and self.available_beds is not None:
            if self.available_beds > self.total_beds:
                raise ValidationError("Available beds cannot exceed total beds.")

    @property
    def occupied_beds(self):
        return self.total_beds - self.available_beds

    @property
    def is_full(self):
        return self.available_beds <= 0


# --------------------------------------------------------------------------
# Room allocation (all bed-count bookkeeping lives here)
# --------------------------------------------------------------------------
class RoomAllocation(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="allocations")
    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name="allocations")
    allocation_date = models.DateField(auto_now_add=True)

    class Meta:
        ordering = ["room__room_number", "student__student_id"]
        constraints = [
            # one student -> at most one active allocation
            models.UniqueConstraint(fields=["student"], name="one_allocation_per_student"),
        ]

    def __str__(self):
        return f"{self.student.student_id} -> {self.room.room_number}"

    def save(self, *args, **kwargs):
        """Create / move an allocation and keep Room.available_beds exact."""
        with transaction.atomic():
            new_room = Room.objects.select_for_update().get(pk=self.room_id)
            if self.pk:
                old = RoomAllocation.objects.get(pk=self.pk)
                if old.room_id != self.room_id:
                    if new_room.available_beds <= 0:
                        raise ValidationError(f"Room {new_room.room_number} has no free beds.")
                    old_room = Room.objects.select_for_update().get(pk=old.room_id)
                    old_room.available_beds = min(old_room.available_beds + 1, old_room.total_beds)
                    old_room.save(update_fields=["available_beds"])
                    new_room.available_beds -= 1
                    new_room.save(update_fields=["available_beds"])
            else:
                if new_room.available_beds <= 0:
                    raise ValidationError(f"Room {new_room.room_number} has no free beds.")
                new_room.available_beds -= 1
                new_room.save(update_fields=["available_beds"])
            super().save(*args, **kwargs)


@receiver(post_delete, sender=RoomAllocation)
def release_bed(sender, instance, **kwargs):
    """Runs for direct deletes AND for cascades (e.g. deleting a student)."""
    Room.objects.filter(pk=instance.room_id, available_beds__lt=F("total_beds")).update(
        available_beds=F("available_beds") + 1
    )


# --------------------------------------------------------------------------
# Fee
# --------------------------------------------------------------------------
class Fee(models.Model):
    PAID, PENDING = "Paid", "Pending"
    STATUS_CHOICES = [(PAID, "Paid"), (PENDING, "Pending")]

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="fees")
    amount = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    payment_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.student.student_id} - {self.amount} ({self.status})"

    def clean(self):
        today = timezone.localdate()
        if self.status == self.PAID:
            if not self.payment_date:
                self.payment_date = today
            elif self.payment_date > today:
                raise ValidationError({"payment_date": "Payment date cannot be in the future."})
        else:
            self.payment_date = None  # a pending fee has no payment date

    def save(self, *args, **kwargs):
        if self.status != self.PAID:
            self.payment_date = None
        elif not self.payment_date:
            self.payment_date = timezone.localdate()
        super().save(*args, **kwargs)


# --------------------------------------------------------------------------
# Complaint
# --------------------------------------------------------------------------
class Complaint(models.Model):
    PENDING, IN_PROGRESS, RESOLVED = "Pending", "In Progress", "Resolved"
    STATUS_CHOICES = [(PENDING, "Pending"), (IN_PROGRESS, "In Progress"), (RESOLVED, "Resolved")]

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="complaints")
    title = models.CharField(max_length=150)
    description = models.TextField()
    complaint_date = models.DateField(auto_now_add=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default=PENDING)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"#{self.pk} {self.title}"


# --------------------------------------------------------------------------
# Notification
# --------------------------------------------------------------------------
class Notification(models.Model):
    COMPLAINT, REGISTRATION = "Complaint", "Registration"
    TYPE_CHOICES = [(COMPLAINT, "Complaint"), (REGISTRATION, "Registration")]

    notification_type = models.CharField(max_length=15, choices=TYPE_CHOICES)
    title = models.CharField(max_length=150)
    message = models.TextField()
    student_account = models.ForeignKey(
        StudentAccount, on_delete=models.CASCADE, null=True, blank=True, related_name="notifications"
    )
    complaint = models.ForeignKey(
        Complaint, on_delete=models.CASCADE, null=True, blank=True, related_name="notifications"
    )
    # True -> shown to admins; False -> shown to the student in student_account
    for_admin = models.BooleanField(default=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.title


def notify_admin(ntype, title, message, account=None, complaint=None):
    return Notification.objects.create(
        notification_type=ntype, title=title, message=message,
        student_account=account, complaint=complaint, for_admin=True,
    )


def notify_student(ntype, title, message, account, complaint=None):
    return Notification.objects.create(
        notification_type=ntype, title=title, message=message,
        student_account=account, complaint=complaint, for_admin=False,
    )
