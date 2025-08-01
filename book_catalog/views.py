from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.core.paginator import Paginator
import json
import random
import requests
import logging

# Get an instance of a logger
logger = logging.getLogger(__name__)

from book_catalog.models import Book
from interactions.models import UserInteraction
from recommendations_engine.engine import (
    get_recommendations,
    get_popular_books,
    get_random_books,
    get_graph_like_recommendations,
)

COLD_START_THRESHOLD = 15  # Number of interactions before personalized recommendations


@login_required
def book_swipe_view(request):
    """Renders the main book swipe interface.

    Requires user to be logged in.
    """
    return render(request, "book_catalog/book_swipe.html")


@login_required
def get_next_book(request):
    logging.info("Entering get_next_book function.")
    user = request.user
    interacted_books_isbn = UserInteraction.objects.filter(user=user).values_list(
        "book__isbn", flat=True
    )

    mode = request.GET.get("mode", "auto")  # Get the selected mode, default to 'auto'
    logging.info(f"Recommendation mode selected: {mode}")

    next_book = None
    recommendation_source = ""

    if UserInteraction.objects.filter(user=user).count() < COLD_START_THRESHOLD:
        logging.info("Cold start detected. Fetching popular books.")
        # Cold start: provide popular books not yet interacted with
        recommended_books = get_popular_books(user, num_recommendations=1)
        next_book = next(
            (
                book
                for book in recommended_books
                if book.isbn not in interacted_books_isbn
            ),
            None,
        )
        recommendation_source = "Cold Start (Popular)"
        logging.info(
            f"Cold start recommendations obtained. Source: {recommendation_source}"
        )
    else:
        if mode == "svd":
            logging.info("Fetching SVD recommendations.")
            recommended_books = get_recommendations(user, num_recommendations=1)
            recommendation_source = "SVD"
            logging.info(
                f"SVD recommendations obtained. Count: {len(recommended_books)}"
            )
        elif mode == "graph":
            logging.info("Fetching Graph-like recommendations.")
            recommended_books = get_graph_like_recommendations(
                user, num_recommendations=1
            )
            recommendation_source = "Graph-like"
            logging.info(
                f"Graph-like recommendations obtained. Count: {len(recommended_books)}"
            )
        elif mode == "popular":
            logging.info("Fetching Popular recommendations.")
            recommended_books = get_popular_books(user, num_recommendations=1)
            recommendation_source = "Popular"
            logging.info(
                f"Popular recommendations obtained. Count: {len(recommended_books)}"
            )
        elif mode == "random":
            logging.info("Fetching Random recommendations.")
            recommended_books = get_random_books(user, num_recommendations=1)
            recommendation_source = "Random"
            logging.info(
                f"Random recommendations obtained. Count: {len(recommended_books)}"
            )
        else:  # 'auto' mode or invalid mode
            logging.info("Auto recommendation mode selected.")
            # Original logic: 5% random, 95% personalized (50/50 SVD/Graph)
            if random.random() < 0.05:
                logging.info("Auto mode: Random book selected.")
                available_books = Book.objects.exclude(isbn__in=interacted_books_isbn)
                if available_books.exists():
                    next_book = random.choice(available_books)
                else:
                    next_book = None
                recommendation_source = "Random"
            else:
                if random.random() < 0.5:
                    logging.info("Auto mode: SVD recommendations selected.")
                    recommended_books = get_recommendations(user, num_recommendations=1)
                    recommendation_source = "SVD"
                    logging.info(
                        f"Auto mode SVD recommendations obtained. Count: {len(recommended_books)}"
                    )
                else:
                    logging.info("Auto mode: Graph-like recommendations selected.")
                    recommended_books = get_graph_like_recommendations(
                        user, num_recommendations=1
                    )
                    recommendation_source = "Graph-like"
                    logging.info(
                        f"Auto mode Graph-like recommendations obtained. Count: {len(recommended_books)}"
                    )

        if next_book is None:  # If next_book wasn't set by random choice in 'auto' mode
            next_book = next(
                (
                    book
                    for book in recommended_books
                    if book.isbn not in interacted_books_isbn
                ),
                None,
            )

    if next_book:
        logging.info(
            f"Next book selected: {next_book.title} (ISBN: {next_book.isbn}), Source: {recommendation_source}"
        )
        book_data = {
            "isbn": next_book.isbn,
            "title": next_book.title,
            "author": next_book.author,
            "publication_year": next_book.publication_year,
            "publisher": next_book.publisher,
            "description": next_book.description,
            "source": recommendation_source,  # Add source to book_data
        }
        logging.info("Returning JSON response with book data.")
        return JsonResponse({"book": book_data})
    else:
        logging.info("No more books to recommend.")
        return JsonResponse({"book": None, "message": "No more books to recommend."})


@login_required
@csrf_exempt  # Temporarily for testing, will be removed or secured properly later
def record_interaction(request):
    logging.info("Entering record_interaction function.")
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            isbn = data.get("isbn")
            interaction_type = data.get("interaction_type")
            user = request.user
            logging.info(
                f"Recording interaction for user {user.username}, ISBN: {isbn}, Type: {interaction_type}"
            )

            book = Book.objects.get(isbn=isbn)
            logging.info(f"Book found: {book.title}")

            # Map interaction type to rating value
            rating_value = None
            if interaction_type == "LIKE":
                rating_value = 5
            elif interaction_type == "DISLIKE":
                rating_value = 1
            # For 'SKIP', rating_value remains None
            logging.info(f"Mapped rating value: {rating_value}")

            UserInteraction.objects.update_or_create(
                user=user,
                book=book,
                defaults={
                    "interaction_type": interaction_type,
                    "rating_value": rating_value,
                },
            )
            logging.info("Interaction recorded successfully.")
            return JsonResponse(
                {"status": "success", "message": "Interaction recorded."}
            )
        except Book.DoesNotExist:
            logging.error(f"Book not found for ISBN: {isbn}")
            return JsonResponse(
                {"status": "error", "message": "Book not found."}, status=404
            )
        except json.JSONDecodeError:
            logging.error("Invalid JSON received in record_interaction.")
            return JsonResponse(
                {"status": "error", "message": "Invalid JSON."}, status=400
            )
        except Exception as e:
            logging.error(f"Error in record_interaction: {e}", exc_info=True)
            return JsonResponse({"status": "error", "message": str(e)}, status=500)
    logging.warning("Invalid request method for record_interaction.")
    return JsonResponse(
        {"status": "error", "message": "Invalid request method."}, status=405
    )


def get_book_cover_urls(request):
    logging.info("Entering get_book_cover_urls function.")
    isbns_param = request.GET.get("isbns")
    size = request.GET.get("size", "M")  # Default to medium size
    if not isbns_param:
        logging.warning("ISBNs are required for get_book_cover_urls.")
        if getattr(request, "internal_call", False):
            return {"error": "ISBNs are required"}
        else:
            return JsonResponse({"error": "ISBNs are required"}, status=400)

    isbns = [isbn.strip() for isbn in isbns_param.split(",")]
    logging.info(f"Fetching covers for ISBNs: {', '.join(isbns)}, Size: {size}")

    cover_urls_data = {}
    books_to_update = []

    existing_books = Book.objects.filter(isbn__in=isbns)
    isbns_to_fetch = []
    for book in existing_books:
        if book.cover_url:
            cover_urls_data[book.isbn] = book.cover_url
            logging.info(f"Returning cached cover URL for ISBN: {book.isbn}")
        else:
            isbns_to_fetch.append(book.isbn)

    if not isbns_to_fetch:
        if getattr(request, "internal_call", False):
            return {"cover_urls": cover_urls_data}
        else:
            return JsonResponse({"cover_urls": cover_urls_data})

    for isbn in isbns_to_fetch:
        cover_url = f"https://covers.openlibrary.org/b/isbn/{isbn}-{size}.jpg"
        cover_urls_data[isbn] = cover_url
        book_obj = next((b for b in existing_books if b.isbn == isbn), None)
        if book_obj:
            book_obj.cover_url = cover_url
            books_to_update.append(book_obj)
        logging.info(f"Constructed and added cover URL for ISBN: {isbn}")

    if books_to_update:
        Book.objects.bulk_update(books_to_update, ["cover_url"])
        logging.info(f"Bulk updated cover URLs for {len(books_to_update)} books.")

    if getattr(request, "internal_call", False):
        return {"cover_urls": cover_urls_data}
    else:
        return JsonResponse({"cover_urls": cover_urls_data})


def get_book_genres(request):
    logging.info("Entering get_book_genres function.")
    isbns_param = request.GET.get("isbns")
    if not isbns_param:
        logging.warning("ISBNs are required for get_book_genres.")
        return JsonResponse({"error": "ISBNs are required"}, status=400)

    isbns = [isbn.strip() for isbn in isbns_param.split(",")]
    logging.info(f"Fetching genres for ISBNs: {', '.join(isbns)}")

    genres_data = {}
    books_to_update = []

    # Filter out ISBNs for books that already have a genre
    existing_books = Book.objects.filter(isbn__in=isbns)
    isbns_to_fetch = []
    for book in existing_books:
        if book.genre and book.genre != "_Unknown":
            genres_data[book.isbn] = book.genre
            logging.info(f"Returning cached genre for ISBN: {book.isbn}")
        else:
            isbns_to_fetch.append(book.isbn)

    if not isbns_to_fetch:
        return JsonResponse({"genres": genres_data})

    try:
        # Fetch genres from Open Library API for all remaining ISBNs
        bibkeys = ",".join([f"ISBN:{isbn}" for isbn in isbns_to_fetch])

        # Try jscmd=details first
        open_library_url_details = f"https://openlibrary.org/api/books?bibkeys={bibkeys}&format=json&jscmd=details"
        response_details = requests.get(open_library_url_details)
        response_details.raise_for_status()
        data_details = response_details.json()

        # Try jscmd=data if details didn't provide enough info
        open_library_url_data = f"https://openlibrary.org/api/books?bibkeys={bibkeys}&format=json&jscmd=data"
        response_data = requests.get(open_library_url_data)
        response_data.raise_for_status()
        data_data = response_data.json()

        for isbn in isbns_to_fetch:
            genre_string = "_Unknown"
            all_genres = set()

            # Process details response first
            if f"ISBN:{isbn}" in data_details:
                book_data_details = data_details[f"ISBN:{isbn}"]
                if "details" in book_data_details:
                    details = book_data_details["details"]
                    if "genres" in details:
                        for genre in details["genres"]:
                            all_genres.add(genre)
                    if "subjects" in details:
                        for subject in details["subjects"]:
                            all_genres.add(subject)
                    if "subject_place" in details:
                        for place in details["subject_place"]:
                            all_genres.add(place)
                    if "subject_time" in details:
                        for time in details["subject_time"]:
                            all_genres.add(time)

            # If no genres found from details, try data response
            if not all_genres and f"ISBN:{isbn}" in data_data:
                book_data_data = data_data[f"ISBN:{isbn}"]
                if "subjects" in book_data_data:
                    for subject in book_data_data["subjects"]:
                        if isinstance(subject, dict) and "name" in subject:
                            all_genres.add(subject["name"])
                        elif isinstance(subject, str):
                            all_genres.add(subject)

            genre_string = ", ".join(list(all_genres)[:7])
            if not genre_string:
                genre_string = "_Unknown"

            genres_data[isbn] = genre_string
            # Prepare book for bulk update
            book_obj = next((b for b in existing_books if b.isbn == isbn), None)
            if book_obj:
                book_obj.genre = genre_string
                books_to_update.append(book_obj)
            logging.info(f"Fetched genre '{genre_string}' for ISBN: {isbn}")

        # Bulk update books
        if books_to_update:
            Book.objects.bulk_update(books_to_update, ["genre"])
            logging.info(f"Bulk updated genres for {len(books_to_update)} books.")

        if getattr(request, "internal_call", False):
            return {"genres": genres_data}
        else:
            return JsonResponse({"genres": genres_data})

    except requests.exceptions.RequestException as e:
        logging.error(
            f"Error fetching genres from Open Library for ISBNs {', '.join(isbns_to_fetch)}: {e}",
            exc_info=True,
        )
        if getattr(request, "internal_call", False):
            return {"error": f"Error fetching genres from Open Library: {e}"}
        else:
            return JsonResponse(
                {"error": f"Error fetching genres from Open Library: {e}"}, status=500
            )
    except json.JSONDecodeError:
        logging.error(
            f"Error decoding JSON from Open Library API for ISBNs {', '.join(isbns_to_fetch)}.",
            exc_info=True,
        )
        if getattr(request, "internal_call", False):
            return {"error": "Error decoding JSON from Open Library API."}
        else:
            return JsonResponse(
                {"error": "Error decoding JSON from Open Library API."}, status=500
            )
    except Exception as e:
        logging.error(f"An unexpected error occurred: {e}", exc_info=True)
        if getattr(request, "internal_call", False):
            return {"error": f"An unexpected error occurred: {e}"}
        else:
            return JsonResponse(
                {"error": f"An unexpected error occurred: {e}"}, status=500
            )


def get_book_summaries(request):
    logging.info("Entering get_book_summaries function.")
    isbns_param = request.GET.get("isbns")
    if not isbns_param:
        logging.warning("ISBNs are required for get_book_summaries.")
        if getattr(request, "internal_call", False):
            return {"error": "ISBNs are required"}
        else:
            return JsonResponse({"error": "ISBNs are required"}, status=400)

    isbns = [isbn.strip() for isbn in isbns_param.split(",")]
    logging.info(f"Fetching summaries for ISBNs: {', '.join(isbns)}")

    summaries_data = {}
    books_to_update = []

    existing_books = Book.objects.filter(isbn__in=isbns)
    isbns_to_fetch = []
    for book in existing_books:
        if book.description and book.description != "_Unknown":
            summaries_data[book.isbn] = book.description
            logging.info(f"Returning cached summary for ISBN: {book.isbn}")
        else:
            isbns_to_fetch.append(book.isbn)

    if not isbns_to_fetch:
        if getattr(request, "internal_call", False):
            return {"summaries": summaries_data}
        else:
            return JsonResponse({"summaries": summaries_data})

    try:
        bibkeys = ",".join([f"ISBN:{isbn}" for isbn in isbns_to_fetch])
        open_library_url = f"https://openlibrary.org/api/books?bibkeys={bibkeys}&format=json&jscmd=details"
        response = requests.get(open_library_url)
        response.raise_for_status()
        data = response.json()

        for isbn in isbns_to_fetch:
            summary = ""
            if f"ISBN:{isbn}" in data:
                book_data = data[f"ISBN:{isbn}"]
                if "details" in book_data:
                    details_dict = book_data["details"]
                    if "description" in details_dict:
                        description_field = details_dict["description"]
                        if isinstance(description_field, dict):
                            summary = description_field.get("value", summary)
                        else:
                            summary = description_field

            summary = summary.strip()
            if not summary:
                summary = "_Unknown"

            summaries_data[isbn] = summary
            book_obj = next((b for b in existing_books if b.isbn == isbn), None)
            if book_obj:
                book_obj.description = summary
                books_to_update.append(book_obj)
            logging.info(f"Fetched summary for ISBN: {isbn}: {summary}")

        if books_to_update:
            Book.objects.bulk_update(books_to_update, ["description"])
            logging.info(f"Bulk updated summaries for {len(books_to_update)} books.")

        if getattr(request, "internal_call", False):
            return {"summaries": summaries_data}
        else:
            return JsonResponse({"summaries": summaries_data})

    except requests.exceptions.RequestException as e:
        logging.error(
            f"Error fetching summaries from Open Library for ISBNs {', '.join(isbns_to_fetch)}: {e}",
            exc_info=True,
        )
        if getattr(request, "internal_call", False):
            return {"error": f"Error fetching summaries from Open Library: {e}"}
        else:
            return JsonResponse(
                {"error": f"Error fetching summaries from Open Library: {e}"}, status=500
            )
    except json.JSONDecodeError:
        logging.error(
            f"Error decoding JSON from Open Library API for ISBNs {', '.join(isbns_to_fetch)}.",
            exc_info=True,
        )
        if getattr(request, "internal_call", False):
            return {"error": "Error decoding JSON from Open Library API."}
        else:
            return JsonResponse(
                {"error": "Error decoding JSON from Open Library API."}, status=500
            )
    except Exception as e:
        logging.error(f"An unexpected error occurred: {e}", exc_info=True)
        if getattr(request, "internal_call", False):
            return {"error": f"An unexpected error occurred: {e}"}
        else:
            return JsonResponse(
                {"error": f"An unexpected error occurred: {e}"}, status=500
            )

def get_book_summary(request):
    logging.info("Entering get_book_summary alias function.")
    isbn = request.GET.get("isbn")
    if not isbn:
        logging.warning("ISBN is required for get_book_summary.")
        return JsonResponse({"error": "ISBN is required"}, status=400)

    # Create a dummy request object for the internal call to get_book_summaries
    from django.test import RequestFactory
    factory = RequestFactory()
    internal_request = factory.get(f"/books/get_book_summaries/?isbns={isbn}")
    internal_request.user = request.user # Pass the user from the original request
    internal_request.internal_call = True # Mark as internal call

    response_data = get_book_summaries(internal_request)

    if "error" in response_data:
        return JsonResponse({"error": response_data["error"]}, status=500)
    else:
        summary = response_data.get("summaries", {}).get(isbn, "_Unknown")
        return JsonResponse({"summary": summary})


def search_books(request):
    query = request.GET.get("q", "")
    filter_by = request.GET.get(
        "filter_by", "all"
    )  # Get filter_by parameter, default to "all"
    books_list = Book.objects.all()

    if query:
        if filter_by == "all":
            books_list = books_list.filter(
                Q(title__icontains=query)
                | Q(author__icontains=query)
                | Q(genre__icontains=query)
                | Q(description__icontains=query)
            ).distinct()
        elif filter_by == "tag":  # Corresponds to genre
            books_list = books_list.filter(genre__icontains=query).distinct()
        elif filter_by == "summary":  # Corresponds to description
            books_list = books_list.filter(description__icontains=query).distinct()
        elif filter_by == "author":
            books_list = books_list.filter(author__icontains=query).distinct()
        elif filter_by == "isbn":
            books_list = books_list.filter(isbn__icontains=query).distinct()
        # No specific filter for "title" as it's covered by "all" and can be added if needed

    paginator = Paginator(books_list, 24)  # Show 24 books per page
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        "book_catalog/search.html",
        {
            "query": query,
            "page_obj": page_obj,
            "filter_by": filter_by,
            "paginator": paginator,
        },
    )
