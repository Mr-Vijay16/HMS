# Hostel Management System (Django + SQLite)

Server-rendered Django app with **session authentication** (no JWT / tokens / DRF).
Roles: **Admin** (staff user) and **Student** (approved `StudentAccount`).

## Setup (Windows, VS Code / PyCharm)

```bat
cd hostel_management
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

python manage.py makemigrations hostel
python manage.py migrate
python manage.py createsuperuser        :: this is your admin login
python manage.py seed_demo              :: OPTIONAL demo data (admin / Admin@12345, st001 / Student@12345)
python manage.py runserver
```
Open http://127.0.0.1:8000/

> Bootstrap and Bootstrap Icons are loaded from a CDN, so the browser needs internet access.
> `python manage.py makemigrations hostel` must be run once because the migration file is generated from the models.

## Run tests
```bat
python manage.py test
```

## Typical workflow
1. Admin adds a **Student** record (e.g. ST001).
2. The student opens **Create Account**, enters that Student ID -> account is *Pending*.
3. Admin opens **Registrations** and approves (or rejects).
4. Student logs in, views rooms, raises complaints, checks fees.
5. Admin adds rooms, allocates beds, records fees, updates complaints, downloads reports.

## Key design decisions
* `Room.available_beds` is never typed by hand. It is derived (`total - allocated`) and changed only inside
  `RoomAllocation.save()` (inside `transaction.atomic`) and a `post_delete` signal, so counts stay correct even when a
  student is deleted.
* One student can have only one allocation (database `UniqueConstraint` + form check + server-side check).
* Rooms with allocations cannot be deleted; total beds cannot be reduced below the number of occupants.
* Every admin view uses `@admin_required`; every student view uses `@student_required`/ownership filters.
* Students sign up with an existing Student ID; no duplicate student record is ever created.
* Fee: *Paid* with blank date -> today; *Pending* always has no date ("Not Paid Yet").
* Theme: Bootstrap 5.3 `data-bs-theme`, saved in `localStorage` key `hms-theme`, applied by an inline script in
  `<head>` before first paint (no flash). Moon icon in light mode, sun icon in dark mode.
* "Forgot password by email" is not implemented (needs an email server); logged-in users can change their password
  from the profile menu, and the admin can reset any password from `/django-admin/`.

## Structure
```
hostel_management/   settings, urls, wsgi/asgi
hostel/              models, forms, views, urls, admin, tests, context_processors
  templates/         master.html + all pages
  static/hostel/     css/style.css, js/theme.js
  templatetags/      status_badge, percent
  management/commands/seed_demo.py
```
