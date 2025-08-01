import pandas as pd
import pandas as pd
from surprise import Dataset, Reader, SVD, accuracy
from surprise.model_selection import train_test_split, GridSearchCV
from surprise.dump import dump, load
import joblib
import os
import logging

from django.conf import settings
from interactions.models import UserInteraction
from book_catalog.models import Book
from django.contrib.auth import get_user_model

User = get_user_model()

_ALGO = None  # Global variable to store the loaded model

# Configure logging
logger = logging.getLogger(__name__)

MODEL_PATH = os.path.join(settings.BASE_DIR, "trained_models", "surprise_model.pkl")


def load_dataset():
    """Loads user interaction data from the Django database into a Surprise Dataset object.

    Returns:
        surprise.Dataset: A Surprise Dataset object, or None if no data is available.
    """
    # Fetch all user interactions efficiently using .values()
    interactions_data = UserInteraction.objects.filter(
        rating_value__isnull=False
    ).values("user_id", "book__isbn", "rating_value")

    if not interactions_data.exists():
        logger.info("No interaction data available to load dataset.")
        return None

    df = pd.DataFrame(list(interactions_data))
    # Rename columns to match what Surprise expects directly
    df = df.rename(
        columns={
            "user_id": "user_id",
            "book__isbn": "book_isbn",
            "rating_value": "rating",
        }
    )

    # A Reader is needed to parse the file or DataFrame
    reader = Reader(rating_scale=(1, 5))

    # Load the dataset from the pandas DataFrame
    dataset = Dataset.load_from_df(df[["user_id", "book_isbn", "rating"]], reader)
    return dataset


def train_and_save_model():
    """Trains the recommendation model using SVD and saves it to disk.

    The model is evaluated using RMSE and MAE on a test set.
    """
    logger.info("Attempting to load dataset for model training...")
    dataset = load_dataset()
    if dataset is None:
        logger.warning("No data to train the model. Aborting training.")
        return

    param_grid = {
        "n_epochs": [20, 30],
        "lr_all": [0.005, 0.01],
        "reg_all": [0.02, 0.05],
        "n_factors": [50, 100],
    }

    logger.info(f"Starting GridSearchCV with parameters: {param_grid}")
    gs = GridSearchCV(SVD, param_grid, measures=["rmse", "mae"], cv=3, n_jobs=-1)

    gs.fit(dataset)

    logger.info(f"Best RMSE score: {gs.best_score['rmse']:.4f}")
    logger.info(f"Best parameters for RMSE: {gs.best_params['rmse']}")

    logger.info(f"Best MAE score: {gs.best_score['mae']:.4f}")
    logger.info(f"Best parameters for MAE: {gs.best_params['mae']}")

    best_params = gs.best_params["rmse"]
    algo = SVD(
        n_epochs=best_params["n_epochs"],
        lr_all=best_params["lr_all"],
        reg_all=best_params["reg_all"],
        n_factors=best_params["n_factors"],
    )

    full_trainset = dataset.build_full_trainset()
    algo.fit(full_trainset)

    # Ensure the directory exists
    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)

    dump(MODEL_PATH, algo)
    logger.info(f"Model trained and saved to {MODEL_PATH}")


def load_model():
    """Loads the trained recommendation model from disk or returns the cached model.

    Returns:
        surprise.AlgoBase: The loaded Surprise algorithm object, or None if the model file does not exist.
    """
    global _ALGO
    if _ALGO is not None:
        logger.info("Model already loaded in memory. Returning cached model.")
        return _ALGO

    if os.path.exists(MODEL_PATH):
        logger.info(f"Attempting to load model from {MODEL_PATH}")
        try:
            algo, _ = load(MODEL_PATH)
            _ALGO = algo  # Cache the loaded model
            logger.info("Model loaded successfully.")
            return algo
        except Exception as e:
            logger.error(f"Error loading model from {MODEL_PATH}: {e}")
            return None
    logger.warning(f"Model file not found at {MODEL_PATH}. Cannot load model.")
    return None


def get_user_preferred_genres(user):
    """Calculates the user's preferred genres based on their liked books.

    Args:
        user (User): The user object.

    Returns:
        list: A sorted list of (genre, count) tuples, with most preferred genres first.
    """
    liked_interactions = UserInteraction.objects.filter(
        user=user, interaction_type="LIKE"
    ).select_related("book")
    preferred_genres = {}
    for interaction in liked_interactions:
        if interaction.book.genre:
            preferred_genres[interaction.book.genre] = (
                preferred_genres.get(interaction.book.genre, 0) + 1
            )

    sorted_preferred_genres = sorted(
        preferred_genres.items(), key=lambda item: item[1], reverse=True
    )
    return sorted_preferred_genres


def get_recommendations(user, num_recommendations=10):
    """Generates personalized book recommendations for a given user.

    Args:
        user_id (int): The ID of the user for whom to generate recommendations.
        num_recommendations (int): The number of top recommendations to return.

    Returns:
        list: A list of recommended Book objects.
    """
    algo = load_model()
    if algo is None:
        logger.warning("No trained model found. Cannot generate recommendations.")
        return []

    # Get user's preferred genres
    preferred_genres = [
        genre for genre, _ in get_user_preferred_genres(user)[:3]
    ]  # Top 3 genres

    # Get all books efficiently
    all_books = list(Book.objects.all())

    # Get books the user has already interacted with (efficient set lookup)
    interacted_books_isbn = set(
        UserInteraction.objects.filter(user=user).values_list("book__isbn", flat=True)
    )

    predictions = []
    for book in all_books:
        if book.isbn not in interacted_books_isbn:
            try:
                predicted_rating = algo.predict(user.id, book.isbn).est
            except ValueError:
                predicted_rating = 3
            predictions.append((book, predicted_rating))

    # Sort predictions by estimated rating in descending order
    predictions.sort(key=lambda x: x[1], reverse=True)

    # Re-rank based on preferred genres
    genre_boosted_predictions = []
    other_predictions = []

    for book, predicted_rating in predictions:
        if book.genre and book.genre in preferred_genres:
            genre_boosted_predictions.append((book, predicted_rating))
        else:
            other_predictions.append((book, predicted_rating))

    # Combine, prioritizing genre-boosted books
    combined_predictions = genre_boosted_predictions + other_predictions

    # Return top N recommended books
    recommended_books = [book for book, _ in combined_predictions[:num_recommendations]]
    logger.info(
        f"Generated {len(recommended_books)} recommendations for user {user.id}"
    )
    return recommended_books


def get_popular_books(user, num_recommendations=10):
    """Returns a list of popular books.

    Currently, this returns random books. In a production system, this would
    involve more sophisticated logic (e.g., books with most likes, highest average ratings).

    Args:
        user (User): The user object (not currently used, but for signature consistency).
        num_recommendations (int): The number of popular books to return.

    Returns:
        list: A list of popular Book objects.
    """
    # This is a placeholder for getting popular books.
    # In a real scenario, this might involve pre-calculated popularity scores
    # or fetching books with the most 'LIKE' interactions.
    # For now, return random books.
    return list(Book.objects.order_by("?")[:num_recommendations])


def get_random_books(user, num_recommendations=10):
    """Returns a list of random books.

    Args:
        user (User): The user object (not currently used, but for signature consistency).
        num_recommendations (int): The number of random books to return.

    Returns:
        list: A list of random Book objects.
    """
    return list(Book.objects.order_by("?")[:num_recommendations])


def get_graph_like_recommendations(user, num_recommendations=10):
    """Generates recommendations based on a graph-like approach using Django ORM.

    Finds users who liked similar books and recommends books they liked.

    Args:
        user (User): The user object for whom to generate recommendations.
        num_recommendations (int): The number of top recommendations to return.

    Returns:
        list: A list of recommended Book objects.
    """
    print("Generating graph-based recommendations...")
    user_liked_books = set(
        UserInteraction.objects.filter(user=user, interaction_type="LIKE").values_list(
            "book__isbn", flat=True
        )
    )

    if not user_liked_books:
        # If the user hasn't liked any books, fall back to popular books
        logger.info(
            f"User {user.id} has no liked books for graph-based recommendations. Falling back to popular books."
        )
        return get_popular_books(num_recommendations)

    # Get user's preferred genres
    preferred_genres = [
        genre for genre, _ in get_user_preferred_genres(user)[:3]
    ]  # Top 3 genres

    # Find other users who liked any of the same books as the current user
    similar_users_interactions = (
        UserInteraction.objects.filter(
            book__isbn__in=user_liked_books, interaction_type="LIKE"
        )
        .exclude(user=user)
        .select_related("user", "book")
    )

    # Count how many shared likes each similar user has
    similar_users_scores = {}
    for interaction in similar_users_interactions:
        similar_users_scores[interaction.user] = (
            similar_users_scores.get(interaction.user, 0) + 1
        )

    # Sort similar users by score (most shared likes first)
    sorted_similar_users = sorted(
        similar_users_scores.items(), key=lambda item: item[1], reverse=True
    )

    recommended_books = []
    interacted_books_isbn = set(
        UserInteraction.objects.filter(user=user).values_list("book__isbn", flat=True)
    )

    # Separate books into genre-matching and non-genre-matching
    genre_matching_books = []
    other_books = []

    for similar_user, _ in sorted_similar_users:
        books_from_similar_user_query = (
            UserInteraction.objects.filter(user=similar_user, interaction_type="LIKE")
            .exclude(book__isbn__in=interacted_books_isbn)
            .select_related("book")
        )

        for interaction in books_from_similar_user_query:
            if interaction.book not in recommended_books:
                if (
                    interaction.book.genre
                    and interaction.book.genre in preferred_genres
                ):
                    genre_matching_books.append(interaction.book)
                else:
                    other_books.append(interaction.book)

    # Prioritize genre-matching books
    recommended_books.extend(genre_matching_books)
    recommended_books.extend(other_books)

    # Ensure unique books and limit to num_recommendations
    unique_recommended_books = []
    seen_isbns = set()
    for book in genre_matching_books + other_books:
        if book.isbn not in seen_isbns:
            unique_recommended_books.append(book)
            seen_isbns.add(book.isbn)
            if len(unique_recommended_books) >= num_recommendations:
                break

    recommended_books = unique_recommended_books

    # Fallback if not enough recommendations from similar users
    if len(recommended_books) < num_recommendations:
        remaining_needed = num_recommendations - len(recommended_books)
        logger.info(
            f"Not enough graph-based recommendations for user {user.id}. Falling back to {remaining_needed} popular books."
        )
        popular_fallback = get_popular_books(remaining_needed)
        for book in popular_fallback:
            if book.isbn not in seen_isbns:  # Ensure fallback books are also unique
                recommended_books.append(book)
                if len(recommended_books) >= num_recommendations:
                    break

    logger.info(
        f"Generated {len(recommended_books)} graph-based recommendations for user {user.id}."
    )
    return recommended_books
