"""Seed CSAP LIBRIX with official courses, the library schedule and settings.

Usage:
    python manage.py seed_csap                # courses, schedules, settings, categories
    python manage.py seed_csap --with-books   # also add a demo catalog with copies
"""
from datetime import time
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.books.models import Book, BookCategory, BookCopy
from apps.core.models import SystemSetting
from apps.core.views import DEFAULT_SETTINGS
from apps.courses.models import Course
from apps.schedules.models import LibrarySchedule

COURSES = [
    ("Bachelor of Science in Accounting Technology", "BSAcT"),
    ("Bachelor of Science in Criminology", "BSCrim"),
    ("Bachelor of Science in Education", "BSEd"),
    ("Bachelor of Science in Information Systems", "BSIS"),
    ("Bachelor of Science in Nursing", "BSN"),
    ("Bachelor of Science in Engineering", "BSEng"),
    ("Bachelor of Science in Office Administration", "BSOA"),
    ("Bachelor of Science in Psychology", "BS Psych"),
    ("Bachelor of Science in Tourism Management", "BSTM"),
]

CATEGORIES = [
    ("Filipiniana", "Philippine literature, history and culture."),
    ("Science and Technology", "Natural sciences, computing and engineering."),
    ("Mathematics", "Algebra, statistics and applied mathematics."),
    ("Literature", "Novels, poetry and literary criticism."),
    ("Social Sciences", "Psychology, sociology and political science."),
    ("Business and Accountancy", "Management, accounting and entrepreneurship."),
    ("Health and Nursing", "Nursing practice and health sciences."),
    ("Education", "Teaching methods and educational theory."),
    ("Criminology", "Criminal justice, law and forensics."),
    ("Reference", "Dictionaries, encyclopedias and general references."),
]

DEMO_BOOKS = [
    ("9789712340001", "Noli Me Tangere", "Jose Rizal", "Anvil Publishing", 2006,
     "Filipiniana", "A-01", 3),
    ("9789712340002", "El Filibusterismo", "Jose Rizal", "Anvil Publishing", 2007,
     "Filipiniana", "A-02", 2),
    ("9780132350884", "Clean Code", "Robert C. Martin", "Prentice Hall", 2008,
     "Science and Technology", "B-04", 2),
    ("9780262033848", "Introduction to Algorithms", "Thomas H. Cormen",
     "MIT Press", 2009, "Science and Technology", "B-05", 1),
    ("9780321641627", "Fundamentals of Nursing", "Patricia A. Potter",
     "Elsevier", 2016, "Health and Nursing", "C-01", 3),
    ("9781284126590", "Management and Cost Accounting", "Colin Drury",
     "Cengage Learning", 2018, "Business and Accountancy", "D-02", 2),
    ("9781133606532", "Introduction to Psychology", "James W. Kalat",
     "Cengage Learning", 2016, "Social Sciences", "E-03", 2),
    ("9780134444139", "Educational Psychology", "Anita Woolfolk",
     "Pearson", 2019, "Education", "F-01", 2),
    ("9781285061089", "Criminal Justice in Action", "Larry K. Gaines",
     "Cengage Learning", 2015, "Criminology", "G-02", 1),
    ("9789712730001", "Philippine History and Government", "Sonia M. Zaide",
     "All-Nations Publishing", 2014, "Filipiniana", "A-05", 2),
    ("9780078022159", "Principles of Statistics", "David P. Doane",
     "McGraw-Hill", 2017, "Mathematics", "H-01", 2),
    ("9780143127741", "Contemporary Philippine Literature", "Various Authors",
     "Penguin Random House", 2020, "Literature", "I-03", 2),
]


class Command(BaseCommand):
    help = "Seed official CSAP LIBRIX reference data (courses, schedule, settings)."

    def add_arguments(self, parser):
        parser.add_argument("--with-books", action="store_true",
                            help="Also create a demo catalog with physical copies.")

    def handle(self, *args, **options):
        created_courses = 0
        for name, code in COURSES:
            _, created = Course.objects.get_or_create(
                name=name, defaults={"code": code, "is_active": True},
            )
            created_courses += int(created)

        schedule_created = 0
        for weekday in range(7):
            defaults = {
                "is_open": weekday < 5,
                "morning_start": time(8, 0),
                "morning_end": time(12, 0),
                "afternoon_start": time(13, 0),
                "afternoon_end": time(17, 0),
            }
            _, created = LibrarySchedule.objects.get_or_create(
                day_of_week=weekday, defaults=defaults,
            )
            schedule_created += int(created)

        for key, value, label in DEFAULT_SETTINGS:
            SystemSetting.objects.get_or_create(
                key=key, defaults={"value": value, "label": label},
            )

        categories_created = 0
        for name, description in CATEGORIES:
            _, created = BookCategory.objects.get_or_create(
                name=name, defaults={"description": description},
            )
            categories_created += int(created)

        books_created = 0
        if options["with_books"]:
            for isbn, title, author, publisher, year, category_name, shelf, copies in DEMO_BOOKS:
                category = BookCategory.objects.get(name=category_name)
                book, created = Book.objects.get_or_create(
                    isbn=isbn,
                    defaults={
                        "title": title, "author": author, "publisher": publisher,
                        "publication_year": year, "category": category,
                        "shelf_location": shelf,
                        "description": f"{title} by {author}. Available at {shelf}.",
                    },
                )
                if created:
                    books_created += 1
                    for index in range(1, copies + 1):
                        BookCopy.objects.create(
                            book=book,
                            copy_code=f"{category_name[:3].upper()}-{book.pk:04d}-{index:02d}",
                            acquisition_date=timezone.localdate(),
                            condition=BookCopy.Condition.GOOD,
                        )

        self.stdout.write(self.style.SUCCESS(
            f"Seed complete — courses +{created_courses}, schedules +{schedule_created}, "
            f"categories +{categories_created}, books +{books_created}."
        ))
