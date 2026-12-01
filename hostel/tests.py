from datetime import date, timedelta
from django.utils import timezone
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from .models import (
    Complaint, Fee, Notification, Room, RoomAllocation, Student, StudentAccount, normalize_student_id,
)

PW = "Str0ng!Pass#42"


def make_student(sid="ST001", name="Arun Kumar", email=None):
    return Student.objects.create(
        student_id=sid, student_name=name, email=email or f"{sid.lower()}@example.com",
        phone_number="9876543210", course="BCA", year=2,
    )


def make_account(student, username=None, status=StudentAccount.APPROVED):
    user = User.objects.create_user(username or student.student_id.lower(), student.email, PW)
    return StudentAccount.objects.create(user=user, student=student, approval_status=status)


class Base(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin", "a@example.com", PW, is_staff=True)
        self.s1, self.s2 = make_student("ST001"), make_student("ST002", "Priya")
        self.acc1 = make_account(self.s1)
        self.acc2 = make_account(self.s2)
        self.room = Room.objects.create(room_number="101", room_type="AC", total_beds=2, available_beds=2, floor_number=1)

    def as_admin(self):
        self.client.login(username="admin", password=PW)

    def as_student(self, username="st001"):
        self.client.login(username=username, password=PW)


class AuthTests(Base):
    def test_admin_login_redirects_to_admin_dashboard(self):
        r = self.client.post(reverse("admin_login"), {"username": "admin", "password": PW})
        self.assertRedirects(r, reverse("admin_dashboard"))

    def test_login_pages_are_role_specific(self):
        r = self.client.post(reverse("login"), {"username": "admin", "password": PW})
        self.assertContains(r, "Admin Login page")
        self.assertNotIn("_auth_user_id", self.client.session)
        r = self.client.post(reverse("admin_login"), {"username": "st001", "password": PW})
        self.assertContains(r, "not an administrator")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_admin_pages_redirect_to_admin_login(self):
        r = self.client.get(reverse("student_list"))
        self.assertIn("/admin-login/", r["Location"])

    def test_back_button_and_landing_page(self):
        self.assertContains(self.client.get(reverse("homepage")), "Admin Login")
        self.assertContains(self.client.get(reverse("login")), "js-back")
        self.as_admin()
        self.assertContains(self.client.get(reverse("student_list")), "js-back")

    def test_student_login_redirects_to_student_dashboard(self):
        r = self.client.post(reverse("login"), {"username": "st001", "password": PW})
        self.assertRedirects(r, reverse("student_dashboard"))

    def test_wrong_password_shows_error(self):
        r = self.client.post(reverse("login"), {"username": "st001", "password": "nope"})
        self.assertContains(r, "Invalid username or password")

    def test_pending_and_rejected_cannot_login(self):
        self.acc1.approval_status = StudentAccount.PENDING
        self.acc1.save()
        r = self.client.post(reverse("login"), {"username": "st001", "password": PW})
        self.assertContains(r, "pending")
        self.acc1.approval_status = StudentAccount.REJECTED
        self.acc1.save()
        r = self.client.post(reverse("login"), {"username": "st001", "password": PW})
        self.assertContains(r, "rejected")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_ends_session(self):
        self.as_student()
        self.client.post(reverse("logout"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_protected_pages_require_login(self):
        for name in ("admin_dashboard", "student_dashboard", "student_list", "room_list", "reports"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302)
            self.assertIn("/login/", r["Location"])


class SignupTests(Base):
    def setUp(self):
        super().setUp()
        self.s3 = make_student("ST003", "Rahul")

    def data(self, **kw):
        d = {"username": "rahul", "email": "rahul@new.com", "student_id": "st3", "password1": PW, "password2": PW}
        d.update(kw)
        return d

    def test_signup_creates_pending_account_and_notification(self):
        r = self.client.post(reverse("signup"), self.data())
        self.assertRedirects(r, reverse("login"))
        acc = StudentAccount.objects.get(user__username="rahul")
        self.assertEqual(acc.student, self.s3)
        self.assertEqual(acc.approval_status, StudentAccount.PENDING)
        self.assertEqual(Student.objects.count(), 3)  # no duplicate student created
        self.assertTrue(Notification.objects.filter(for_admin=True, notification_type="Registration").exists())

    def test_signup_validations(self):
        self.assertContains(self.client.post(reverse("signup"), self.data(username="admin")), "already taken")
        self.assertContains(self.client.post(reverse("signup"), self.data(student_id="ST999")), "No student record")
        self.assertContains(self.client.post(reverse("signup"), self.data(student_id="ST001")), "already registered")
        self.assertContains(self.client.post(reverse("signup"), self.data(password2="x")), "do not match")
        self.assertContains(self.client.post(reverse("signup"), self.data(email="a@example.com")), "already exists")

    def test_admin_approve_and_reject(self):
        self.client.post(reverse("signup"), self.data())
        acc = StudentAccount.objects.get(user__username="rahul")
        self.as_admin()
        self.client.post(reverse("registration_action", args=[acc.pk, "approve"]))
        acc.refresh_from_db()
        self.assertEqual(acc.approval_status, "Approved")
        self.assertTrue(Notification.objects.filter(student_account=acc, for_admin=False, title__icontains="approved").exists())
        self.client.post(reverse("registration_action", args=[acc.pk, "reject"]))
        acc.refresh_from_db()
        self.assertEqual(acc.approval_status, "Rejected")

    def test_student_cannot_approve(self):
        self.as_student()
        r = self.client.post(reverse("registration_action", args=[self.acc2.pk, "reject"]))
        self.assertEqual(r.status_code, 403)


class StudentCrudTests(Base):
    def test_id_normalisation(self):
        self.assertEqual(normalize_student_id("st1"), "ST001")
        self.assertEqual(normalize_student_id(" 12 "), "ST012")
        self.assertEqual(normalize_student_id("ST-0045"), "ST0045")

    def test_add_update_delete_student(self):
        self.as_admin()
        r = self.client.post(reverse("add_student"), {
            "student_id": "st7", "student_name": "New Kid", "email": "n@x.com",
            "phone_number": "9999988888", "program_level": "PG", "course": "MBA", "year": 1,
            "enrollment_date": "2026-06-01"})
        self.assertRedirects(r, reverse("student_list"))
        s = Student.objects.get(student_id="ST007")
        self.assertEqual(s.program_level, "PG")
        self.client.post(reverse("update_student", args=[s.pk]), {
            "student_id": "ST007", "student_name": "Renamed", "email": "n@x.com",
            "phone_number": "9999988888", "program_level": "PG", "course": "MBA", "year": 2,
            "enrollment_date": "2026-06-01"})
        s.refresh_from_db()
        self.assertEqual(s.student_name, "Renamed")
        self.client.post(reverse("delete_student", args=[s.pk]))
        self.assertFalse(Student.objects.filter(pk=s.pk).exists())

    def test_duplicate_student_id_rejected(self):
        self.as_admin()
        r = self.client.post(reverse("add_student"), {
            "student_id": "ST1", "student_name": "Dup", "email": "d@x.com",
            "phone_number": "9999988888", "program_level": "PG", "course": "MBA", "year": 1,
            "enrollment_date": "2026-06-01"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Student.objects.filter(student_id="ST001").count(), 1)

    def test_level_branch_and_year_rules(self):
        self.as_admin()
        base = {"student_id": "ST050", "student_name": "X Y", "email": "x@x.com", "phone_number": "9999988888",
                "enrollment_date": "2026-06-01"}
        # UG branch under PG level
        r = self.client.post(reverse("add_student"), dict(base, program_level="PG", course="B.Com", year=1))
        self.assertEqual(r.status_code, 200)
        # PG has only 2 years
        r = self.client.post(reverse("add_student"), dict(base, program_level="PG", course="MCA", year=3))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Student.objects.filter(student_id="ST050").exists())
        r = self.client.post(reverse("add_student"), dict(base, program_level="UG", course="B.Tech CSE", year=4))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Student.objects.get(student_id="ST050").program_level, "UG")

    def test_search_filter_pagination(self):
        for i in range(10, 30):
            make_student(f"ST0{i}", f"Person {i}")
        self.as_admin()
        r = self.client.get(reverse("student_list"), {"q": "Priya"})
        self.assertEqual(len(r.context["page"]), 1)
        r = self.client.get(reverse("student_list"), {"course": "BCA"})
        self.assertEqual(r.context["page"].paginator.count, 22)
        self.assertEqual(len(r.context["page"]), 10)
        r = self.client.get(reverse("student_list"), {"course": "BCA", "page": 2})
        self.assertContains(r, "course=BCA&amp;page=3")  # filters kept in pagination links

    def test_student_cannot_open_admin_pages(self):
        self.as_student()
        for name in ("student_list", "add_student", "add_room", "allocate_room", "add_fee", "reports", "registration_list"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)


class RoomAndAllocationTests(Base):
    def test_room_validation(self):
        self.as_admin()
        r = self.client.post(reverse("add_room"), {"room_number": "5", "room_type": "AC", "total_beds": 0, "floor_number": 1})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Room.objects.filter(room_number="5").exists())
        self.client.post(reverse("add_room"), {"room_number": "5", "room_type": "AC", "total_beds": 3, "floor_number": 1})
        self.assertEqual(Room.objects.get(room_number="5").available_beds, 3)

    def test_allocation_updates_beds(self):
        self.as_admin()
        self.client.post(reverse("allocate_room"), {"student": self.s1.pk, "room": self.room.pk})
        self.room.refresh_from_db()
        self.assertEqual(self.room.available_beds, 1)
        alloc = RoomAllocation.objects.get(student=self.s1)
        self.client.post(reverse("delete_allocation", args=[alloc.pk]))
        self.room.refresh_from_db()
        self.assertEqual(self.room.available_beds, 2)

    def test_duplicate_allocation_blocked(self):
        RoomAllocation.objects.create(student=self.s1, room=self.room)
        self.as_admin()
        self.client.post(reverse("allocate_room"), {"student": self.s1.pk, "room": self.room.pk})
        self.assertEqual(RoomAllocation.objects.filter(student=self.s1).count(), 1)
        self.room.refresh_from_db()
        self.assertEqual(self.room.available_beds, 1)

    def test_capacity_cannot_be_exceeded(self):
        s3 = make_student("ST003")
        RoomAllocation.objects.create(student=self.s1, room=self.room)
        RoomAllocation.objects.create(student=self.s2, room=self.room)
        self.room.refresh_from_db()
        self.assertEqual(self.room.available_beds, 0)
        with self.assertRaises(ValidationError):
            RoomAllocation.objects.create(student=s3, room=self.room)
        self.as_admin()
        self.client.post(reverse("allocate_room"), {"student": s3.pk, "room": self.room.pk})
        self.assertFalse(RoomAllocation.objects.filter(student=s3).exists())

    def test_moving_allocation_adjusts_both_rooms(self):
        room2 = Room.objects.create(room_number="102", room_type="Non-AC", total_beds=3, available_beds=3, floor_number=1)
        alloc = RoomAllocation.objects.create(student=self.s1, room=self.room)
        self.as_admin()
        self.client.post(reverse("update_allocation", args=[alloc.pk]), {"student": self.s1.pk, "room": room2.pk})
        self.room.refresh_from_db(); room2.refresh_from_db()
        self.assertEqual((self.room.available_beds, room2.available_beds), (2, 2))

    def test_student_search_endpoint(self):
        RoomAllocation.objects.create(student=self.s1, room=self.room)
        self.as_admin()
        url = reverse("student_search")
        r = self.client.get(url, {"q": "priya", "available": 1})
        self.assertEqual([x["id"] for x in r.json()["results"]], [self.s2.pk])
        r = self.client.get(url, {"q": "ST001", "available": 1})  # already allocated -> hidden
        self.assertEqual(r.json()["results"], [])
        r = self.client.get(url, {"q": "ST001"})
        self.assertEqual(len(r.json()["results"]), 1)
        self.client.logout()
        self.as_student()
        self.assertEqual(self.client.get(url, {"q": "a"}).status_code, 403)

    def test_deleting_student_releases_bed(self):
        RoomAllocation.objects.create(student=self.s1, room=self.room)
        self.as_admin()
        self.client.post(reverse("delete_student", args=[self.s1.pk]))
        self.room.refresh_from_db()
        self.assertEqual(self.room.available_beds, 2)

    def test_room_with_allocations_cannot_be_deleted_or_shrunk(self):
        RoomAllocation.objects.create(student=self.s1, room=self.room)
        RoomAllocation.objects.create(student=self.s2, room=self.room)
        self.as_admin()
        self.client.post(reverse("delete_room", args=[self.room.pk]))
        self.assertTrue(Room.objects.filter(pk=self.room.pk).exists())
        r = self.client.post(reverse("update_room", args=[self.room.pk]),
                             {"room_number": "101", "room_type": "AC", "total_beds": 1, "floor_number": 1})
        self.assertEqual(r.status_code, 200)
        self.room.refresh_from_db()
        self.assertEqual(self.room.total_beds, 2)

    def test_student_sees_own_room_on_dashboard(self):
        RoomAllocation.objects.create(student=self.s1, room=self.room)
        self.as_student()
        self.assertContains(self.client.get(reverse("student_dashboard")), "101")


class FeeTests(Base):
    def test_fee_search_date_filter_and_mark_paid(self):
        f1 = Fee.objects.create(student=self.s1, amount=Decimal("100"), status="Pending")
        Fee.objects.create(student=self.s2, amount=Decimal("200"), status="Paid", payment_date=date(2026, 1, 10))
        self.as_admin()
        r = self.client.get(reverse("fee_list"), {"q": "priya"})
        self.assertEqual(len(r.context["page"]), 1)
        r = self.client.get(reverse("fee_list"), {"from": "2026-01-01", "to": "2026-01-31"})
        self.assertEqual(len(r.context["page"]), 1)
        self.client.post(reverse("mark_fee_paid", args=[f1.pk]))
        f1.refresh_from_db()
        self.assertEqual((f1.status, f1.payment_date), ("Paid", timezone.localdate()))
        self.client.logout()
        self.as_student()
        self.assertEqual(self.client.post(reverse("mark_fee_paid", args=[f1.pk])).status_code, 403)

    def test_paid_defaults_date_and_pending_clears_it(self):
        self.as_admin()
        self.client.post(reverse("add_fee"), {"student": self.s1.pk, "amount": "1500", "status": "Paid", "payment_date": ""})
        self.assertEqual(Fee.objects.get().payment_date, timezone.localdate())
        self.client.post(reverse("add_fee"), {"student": self.s2.pk, "amount": "900", "status": "Pending",
                                              "payment_date": "2024-01-01"})
        self.assertIsNone(Fee.objects.get(student=self.s2).payment_date)

    def test_invalid_amount_and_future_date(self):
        self.as_admin()
        r = self.client.post(reverse("add_fee"), {"student": self.s1.pk, "amount": "-5", "status": "Pending"})
        self.assertEqual(r.status_code, 200)
        future = (timezone.localdate() + timedelta(days=5)).isoformat()
        r = self.client.post(reverse("add_fee"), {"student": self.s1.pk, "amount": "5", "status": "Paid", "payment_date": future})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Fee.objects.count(), 0)

    def test_student_sees_only_own_fees(self):
        Fee.objects.create(student=self.s1, amount=Decimal("100"), status="Pending")
        Fee.objects.create(student=self.s2, amount=Decimal("777"), status="Pending")
        self.as_student()
        r = self.client.get(reverse("fee_list"))
        self.assertContains(r, "100")
        self.assertNotContains(r, "777")
        self.assertContains(r, "Not Paid Yet")

    def test_student_cannot_modify_fees(self):
        fee = Fee.objects.create(student=self.s1, amount=Decimal("100"), status="Pending")
        self.as_student()
        self.assertEqual(self.client.post(reverse("update_fee", args=[fee.pk]), {}).status_code, 403)
        self.assertEqual(self.client.post(reverse("delete_fee", args=[fee.pk])).status_code, 403)


class ComplaintTests(Base):
    def test_submit_notifies_admin_and_status_change_notifies_student(self):
        self.as_student()
        r = self.client.post(reverse("add_complaint"), {"title": "Broken fan", "description": "The fan in my room is broken."})
        c = Complaint.objects.get()
        self.assertRedirects(r, reverse("complaint_details", args=[c.pk]))
        self.assertTrue(Notification.objects.filter(for_admin=True, complaint=c).exists())
        self.client.post(reverse("logout"))
        self.as_admin()
        self.client.post(reverse("update_complaint", args=[c.pk]), {"status": "In Progress"})
        c.refresh_from_db()
        self.assertEqual(c.status, "In Progress")
        self.assertEqual(Notification.objects.filter(student_account=self.acc1, for_admin=False, complaint=c).count(), 1)
        self.client.post(reverse("update_complaint", args=[c.pk]), {"status": "In Progress"})  # unchanged -> no duplicate
        self.assertEqual(Notification.objects.filter(student_account=self.acc1, for_admin=False, complaint=c).count(), 1)

    def test_validation(self):
        self.as_student()
        r = self.client.post(reverse("add_complaint"), {"title": "ab", "description": "short"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Complaint.objects.count(), 0)

    def test_withdraw_only_when_pending(self):
        pending = Complaint.objects.create(student=self.s1, title="Pending one", description="long enough text")
        busy = Complaint.objects.create(student=self.s1, title="Busy one", description="long enough text", status="In Progress")
        self.as_student()
        self.client.post(reverse("withdraw_complaint", args=[busy.pk]))
        self.assertTrue(Complaint.objects.filter(pk=busy.pk).exists())
        self.client.post(reverse("withdraw_complaint", args=[pending.pk]))
        self.assertFalse(Complaint.objects.filter(pk=pending.pk).exists())

    def test_student_cannot_see_or_withdraw_others_complaint(self):
        other = Complaint.objects.create(student=self.s2, title="Not yours", description="long enough text")
        self.as_student()
        self.assertEqual(self.client.get(reverse("complaint_details", args=[other.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("withdraw_complaint", args=[other.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("complaint_list")), "Not yours")

    def test_admin_filter_by_status(self):
        Complaint.objects.create(student=self.s1, title="One", description="long enough text")
        Complaint.objects.create(student=self.s1, title="Two", description="long enough text", status="Resolved")
        self.as_admin()
        r = self.client.get(reverse("complaint_list"), {"status": "Resolved"})
        self.assertEqual(len(r.context["page"]), 1)


class NotificationTests(Base):
    def test_mark_read_only_own(self):
        mine = Notification.objects.create(notification_type="Complaint", title="m", message="m",
                                           student_account=self.acc1, for_admin=False)
        theirs = Notification.objects.create(notification_type="Complaint", title="t", message="t",
                                             student_account=self.acc2, for_admin=False)
        self.as_student()
        self.client.post(reverse("notifications"), {"id": theirs.pk})
        theirs.refresh_from_db()
        self.assertFalse(theirs.is_read)
        self.client.post(reverse("notifications"), {"id": mine.pk})
        mine.refresh_from_db()
        self.assertTrue(mine.is_read)

    def test_admin_bell_count(self):
        Notification.objects.create(notification_type="Registration", title="x", message="x", for_admin=True)
        self.as_admin()
        self.assertEqual(self.client.get(reverse("admin_dashboard")).context["unread_count"], 1)


class ReportTests(Base):
    def setUp(self):
        super().setUp()
        Fee.objects.create(student=self.s1, amount=Decimal("100"), status="Paid")
        Complaint.objects.create(student=self.s1, title="Broken fan", description="long enough text")
        RoomAllocation.objects.create(student=self.s1, room=self.room)
        self.as_admin()

    def test_preview_all_types(self):
        for t in ("students", "rooms", "fees", "complaints", "allocations"):
            r = self.client.get(reverse("reports"), {"report_type": t, "action": "generate"})
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.context["generated"])
            self.assertEqual(len(r.context["rows"]), 2 if t == "students" else 1, t)

    def test_pending_fee_report(self):
        Fee.objects.create(student=self.s2, amount=Decimal("250.50"), status="Pending")
        r = self.client.get(reverse("reports"), {"report_type": "pending_fees", "action": "generate"})
        self.assertEqual(len(r.context["rows"]), 1)
        self.assertContains(r, "Total due: Rs. 250.50")
        self.assertEqual(r.context["rows"][0][0], "ST002")
        r = self.client.get(reverse("reports"), {"report_type": "pending_fees", "action": "pdf"})
        self.assertTrue(r.content.startswith(b"%PDF"))
        r = self.client.get(reverse("reports"), {"report_type": "pending_fees", "action": "excel"})
        self.assertTrue(r.content.startswith(b"PK"))

    def test_excel_and_pdf_downloads(self):
        r = self.client.get(reverse("reports"), {"report_type": "fees", "action": "excel"})
        self.assertIn("spreadsheetml", r["Content-Type"])
        self.assertTrue(r.content.startswith(b"PK"))
        r = self.client.get(reverse("reports"), {"report_type": "complaints", "action": "pdf"})
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))

    def test_invalid_date_range_and_empty_report(self):
        r = self.client.get(reverse("reports"), {"report_type": "fees", "action": "generate",
                                                 "from_date": "2030-02-01", "to_date": "2030-01-01"})
        self.assertFalse(r.context["form"].is_valid())
        r = self.client.get(reverse("reports"), {"report_type": "fees", "action": "excel", "from_date": "2001-01-01", "to_date": "2001-01-31"})
        self.assertEqual(r.status_code, 200)  # nothing to download -> page with warning
        self.assertContains(r, "no data")

    def test_students_cannot_download(self):
        self.client.logout()
        self.as_student()
        self.assertEqual(self.client.get(reverse("reports"), {"report_type": "fees", "action": "excel"}).status_code, 403)


class ProfileAndPasswordTests(Base):
    def test_student_profile_update_only_contact_fields(self):
        self.as_student()
        self.client.post(reverse("profile"), {"email": "new@example.com", "phone_number": "9000000000",
                                              "student_name": "HACKED", "course": "HACKED"})
        self.s1.refresh_from_db()
        self.assertEqual(self.s1.email, "new@example.com")
        self.assertEqual(self.s1.student_name, "Arun Kumar")
        self.acc1.user.refresh_from_db()
        self.assertEqual(self.acc1.user.email, "new@example.com")

    def test_password_change(self):
        self.as_student()
        r = self.client.post(reverse("reset_password"), {"old_password": "bad", "new_password1": "Abc!23456xyz", "new_password2": "Abc!23456xyz"})
        self.assertEqual(r.status_code, 200)
        r = self.client.post(reverse("reset_password"), {"old_password": PW, "new_password1": "Abc!23456xyz", "new_password2": "Abc!23456xyz"})
        self.assertEqual(r.status_code, 302)
        self.acc1.user.refresh_from_db()
        self.assertTrue(self.acc1.user.check_password("Abc!23456xyz"))
