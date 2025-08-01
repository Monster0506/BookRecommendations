import csv
import os
import sys
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from book_catalog.models import Book
from interactions.models import UserInteraction

User = get_user_model()

class Command(BaseCommand):
    help = 'Loads book ratings from BX-Book-Ratings.csv into the database'

    def handle(self, *args, **options):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'data')
        ratings_csv_path = os.path.join(data_dir, 'Ratings.csv')

        self.stdout.write(f'Loading ratings from {ratings_csv_path}...')

        with open(ratings_csv_path, 'r', encoding='latin-1') as file:
            reader = csv.reader(file, delimiter=';')
            next(reader)  # Skip header row
            for i, row in enumerate(reader):
                if len(row) == 3:
                    user_id_str, isbn, rating_str = row
                    try:
                        user, created_user = User.objects.get_or_create(username=user_id_str)
                        book = Book.objects.get(isbn=isbn)
                        rating = int(rating_str)

                        # Scale rating from 0-10 to 1-5
                        scaled_rating = max(1, min(5, round(rating / 2)))

                        if scaled_rating >= 3: # Assuming 3 and above is a 'like'
                            interaction_type = 'LIKE'
                        else:
                            interaction_type = 'DISLIKE'

                        interaction, created_interaction = UserInteraction.objects.get_or_create(
                            user=user,
                            book=book,
                            defaults={
                                'interaction_type': interaction_type,
                                'rating_value': scaled_rating
                            }
                        )
                        if created_interaction:
                            self.stdout.write(f'Created rating for user {user_id_str} and book {isbn}')
                        else:
                            self.stdout.write(f'Rating for user {user_id_str} and book {isbn} already exists.')

                        if i % 10000 == 0:
                            self.stdout.write(f'Processed {i} ratings...')
                    except User.DoesNotExist:
                        self.stdout.write(f'Skipping rating for non-existent user: {user_id_str}')
                    except Book.DoesNotExist:
                        self.stdout.write(f'Skipping rating for non-existent book: {isbn}')
                    except ValueError:
                        self.stdout.write(f'Skipping row {i} due to invalid rating value: {rating_str}')
                    except Exception as e:
                        self.stdout.write(f'Skipping row {i} due to error: {e} - Row: {row}')
                else:
                    self.stdout.write(f'Skipping row {i} due to incorrect column count: {row}')

        self.stdout.write(self.style.SUCCESS('Successfully loaded ratings.'))