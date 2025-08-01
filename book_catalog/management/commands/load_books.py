import csv
import os
import sys
from django.core.management.base import BaseCommand
from book_catalog.models import Book


class Command(BaseCommand):
    help = "Loads books from BX-Books.csv into the database"

    def handle(self, *args, **options):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        data_dir = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "data"
        )
        books_csv_path = os.path.join(data_dir, "Books.csv")

        self.stdout.write(f"Loading books from {books_csv_path}...")

        with open(books_csv_path, "r", encoding="latin-1") as file:
            reader = csv.reader(file, delimiter=";")
            next(reader)  # Skip header row
            for i, row in enumerate(reader):
                if len(row) == 5:
                    isbn, title, author, year, publisher = row
                    try:
                        year = int(year) if year.isdigit() else None
                    except ValueError:
                        year = None

                    book, created = Book.objects.get_or_create(
                        isbn=isbn,
                        defaults={
                            'title': title,
                            'author': author,
                            'publication_year': year,
                            'publisher': publisher,
                        }
                    )
                    if created:
                        self.stdout.write(f"Created book: {title}")
                    else:
                        self.stdout.write(f"Book with ISBN {isbn} already exists: {title}")
                    if i % 1000 == 0:
                        self.stdout.write(f"Processed {i} books...")
                else:
                    self.stdout.write(
                        f"Skipping row {i} due to incorrect column count: {row}"
                    )

        self.stdout.write(self.style.SUCCESS("Successfully loaded books."))
