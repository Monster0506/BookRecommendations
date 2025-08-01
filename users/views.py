from django.shortcuts import render, redirect
from django.contrib.auth import login
from .forms import CustomUserCreationForm
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
import json
import logging

logger = logging.getLogger(__name__)

from interactions.models import UserInteraction
from book_catalog.models import Book

def register(request):
    if request.method == 'POST':
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('home')
    else:
        form = CustomUserCreationForm()
    return render(request, 'users/register.html', {'form': form})

from django.db.models import Count
from django.contrib.auth import get_user_model

User = get_user_model()

@login_required
def profile(request):
    user = request.user

    liked_interactions = UserInteraction.objects.filter(user=user, interaction_type='LIKE').select_related('book')
    liked_books = [interaction.book for interaction in liked_interactions]
    liked_books_count = liked_interactions.count()

    disliked_interactions = UserInteraction.objects.filter(user=user, interaction_type='DISLIKE').select_related('book')
    disliked_books = [interaction.book for interaction in disliked_interactions]
    disliked_books_count = disliked_interactions.count()

    # Get books the current user has liked
    user_liked_book_isbns = liked_interactions.values_list('book__isbn', flat=True)

    # Find other users who liked any of the same books
    # Exclude the current user
    # Annotate with the count of shared liked books
    similar_users_data = UserInteraction.objects.filter(
        book__isbn__in=user_liked_book_isbns,
        interaction_type='LIKE'
    ).exclude(user=user).values('user').annotate(
        shared_likes_count=Count('book')
    ).order_by('-shared_likes_count')[:5] # Limit to top 5 similar users

    similar_user_ids = [data['user'] for data in similar_users_data]
    similar_users_map = {user.id: user for user in User.objects.filter(id__in=similar_user_ids)}
    
    similar_users = []
    for data in similar_users_data:
        user_obj = similar_users_map.get(data['user'])
        if user_obj:
            similar_users.append({
                'user': user_obj,
                'shared_likes_count': data['shared_likes_count']
            })

    # Calculate preferred genres using database aggregation
    sorted_preferred_genres = list(liked_interactions.filter(
        book__genre__isnull=False
    ).values_list(
        'book__genre'
    ).annotate(
        genre_count=Count('book__genre')
    ).order_by('-genre_count').values_list('book__genre', 'genre_count'))

    context = {
        'liked_books': liked_books,
        'disliked_books': disliked_books,
        'liked_books_count': liked_books_count,
        'disliked_books_count': disliked_books_count,
        'similar_users': similar_users,
        'preferred_genres': sorted_preferred_genres,
    }
    return render(request, 'users/profile.html', context)

@login_required
@csrf_exempt # Temporarily for testing, will be removed or secured properly later
def remove_interaction(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            isbn = data.get('isbn')
            interaction_type = data.get('interaction_type') # Get interaction type to remove
            user = request.user

            book = Book.objects.get(isbn=isbn)
            UserInteraction.objects.filter(user=user, book=book, interaction_type=interaction_type).delete()
            return JsonResponse({'status': 'success', 'message': f'Book removed from {interaction_type.lower()} list.'})
        except Book.DoesNotExist:
            logger.error(f"Book not found for ISBN: {isbn}")
        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON.'}, status=400)
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=500)
    return JsonResponse({'status': 'error', 'message': 'Invalid request method.'}, status=405)