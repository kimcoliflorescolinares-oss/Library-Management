# CSAP LIBRIX

**AI-powered library management system with dual QR code attendance and mobile access**
for **Colegio de San Antonio de Padua**, Guinsay, Danao City, Philippines.

Built with **Python + Django 5.2 + MySQL 8**, Django Templates, Bootstrap 5, Chart.js,
ReportLab and the OpenAI API.

---

## 1. Features

| Area | What is implemented |
| --- | --- |
| Accounts | Custom `User` model with Administrator / Librarian / Student roles, student self-registration with administrator approval, librarian account creation, activation and deactivation, login throttling |
| Courses | Nine official CSAP courses seeded in a separate `courses` table with a foreign key from students |
| Catalog | Books, categories, individual physical copies, cover uploads, search and filtering, archive/restore |
| Circulation | Borrowing requests, librarian approval/rejection, configurable loan period and limits, returns with condition tracking, reservations with hold expiry, overdue tracking |
| QR attendance | **Method A** student mobile scanning of a signed, rotating entrance QR; **Method B** librarian webcam scanning of a student's personal QR; one active visit per student; server-authoritative time |
| Schedule | Weekly opening hours (8:00 AM–12:00 NN, 1:00 PM–5:00 PM), lunch break, holidays, special closures, live status card with countdown in `Asia/Manila` |
| AI assistant | Server-side OpenAI integration grounded in live catalog rows, daily request limit, clearly labelled catalog fallback when the API is unavailable |
| Notifications | Per-user notification centre with read state, plus announcements broadcast by staff |
| Reports | Attendance, inventory, circulation and reservation reports with CSV, PDF and print output |
| Admin | System settings, audit trail, database backup and restore |
| Branding | Official CSAP logo and Carmen Building photograph as separate unchanged assets, maroon/white design system |

## 2. Requirements

* Python 3.11 – 3.15
* MySQL 8.0 (MariaDB is supported by Django only from 10.5, so MySQL 8 is recommended)
* A webcam / phone camera for QR scanning (browsers require **HTTPS** outside `localhost`)

## 3. Local installation

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then edit the database values and SECRET_KEY
```

Create the database and a dedicated user:

```sql
CREATE DATABASE csap_librix CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'csap_user'@'localhost' IDENTIFIED WITH mysql_native_password BY 'change-me';
GRANT ALL PRIVILEGES ON csap_librix.* TO 'csap_user'@'localhost';
GRANT ALL PRIVILEGES ON test_csap_librix.* TO 'csap_user'@'localhost';  -- for `manage.py test`
FLUSH PRIVILEGES;
```

Apply the schema and seed the official reference data:

```bash
python manage.py migrate
python manage.py seed_csap                 # courses, schedule, categories, settings
python manage.py seed_csap --with-books    # optional starter catalog with copies
python manage.py create_admin --username admin --email admin@csap.edu.ph \
    --password 'ChooseAStrongPass1!' --first-name Library --last-name Administrator
python manage.py runserver 127.0.0.1:8000
```

Open <http://127.0.0.1:8000/>. Sign in at `/accounts/login/`.

> **Local MySQL in this workspace.** This machine already runs a project-local MySQL 8.0.43
> in `.local/` on port **3307** (XAMPP's MariaDB 10.4 is too old for Django 5.2). Start it with:
>
> ```bash
> .local/mysql-8.0.43-winx64/bin/mysqld.exe --defaults-file=".local/mysql8.ini" --console
> ```
>
> `.env` already points at it. `.local/` is git-ignored.

## 4. Environment variables

See `.env.example`. Important keys:

| Key | Purpose |
| --- | --- |
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | Core Django configuration |
| `DB_*` | MySQL connection (`DB_ENGINE=mysql`) |
| `OPENAI_API_KEY` | **Server-side only.** Never referenced in templates or JavaScript |
| `OPENAI_MODEL`, `AI_ENABLED`, `AI_DAILY_LIMIT` | AI behaviour |
| `LIBRARY_DEFAULT_LOAN_DAYS`, `LIBRARY_DEFAULT_BORROW_LIMIT`, `LIBRARY_RESERVATION_HOLD_DAYS` | Circulation defaults |
| `LIBRARY_QR_TOKEN_TTL` | Lifetime (seconds) of the rotating entrance QR token |
| `LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCKOUT_MINUTES` | Sign-in throttling |

## 5. Project layout

```
csap_librix/
├── manage.py
├── config/               settings, urls, wsgi, asgi
├── apps/
│   ├── accounts/         custom user, student QR credential, login throttling, permissions
│   ├── courses/          course management
│   ├── books/            books, categories, physical copies
│   ├── circulation/      borrowing, returns, reservations, circulation services
│   ├── attendance/       dual QR attendance, signed tokens, scan logs
│   ├── schedules/        weekly hours, holidays, live status engine
│   ├── notifications/    notification centre and announcements
│   ├── ai_assistant/     catalog retrieval + OpenAI assistant + fallback
│   ├── reports/          CSV / PDF / print reports
│   ├── audit/            audit trail
│   └── core/             dashboards, system settings, backups, API, seed commands
├── templates/            Django templates (auth, dashboards, catalog, attendance …)
├── static/               css/js/images (includes the official CSAP assets)
├── media/book_covers/    uploaded book covers
├── backups/              database snapshots (never web-served)
└── requirements.txt
```

## 6. Branding assets

Both official assets are stored unchanged as separate files:

* `static/images/csap-logo.png` — the official CSAP institutional logo
* `static/images/csap-background.webp` — the Carmen Building photograph

The logo is never recoloured, redrawn or merged with the photograph. The photograph is
used as the login, registration, homepage and loading background behind a dark maroon
overlay; dashboards use maroon navigation with white content cards. The palette is
`#800000` maroon, `#500000` dark maroon, `#3B0000` deep maroon, white, `#F5F5F5`
light background and `#D4AF37` gold accents.

## 7. QR attendance design

* Student QR: `CSAPLIBRIX` signed payload containing only a random UUID token plus an
  HMAC signature. No name, ID, email or password is encoded. Tokens are revocable and
  renewable from the student's QR page.
* Entrance QR: staff-only display page showing a signed token that expires after
  `LIBRARY_QR_TOKEN_TTL` seconds (default 180) and refreshes automatically.
* Every scan is validated server-side: signature, expiry, active entrance token, student
  approval status, schedule state, and the one-open-visit rule.
* `record_attendance()` runs inside `transaction.atomic()` with a `SELECT … FOR UPDATE`
  lock on the student row, so simultaneous scans cannot create parallel visits.
  *MySQL does not support partial unique indexes; the row lock plus the single-open-visit
  query is the concurrency guard, and a failed insert is handled defensively.*
* Failed and successful attempts are written to `AttendanceLog`.
* Library-hours enforcement for attendance is a system setting (`attendance_requires_open`).

## 8. AI assistant

`apps/ai_assistant/services.py` retrieves catalog rows from MySQL, builds a grounding
context, and sends it with the student's question to the OpenAI API. The API key is read
from the environment on the server only. If the key is missing, the quota is exhausted or
the request fails, the assistant answers from the same retrieved catalog data and labels
the answer as a *catalog fallback (AI offline)*. Each student has a daily question limit
(`AI_DAILY_LIMIT`), and chat history is stored per student.

**No AI answer is simulated:** when the model cannot be reached, the fallback text is
generated deterministically from database rows and is explicitly marked.

## 9. Security

* Django's password hashing, CSRF protection, template auto-escaping and ORM parameterisation.
* Role checks on every protected view (`role_required`, `admin_required`, `staff_required`).
* Students can only read their own attendance, borrowing and reservation records.
* HTTPS/secure-cookie/HSTS settings activate automatically when `DJANGO_DEBUG=False`.
* Login throttling records attempts per username and IP.
* QR tokens are signed, revocable and time-limited; all scanning is validated server-side.
* Book covers accept only JPG/JPEG/PNG/WEBP up to 5 MB, are re-read with Pillow server-side,
  stored under `media/book_covers/` with random UUID filenames, and fall back to
  `static/images/default-book-cover.png` when absent or missing on disk; backups live
  outside `static/` and `media/`.
* Administrative actions are recorded in the audit trail.

## 10. Backup and restore

Administrators use **Dashboard → Backup & restore** (`/dashboard/backups/`).

1. *Create backup* writes a JSON snapshot to `backups/` (excluded from git and from the web server).
2. *Download* streams the file to an administrator only.
3. *Restore* requires typing the exact filename; a safety snapshot is created first, then
   the fixture is loaded.

Manual equivalent:

```bash
python manage.py dumpdata --exclude sessions --exclude admin --indent 2 > backups/manual.json
python manage.py loaddata backups/manual.json
```

## 11. Testing

```bash
python manage.py test
```

The suite covers authentication, student approval, role permissions, QR token signing and
expiry, time-in/time-out rules, closed-library rejection, circulation approval/return,
reservations, schedule calculations, AI grounding and fallback, and CSV/PDF report export.
See `docs/TEST-RESULTS.md` for the recorded run.

## 12. Deployment

See `docs/DEPLOYMENT.md` for production settings, HTTPS, static collection and a sample
Gunicorn/Nginx configuration. Key steps: set `DJANGO_DEBUG=False`, a strong
`DJANGO_SECRET_KEY`, real `DB_*` values, `DJANGO_ALLOWED_HOSTS`,
`DJANGO_CSRF_TRUSTED_ORIGINS`, then `python manage.py collectstatic` and serve
`staticfiles/` plus `media/` through the web server.
