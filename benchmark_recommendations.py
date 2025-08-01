import os
import django
import pandas as pd
from surprise import Dataset, Reader, SVD, accuracy
from surprise.model_selection import train_test_split
from surprise.dump import load
import multiprocessing

# Set up Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "BookRecommendations.settings")
django.setup()

from interactions.models import UserInteraction
from book_catalog.models import Book
from django.contrib.auth import get_user_model
from recommendations_engine.engine import (
    get_recommendations,
    get_popular_books,
    get_graph_like_recommendations,
    get_random_books,
    MODEL_PATH,
)

User = get_user_model()


def load_and_split_data():
    """Loads user interaction data and splits it into training and testing sets.

    Returns:
        tuple: (trainset, testset, dataframe) or (None, None, None) if no data.
    """
    interactions_data = UserInteraction.objects.filter(
        rating_value__isnull=False
    ).values("user_id", "book__isbn", "rating_value")

    if not interactions_data.exists():
        print("No interaction data available for benchmarking.")
        return None, None, None

    df = pd.DataFrame(list(interactions_data))
    reader = Reader(rating_scale=(1, 5))
    data = Dataset.load_from_df(df[["user_id", "book__isbn", "rating_value"]], reader)

    trainset, testset = train_test_split(data, test_size=0.00002, random_state=42)
    print(f"Testing: {len(testset)}")
    input("Press Enter to continue...")
    return trainset, testset, df


def evaluate_recommendation_list_methods(
    df, testset, method_name, recommendation_func, k=10
):
    """Evaluates list-based recommendation methods using Precision@K, Recall@K, and F1-score.

    Args:
        df (pd.DataFrame): The full DataFrame of interactions.
        testset (list): The test set from Surprise.
        method_name (str): Name of the recommendation method.
        recommendation_func (function): The function to generate recommendations.
        k (int): The number of top recommendations to consider.
    """
    print(f"\n--- Evaluating {method_name} ---")

    test_users = list(set([uid for uid, _, _ in testset]))

    total_precision = 0
    total_recall = 0
    num_users_evaluated = 0

    for i, user_id in enumerate(test_users):
        if (i + 1) % 10 == 0:  # Log every 10 users
            print(
                f"  Evaluating {method_name}: Processed {i + 1}/{len(test_users)} users."
            )

        actual_liked_books_test = set(
            [iid for uid, iid, _ in testset if uid == user_id]
        )

        if not actual_liked_books_test:
            continue

        try:
            user_obj = User.objects.get(id=user_id)
        except User.DoesNotExist:
            continue

        recommended_books = recommendation_func(user_obj, num_recommendations=k)
        recommended_isbns = set([book.isbn for book in recommended_books])

        hits = len(actual_liked_books_test.intersection(recommended_isbns))

        precision = hits / len(recommended_isbns) if len(recommended_isbns) > 0 else 0
        recall = (
            hits / len(actual_liked_books_test)
            if len(actual_liked_books_test) > 0
            else 0
        )

        total_precision += precision
        total_recall += recall
        num_users_evaluated += 1

    if num_users_evaluated > 0:
        avg_precision = total_precision / num_users_evaluated
        avg_recall = total_recall / num_users_evaluated
        f1_score = (
            (2 * avg_precision * avg_recall) / (avg_precision + avg_recall)
            if (avg_precision + avg_recall) > 0
            else 0
        )
        return {
            "method_name": method_name,
            "precision": avg_precision,
            "recall": avg_recall,
            "f1_score": f1_score,
            "k": k,
        }
    else:
        return {
            "method_name": method_name,
            "precision": 0,
            "recall": 0,
            "f1_score": 0,
            "k": k,
            "message": "No users with liked books in the test set to evaluate.",
        }


def run_benchmark_for_method(args):
    df, testset, method_name, recommendation_func, k = args
    result = evaluate_recommendation_list_methods(
        df, testset, method_name, recommendation_func, k
    )
    print(f"Benchmark for {method_name} finished.")
    return result


if __name__ == "__main__":
    trainset, testset, df = load_and_split_data()

    if trainset and testset and df is not None:
        methods_to_benchmark = [
            (df, testset, "SVD Recommendations", get_recommendations, 10),
            (
                df,
                testset,
                "Graph-like Recommendations",
                get_graph_like_recommendations,
                10,
            ),
            (df, testset, "Popular Books (Baseline)", get_popular_books, 10),
            (df, testset, "Random Books (Baseline)", get_random_books, 10),
        ]

        results = []
        with multiprocessing.Pool(processes=len(methods_to_benchmark)) as pool:
            results = pool.map(run_benchmark_for_method, methods_to_benchmark)

        print("\n--- Benchmark Results ---")
        for result in results:
            if "message" in result:
                print(f"{result['method_name']}: {result['message']}")
            else:
                print(f"{result['method_name']} (K={result['k']}):")
                print(f"  Average Precision: {result['precision']:.4f}")
                print(f"  Average Recall:    {result['recall']:.4f}")
                print(f"  Average F1-score:  {result['f1_score']:.4f}")
        print("-------------------------")
    else:
        print("Benchmarking cannot proceed due to missing data.")
