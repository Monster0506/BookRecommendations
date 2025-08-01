import logging
import sys
import os
from datetime import datetime
from django.core.management.base import BaseCommand
from django.test import RequestFactory
from users.models import User
from book_catalog.models import Book
from book_catalog.views import get_book_summaries  # Changed import

logger = logging.getLogger(__name__)

BATCH_SIZE = 100  # Define batch size
FAILED_ISBN_LOG_FILE = os.path.join("data", "failed_summary_updates.log")


class Command(BaseCommand):
    help = "Loads summaries for existing books using the get_book_summaries view."

    def handle(self, *args, **options):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        self.stdout.write("Starting to load book summaries...")

        # Ensure the data directory exists
        os.makedirs(os.path.dirname(FAILED_ISBN_LOG_FILE), exist_ok=True)

        def _log_failed_isbns(isbns, reason):
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(FAILED_ISBN_LOG_FILE, "a", encoding="utf-8") as f:
                for isbn in isbns:
                    f.write(f"{timestamp} - ISBN: {isbn} - Reason: {reason}\n")

        # Get a superuser for the request. If no superuser exists, create one.
        try:
            user = User.objects.filter(is_superuser=True).first()
            if not user:
                user = User.objects.create_superuser(
                    "summary_loader", "summary_loader@example.com", "password123"
                )
                self.stdout.write(
                    self.style.WARNING(
                        "Created a temporary superuser 'summary_loader' for this operation."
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
            if not book.description or book.description == "_Unknown":
                books_to_process.append(book)

        total_books_to_process = len(books_to_process)
        self.stdout.write(
            f"Found {total_books_to_process} books to process for summaries."
        )
        self.stdout.write(
            f"Omitting {total_books - total_books_to_process} books with known summaries."
        )

        successful_batches_count = 0
        initial_failed_batches = []
        num_batches = (total_books_to_process + BATCH_SIZE - 1) // BATCH_SIZE
        self.stdout.write(
            f"Processing in {num_batches} batches of size {BATCH_SIZE}..."
        )

        for i in range(0, total_books_to_process, BATCH_SIZE):
            batch_books = books_to_process[i : i + BATCH_SIZE]
            batch_isbns = [book.isbn for book in batch_books]
            batch_identifier = f"Batch {i//BATCH_SIZE + 1}/{num_batches} (starting with ISBN: {batch_isbns[0]})"

            self.stdout.write(
                f"Processing {batch_identifier} ({len(batch_books)} books)..."
            )

            request = factory.get(
                f"/books/get_book_summaries/?isbns={','.join(batch_isbns)}"
            )
            request.user = user
            request.internal_call = True  # Set internal_call flag

            try:
                response_data = get_book_summaries(request)  # Directly get dictionary
                if "error" in response_data:
                    error_message = response_data["error"]
                    self.stderr.write(
                        self.style.ERROR(
                            f"Error processing {batch_identifier} - Error: {error_message}"
                        )
                    )
                    _log_failed_isbns(batch_isbns, f"API Error: {error_message}")
                    initial_failed_batches.append(batch_isbns)
                else:
                    summaries_data = response_data.get("summaries", {})
                    books_to_update_in_batch = []
                    batch_success = True
                    for book in batch_books:
                        if book.isbn in summaries_data:
                            book.description = summaries_data[book.isbn]
                            books_to_update_in_batch.append(book)
                        else:
                            self.stderr.write(
                                self.style.WARNING(
                                    f"No summary data found for ISBN: {book.isbn} in {batch_identifier} response."
                                )
                            )
                            _log_failed_isbns(
                                [book.isbn], "No summary data in response"
                            )
                            batch_success = False

                    if books_to_update_in_batch:
                        Book.objects.bulk_update(
                            books_to_update_in_batch, ["description"]
                        )

                    if batch_success:
                        successful_batches_count += 1
                    else:
                        initial_failed_batches.append(batch_isbns)
            except Exception as e:
                self.stderr.write(
                    self.style.ERROR(f"Exception processing {batch_identifier}: {e}")
                )
                _log_failed_isbns(batch_isbns, f"Exception: {e}")
                initial_failed_batches.append(batch_isbns)

        self.stdout.write(
            self.style.SUCCESS("Initial summary loading phase completed.")
        )

        retried_successful_batches_count = 0
        final_failed_batches = []

        if initial_failed_batches:
            self.stdout.write(
                self.style.WARNING(
                    f"Attempting to retry {len(initial_failed_batches)} failed batches..."
                )
            )
            for batch_isbns in initial_failed_batches:
                batch_identifier = f"Retry batch (starting with ISBN: {batch_isbns[0]})"
                self.stdout.write(f"Retrying {batch_identifier}...")

                # Re-fetch books for the batch to ensure they are up-to-date
                batch_books_retry = Book.objects.filter(isbn__in=batch_isbns)

                request = factory.get(
                    f"/books/get_book_summaries/?isbns={','.join(batch_isbns)}"
                )
                request.user = user
                request.internal_call = True

                try:
                    response_data = get_book_summaries(request)
                    if "error" in response_data:
                        error_message = response_data["error"]
                        self.stderr.write(
                            self.style.ERROR(
                                f"Error retrying {batch_identifier} - Error: {error_message}"
                            )
                        )
                        _log_failed_isbns(
                            batch_isbns, f"Retry API Error: {error_message}"
                        )
                        final_failed_batches.append(batch_isbns)
                    else:
                        summaries_data = response_data.get("summaries", {})
                        books_to_update_in_retry = []
                        batch_success = True
                        for book in batch_books_retry:
                            if book.isbn in summaries_data:
                                book.description = (
                                    summaries_data[book.isbn]
                                    if summaries_data[book.isbn] != "_Unknown"
                                    else "_Unknown"
                                )
                                books_to_update_in_retry.append(book)
                            else:
                                self.stderr.write(
                                    self.style.WARNING(
                                        f"No summary data found for ISBN: {book.isbn} in {batch_identifier} retry response."
                                    )
                                )
                                _log_failed_isbns(
                                    [book.isbn], "No summary data in retry response"
                                )
                                batch_success = False

                        if books_to_update_in_retry:
                            Book.objects.bulk_update(
                                books_to_update_in_retry, ["description"]
                            )

                        if batch_success:
                            retried_successful_batches_count += 1
                        else:
                            final_failed_batches.append(batch_isbns)
                except Exception as e:
                    self.stderr.write(
                        self.style.ERROR(f"Exception retrying {batch_identifier}: {e}")
                    )
                    _log_failed_isbns(batch_isbns, f"Retry Exception: {e}")
                    final_failed_batches.append(batch_isbns)

        self.stdout.write(self.style.SUCCESS("\n--- Summary Loading Summary ---"))
        self.stdout.write(
            f"Total books considered for summary processing: {total_books_to_process}"
        )
        self.stdout.write(f"Initially failed batches: {len(initial_failed_batches)}")
        self.stdout.write(
            f"Successfully retried batches: {retried_successful_batches_count}"
        )
        self.stdout.write(
            f"Batches that failed after retry: {len(final_failed_batches)}"
        )

        if final_failed_batches:
            self.stdout.write(
                self.style.ERROR("The following batches failed even after retry:")
            )
            for batch_isbns in final_failed_batches:
                self.stdout.write(
                    self.style.ERROR(f"  ISBNs: {', '.join(batch_isbns)}")
                )

        self.stdout.write(self.style.SUCCESS("Finished loading book summaries."))
