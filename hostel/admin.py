from django.contrib import admin

from .forms import StudentForm
from .models import Complaint, Fee, Notification, Room, RoomAllocation, Student, StudentAccount


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    form = StudentForm
    list_display = ("student_id", "student_name", "email", "course", "year")
    search_fields = ("student_id", "student_name")


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("room_number", "room_type", "floor_number", "total_beds", "available_beds")
    readonly_fields = ("available_beds",)


admin.site.register(StudentAccount)
admin.site.register(RoomAllocation)
admin.site.register(Fee)
admin.site.register(Complaint)
admin.site.register(Notification)
