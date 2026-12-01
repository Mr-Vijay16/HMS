from datetime import date

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction

from hostel.models import (
    Complaint, Fee, Room, RoomAllocation, Student, StudentAccount,
)


class Command(BaseCommand):
    help = "Create demo data: admin/Admin@12345 and an approved student st001/Student@12345"

    @transaction.atomic
    def handle(self, *args, **options):
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@hostel.local", "Admin@12345")
        data = [
            ("ST001", "Arun Kumar", "arun@example.com", "9876500001", "B.Tech CSE", 2),
            ("ST002", "Priya Sharma", "priya@example.com", "9876500002", "B.Tech ECE", 3),
            ("ST003", "Rahul Verma", "rahul@example.com", "9876500003", "MBA", 1),
            ("ST004", "Sneha Reddy", "sneha@example.com", "9876500004", "B.Sc", 1),
            ("ST005", "Imran Khan", "imran@example.com", "9876500005", "MCA", 2),
        ]
        for sid, name, email, phone, course, year in data:
            Student.objects.get_or_create(student_id=sid, defaults=dict(
                student_name=name, email=email, phone_number=phone, course=course, year=year,
                enrollment_date=date(2025, 7, 1)))
        for num, rtype, beds, floor in [("101", "AC", 2, 1), ("102", "Non-AC", 3, 1), ("201", "AC", 4, 2), ("202", "Non-AC", 2, 2)]:
            Room.objects.get_or_create(room_number=num, defaults=dict(
                room_type=rtype, total_beds=beds, available_beds=beds, floor_number=floor))
        s1 = Student.objects.get(student_id="ST001")
        if not User.objects.filter(username="st001").exists():
            u = User.objects.create_user("st001", s1.email, "Student@12345")
            StudentAccount.objects.create(user=u, student=s1, approval_status="Approved")
        if not RoomAllocation.objects.filter(student=s1).exists():
            RoomAllocation.objects.create(student=s1, room=Room.objects.get(room_number="101"))
        if not Fee.objects.exists():
            Fee.objects.create(student=s1, amount=25000, status="Paid")
            Fee.objects.create(student=Student.objects.get(student_id="ST002"), amount=25000, status="Pending")
        if not Complaint.objects.exists():
            Complaint.objects.create(student=s1, title="Fan not working", description="The ceiling fan in my room makes noise and stops.")
        self.stdout.write(self.style.SUCCESS("Demo data ready. Admin: admin / Admin@12345 | Student: st001 / Student@12345"))
