# Hostel Management System - Project Documentation

## 1. Abstract
The Hostel Management System is a web application built with Python Django and SQLite that automates hostel
administration. It manages student records, rooms, room allocation, fees, complaints, notifications and reports. Admins
control the whole hostel; students register, view their room and fees, and raise complaints. Session-based login with
role checks keeps each user's data private.

## 2. Introduction
Hostels handle many small tasks: who lives where, who has paid, which complaints are open. Doing this on paper or in
scattered Excel files causes mistakes and delays. This project puts everything in one secure, easy-to-use website.

## 3. Problem Statement
Manual hostel management leads to duplicate or lost records, wrong bed counts, slow fee tracking, unanswered complaints
and time-consuming report preparation. Students have no easy way to see their own information.

## 4. Existing System
Paper registers and spreadsheets. Disadvantages: no validation, no access control, data duplication, no notifications,
hard to search, reports prepared by hand.

## 5. Proposed System
A centralised Django web app with a database, validations, role-based access, notifications and one-click Excel/PDF
reports. Bed availability is calculated automatically when a student is allocated, moved or removed.

## 6. Objectives
* Digitise student, room, fee and complaint records.
* Prevent over-allocation and duplicate allocation.
* Give students self-service access to their own data.
* Notify admins and students about important events.
* Generate downloadable reports.
* Provide secure, role-based access.

## 7. Scope
Single hostel, two roles (admin, student), local deployment. Covers registration approval, CRUD for students, rooms,
allocations, fees and complaints, dashboards, reports, profile and password management, dark/light theme.
Online payment and email/SMS are outside the current scope.

## 8. Hardware Requirements
Processor: dual-core 2 GHz or better; RAM: 4 GB (8 GB recommended); Disk: 500 MB free; Display 1366x768 or better.

## 9. Software Requirements
Windows 10/11 (Linux/macOS also work); Python 3.10+; Django 4.2; openpyxl; ReportLab; any modern browser
(Chrome/Edge/Firefox); VS Code or PyCharm.

## 10. Technologies Used
| Layer | Technology |
|---|---|
| Backend | Python, Django (ORM, auth, sessions, forms, messages) |
| Frontend | HTML5, CSS3, Bootstrap 5, JavaScript, Bootstrap Icons |
| Database | SQLite |
| Reports | openpyxl (Excel), ReportLab (PDF) |

## 11. System Architecture
Django follows MVT (Model-View-Template).
```
Browser --HTTP--> urls.py --> views.py (decorators check role)
                                |--> forms.py (validation)
                                |--> models.py <--ORM--> SQLite
                                '--> templates (master.html + pages) --> HTML response
```
Authentication: login form -> `authenticate()` -> `login()` creates a session cookie -> every request is checked with
`@admin_required` / `@student_required`; `logout()` destroys the session. CSRF tokens protect every POST form.

## 12. Module Description
1. **Authentication** - login, signup (Student ID based), logout, approval check.
2. **Student management** - add/view/edit/delete, search, filter by course and year, pagination.
3. **Registrations** - admin approves or rejects sign-up requests.
4. **Room management** - CRUD, search, filter by type/floor, live bed counts.
5. **Allocation** - allocate, move, remove; grouped by room; bed counts updated in a transaction.
6. **Fees** - admin CRUD; students see only their own; Paid/Pending consistency.
7. **Complaints** - students raise, track, withdraw (if Pending); admin updates status.
8. **Notifications** - bell icon with unread count, mark as read.
9. **Dashboards** - statistics cards for admin and student.
10. **Reports** - 5 report types, date filters, Excel and PDF export.
11. **Profile and password** - edit permitted fields, change password with validators.
12. **Theme** - dark/light toggle saved in the browser.

## 13. Database Design
| Table | Important fields |
|---|---|
| Student | student_id (unique), student_name, email, phone_number, course, year |
| StudentAccount | user (1-1 User), student (1-1 Student), approval_status |
| Room | room_number (unique), room_type, total_beds, available_beds, floor_number |
| RoomAllocation | student (FK, unique), room (FK), allocation_date |
| Fee | student (FK), amount, payment_date (nullable), status |
| Complaint | student (FK), title, description, complaint_date, status |
| Notification | notification_type, title, message, student_account (FK null), complaint (FK null), for_admin, is_read, created_at |

Constraints: unique student_id and room_number; one allocation per student; `0 <= available_beds <= total_beds`;
`total_beds > 0`.

## 14. ER Diagram
```mermaid
erDiagram
    USER ||--o| STUDENTACCOUNT : has
    STUDENT ||--o| STUDENTACCOUNT : linked_to
    STUDENT ||--o| ROOMALLOCATION : gets
    ROOM ||--o{ ROOMALLOCATION : holds
    STUDENT ||--o{ FEE : pays
    STUDENT ||--o{ COMPLAINT : raises
    STUDENTACCOUNT ||--o{ NOTIFICATION : about
    COMPLAINT ||--o{ NOTIFICATION : triggers
```
(Paste the block at https://mermaid.live to export an image for your report.)

## 15. Data Flow Diagram
Level 0:
```
 Student ---- registration, complaints, views ---->+----------------------+
 Student <--- room, fees, notifications -----------|  HOSTEL MANAGEMENT   |---- stores/reads ----> [Database]
 Admin   ---- records, allocations, status -------->|       SYSTEM         |
 Admin   <--- dashboards, reports, alerts ----------+----------------------+
```
Level 1 processes: 1 Authentication, 2 Student/Registration, 3 Room and Allocation, 4 Fees, 5 Complaints,
6 Notifications, 7 Reports. Data stores: Users, Students, Rooms, Allocations, Fees, Complaints, Notifications.

## 16. Use Case Diagram
```
Admin: Login, Manage Students, Approve/Reject Registration, Manage Rooms, Allocate Rooms, Manage Fees,
       Update Complaint Status, View Notifications, Generate/Download Reports, Manage Profile, Reset Password
Student: Register, Login, View Dashboard, View Rooms, View My Room, View My Fees, Raise Complaint,
         Track/Withdraw Complaint, View Notifications, Update Profile, Reset Password
```

## 17. Testing
Automated tests are in `hostel/tests.py` (`python manage.py test`). They cover admin/student login, registration approval
and rejection, student/room/fee/complaint CRUD, duplicate allocation prevention, room capacity, bed-count accuracy
(allocate, move, remove, delete student), complaint withdrawal, notifications, Excel/PDF downloads, role-based
restrictions, search/filter/pagination and password/profile changes.
Theme persistence is a browser feature: toggle the theme, move between pages and refresh - it must stay the same.

## 18. Advantages
Less paperwork; accurate bed counts; secure role-based access; fast search and reports; easy for students; simple local
setup.

## 19. Limitations
Single hostel; no online payment; no email/SMS; no forgot-password by email; SQLite suits small/medium use; Bootstrap
files come from a CDN (internet needed).

## 20. Future Enhancements
Online payment gateway, email/SMS alerts, forgot-password by email, multiple hostels and wardens, attendance and visitor
logs, mess management, REST API and mobile app, PostgreSQL for large installs.

## 21. Conclusion
The system replaces manual registers with a secure, validated and user-friendly Django application. It meets the main
needs of hostel administration and can be extended with payments, notifications and analytics.

## Viva quick answers
* **Why Django?** Built-in ORM, authentication, forms, CSRF protection and admin; fast to develop.
* **How are roles separated?** `is_staff` = admin; students need an Approved `StudentAccount`. Decorators enforce it on the server.
* **How do you avoid wrong bed counts?** One place updates them (`RoomAllocation.save` in a transaction, plus a delete signal).
* **How is the password stored?** Django hashes it (PBKDF2); plain text is never saved.
