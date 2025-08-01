import logging
import sys
from django.core.management.base import BaseCommand
from django.test import RequestFactory
from users.models import User
from book_catalog.models import Book
from book_catalog.views import get_book_cover_urls  # Changed import

logger = logging.getLogger(__name__)

BATCH_SIZE = 10000  # Define batch size


class Command(BaseCommand):
    help = "Loads cover URLs for existing books using the get_book_cover_urls view."  # Updated help string

    def handle(self, *args, **options):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        self.stdout.write("Starting to load book cover URLs...")

        # Get a superuser for the request. If no superuser exists, create one.
        try:
            user = User.objects.filter(is_superuser=True).first()
            if not user:
                user = User.objects.create_superuser(
                    "cover_loader", "cover_loader@example.com", "password123"
                )
                self.stdout.write(
                    self.style.WARNING(
                        "Created a temporary superuser 'cover_loader' for this operation."
                    )
                )
        except Exception as e:
            self.stderr.write(
                self.style.ERROR(f"Failed to get or create superuser: {e}")
            )
            return

        factory = RequestFactory()
        books = Book.objects.all()
        total_books = books.count()
        self.stdout.write(f"Found {total_books} books to process.")

        books_to_process = []
        for book in books:
            if not book.cover_url:
                books_to_process.append(book)

        total_books_to_process = len(books_to_process)
        self.stdout.write(
            f"Found {total_books_to_process} books to process for cover URLs."
        )

        for i in range(0, total_books_to_process, BATCH_SIZE):
            batch = books_to_process[i : i + BATCH_SIZE]
            batch_isbns = [book.isbn for book in batch]

            self.stdout.write(
                f"Processing batch {i//BATCH_SIZE + 1}/{(total_books_to_process + BATCH_SIZE - 1)//BATCH_SIZE} "
                f"({len(batch)} books, starting with ISBN: {batch_isbns[0]})..."
            )

            request = factory.get(
                f"/books/get_book_cover_urls/?isbns={','.join(batch_isbns)}"
            )
            request.user = user
            request.internal_call = True  # Set internal_call flag

            try:
                response_data = get_book_cover_urls(request)  # Directly get dictionary
                if "error" in response_data:
                    self.stderr.write(
                        f"Error processing batch (starting with ISBN: {batch_isbns[0]}) - Error: {response_data['error']}"
                    )
                else:
                    cover_urls_data = response_data.get("cover_urls", {})
                    for book in batch:
                        if book.isbn in cover_urls_data:
                            book.cover_url = cover_urls_data[book.isbn]
                            book.save()  # Save individually for now, can optimize with bulk_update later if needed
                            self.stdout.write(
                                f"Successfully updated cover URL for ISBN: {book.isbn}"
                            )
                        else:
                            self.stderr.write(
                                f"No cover URL data found for ISBN: {book.isbn} in batch response."
                            )
            except Exception as e:
                self.stderr.write(
                    self.style.ERROR(
                        f"Exception processing batch (starting with ISBN: {batch_isbns[0]}): {e}"
                    )
                )

        self.stdout.write(self.style.SUCCESS("Finished loading book cover URLs."))
