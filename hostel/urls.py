from django.urls import path

from . import views as v

urlpatterns = [
    path("", v.homepage, name="homepage"),
    path("login/", v.login_view, name="login"),
    path("admin-login/", v.login_view, {"role": "admin"}, name="admin_login"),
    path("signup/", v.signup_view, name="signup"),
    path("logout/", v.logout_view, name="logout"),
    path("dashboard/", v.dashboard, name="dashboard"),
    path("dashboard/admin/", v.admin_dashboard, name="admin_dashboard"),
    path("dashboard/student/", v.student_dashboard, name="student_dashboard"),

    path("students/", v.student_list, name="student_list"),
    path("students/add/", v.add_student, name="add_student"),
    path("students/search/", v.student_search, name="student_search"),
    path("students/<int:pk>/", v.student_details, name="student_details"),
    path("students/<int:pk>/edit/", v.update_student, name="update_student"),
    path("students/<int:pk>/delete/", v.delete_student, name="delete_student"),

    path("registrations/", v.registration_list, name="registration_list"),
    path("registrations/<int:pk>/<str:action>/", v.registration_action, name="registration_action"),

    path("rooms/", v.room_list, name="room_list"),
    path("rooms/add/", v.add_room, name="add_room"),
    path("rooms/<int:pk>/", v.room_details, name="room_details"),
    path("rooms/<int:pk>/edit/", v.update_room, name="update_room"),
    path("rooms/<int:pk>/delete/", v.delete_room, name="delete_room"),

    path("allocations/", v.allocation_list, name="allocation_list"),
    path("allocations/add/", v.allocate_room, name="allocate_room"),
    path("allocations/<int:pk>/", v.allocation_details, name="allocation_details"),
    path("allocations/<int:pk>/edit/", v.update_allocation, name="update_allocation"),
    path("allocations/<int:pk>/delete/", v.delete_allocation, name="delete_allocation"),

    path("fees/", v.fee_list, name="fee_list"),
    path("fees/add/", v.add_fee, name="add_fee"),
    path("fees/<int:pk>/paid/", v.mark_fee_paid, name="mark_fee_paid"),
    path("fees/<int:pk>/edit/", v.update_fee, name="update_fee"),
    path("fees/<int:pk>/delete/", v.delete_fee, name="delete_fee"),

    path("complaints/", v.complaint_list, name="complaint_list"),
    path("complaints/add/", v.add_complaint, name="add_complaint"),
    path("complaints/<int:pk>/", v.complaint_details, name="complaint_details"),
    path("complaints/<int:pk>/status/", v.update_complaint, name="update_complaint"),
    path("complaints/<int:pk>/delete/", v.delete_complaint, name="delete_complaint"),
    path("complaints/<int:pk>/withdraw/", v.withdraw_complaint, name="withdraw_complaint"),

    path("notifications/", v.notifications, name="notifications"),
    path("reports/", v.reports, name="reports"),
    path("profile/", v.profile, name="profile"),
    path("reset-password/", v.reset_password, name="reset_password"),
]
