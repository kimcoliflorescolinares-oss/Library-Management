# CSAP LIBRIX — Recorded Test Results

Environment used for the recorded run:

| Item | Value |
| --- | --- |
| Date | 2026-12-07 |
| OS | Windows (Git Bash) |
| Python | 3.15.0 (virtual environment `.venv`) |
| Django | 5.2.20 |
| Database | MySQL 8.0.43 (project-local instance on `127.0.0.1:3307`) |
| Command | `python manage.py test --noinput` |
| Result | **89 tests run — OK (0 failures, 0 errors, 0 skipped)** |

```
Ran 89 tests in 42.700s

OK
Destroying test database for alias 'default'...
Found 89 test(s).
```

## What the suite covers

| Area | Representative tests |
| --- | --- |
| Registration | Course is mandatory; duplicate student ID rejected; new students are `pending` and receive a QR credential |
| Authentication | Approved student can sign in (with username **or** student ID); pending and deactivated students cannot; logout clears the session |
| Permissions | Students receive 403 on staff/admin pages; librarians receive 403 on administrator settings and course management; admins can approve and deactivate students |
| Catalog | Availability computed from physical copies (not a manual counter); search filters; archived titles hidden; duplicate ISBN rejected; students cannot open book management |
| Circulation | Request → approval assigns a copy and a due date; availability drops; return restores the copy; damaged return marks the copy damaged; rejection notifies the student; borrowing limit enforced; overdue flag and day count |
| Reservations | Reserve only when no copy is available; duplicate reservation rejected; "mark ready" sets expiry and notifies |
| QR tokens | Student and entrance tokens round-trip; tampered tokens rejected; expired entrance tokens rejected; student QR contains no personal data |
| Attendance rules | First scan = TIME-IN, second = TIME-OUT, third starts a new visit; at most one open visit; staff scans record the librarian; pending students rejected; staff accounts cannot record student attendance; closed library rejected unless explicitly overridden |
| Attendance endpoints | Valid entrance token records attendance over HTTP; expired, forged and revoked tokens return 400 and create no record; unauthenticated scanning redirects; librarian preview records nothing until confirmation; students cannot open the staff scanner |
| Schedule engine | Morning open, lunch break, afternoon open, before opening, after closing, weekend closed, holiday closure, special operating hours, countdown seconds, public status API, invalid schedule rejected |
| AI assistant | Catalog retrieval finds real titles; unrelated queries return nothing; fallback answer is labelled and grounded; daily limit raises; chat history persists; students only; no API key rendered on the page |
| Reports | Attendance report renders live rows; CSV (`text/csv`) and PDF (`%PDF`) exports; inventory and circulation reports; students blocked |
| Page smoke tests | 40+ pages rendered per role (admin, librarian, student) with no template errors; administrator backup creation writes a real snapshot |

## Manual/HTTP checks performed

```
GET /                     200
GET /accounts/login/      200
GET /accounts/register/   200
GET /api/status/          200  -> {"status":"open", ... ,"next_change_label":"Closes at 05:00 PM"}
GET /static/images/csap-logo.png   200
GET /static/images/csap-background.webp  200
GET /static/css/librix.css 200
POST /accounts/login/ (admin)     302 -> /dashboard/
POST /accounts/login/ (student)   302 -> /dashboard/
/dashboard/admin/ 200 · /accounts/students/ 200 · /catalog/ 200 · /catalog/manage/ 200
/circulation/requests/ 200 · /attendance/entrance-qr/ 200 · /reports/ 200 · /dashboard/backups/ 200 · /audit/ 200
/dashboard/student/ 200 · /attendance/my-qr/ 200 (PNG QR generated) · /attendance/scan/ 200 · /assistant/ 200
```

No traceback or server error was written to the runserver log during these checks.

## Known limitations observed while testing

1. **MySQL partial unique indexes.** Django emits `models.W036` for the conditional
   constraints on `Attendance` (one open visit per student), `BorrowTransactionItem`
   and `Reservation`. MySQL does not create them. The rules are still enforced in code
   inside `transaction.atomic()` with `select_for_update()` row locks, and concurrent
   inserts are handled defensively. On PostgreSQL these constraints would be created.
2. **XAMPP's MariaDB 10.4 could not be used.** Django 5.2 requires MariaDB 10.5+ /
   MySQL 8, so a project-local MySQL 8.0.43 instance was started on port 3307. Production
   settings target MySQL 8 on the standard port.
3. **AI provider.** No valid `OPENAI_API_KEY` is configured in this workspace, so the
   assistant ran through its catalog fallback during testing. The fallback path,
   grounding and labelling are covered by automated tests; a live successful OpenAI
   response was **not** observed here and must be confirmed after a key is installed.
4. **Camera scanning.** `html5-qrcode` pages load and are wired to the server endpoints,
   but physical webcam/mobile-camera scanning could not be exercised in this environment.
   Payload validation was tested at the HTTP/API level instead.
5. **Browser appearance.** Pages were verified by HTTP status and rendered HTML, not by a
   visual screenshot review, so pixel-level layout across devices was not inspected.

## Book cover image management (added 2026-12-07)

| Item | Value |
| --- | --- |
| Command | `python manage.py test --noinput` |
| Result | **101 tests run — OK (0 failures, 0 errors, 0 skipped)** |
| Migration | `books.0002_rename_cover_book_cover_image` applied to MySQL (existing book rows preserved) |

```
Ran 101 tests in 19.078s

OK
Destroying test database for alias 'default'...
Found 101 test(s).
```

Cover-specific tests (`apps/books/tests.py`, `BookCoverTests`) exercise real file storage in a
temporary `MEDIA_ROOT`:

| Scenario | Verified behaviour |
| --- | --- |
| Add book with a cover | File written under `media/book_covers/` with a random UUID filename, path stored in MySQL, form redirects |
| Add book without a cover | Field empty, `cover_url` resolves to `/static/images/default-book-cover.png` |
| Replace a cover | New file stored, previous file deleted from storage, database points at the new file |
| Remove a cover | Stored file deleted, field cleared, success message shown, placeholder displayed |
| Remove when none exists | Informational message, no error |
| Invalid extension (`.txt`) | Rejected server-side with "Unsupported file type"; no book row created |
| Corrupt/fake image (`.png`) | Rejected server-side as unreadable; no book row created |
| Oversized file (> 5 MB) | Rejected by `validate_cover_size`; no book row created |
| Student OPAC | Catalog and detail pages render the uploaded cover URL plus the default placeholder for coverless titles |
| Missing file on disk | `has_cover` is false and `cover_url` falls back to the placeholder (no broken image) |
| Student permissions | Create/edit/remove all return 403; upload attempt writes no file and no book |

Live-database check performed with a Django test client against the running MySQL database
(`.local/check_cover_pages.py`), demo password hashes restored afterwards:

```
librarian login: True
catalog 200 · manage books 200 · add book form 200 · edit book form 200
all four pages reference book-cover markup and default-book-cover.png
add/edit forms contain the "Upload Book Picture" control
student login: True · student catalog 200 · student add book 403 · student remove cover 403
GET /static/images/default-book-cover.png  200  image/png  28,570 bytes
```

Not exercised: a real browser file-picker flow (the preview is JavaScript-driven and was not
clicked through), and visual inspection of the cover cards at tablet/mobile widths.
