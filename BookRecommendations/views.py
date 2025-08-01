from django.shortcuts import render
from django.contrib.auth.decorators import login_required

from interactions.models import UserInteraction
from recommendations_engine.engine import get_recommendations, get_popular_books

COLD_START_THRESHOLD = 5  # Same as in book_catalog.views


def home(request):
    recommended_books = []
    cold_start = False
    if request.user.is_authenticated:
        user = request.user
        user_interactions_count = UserInteraction.objects.filter(user=user).count()
        if user_interactions_count < COLD_START_THRESHOLD:
            recommended_books = get_popular_books(
                user, num_recommendations=10
            )  # Get 10 popular books
            cold_start = True
        else:
            recommended_books = get_recommendations(
                user, num_recommendations=10
            )  # Get 10 personalized recommendations

    context = {"recommended_books": recommended_books, "cold_start": cold_start}
    return render(request, "home.html", context)
