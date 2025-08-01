from django.urls import path
from . import views

app_name = 'book_catalog'

urlpatterns = [
    path('swipe/', views.book_swipe_view, name='book_swipe'),
    path('get_next_book/', views.get_next_book, name='get_next_book'),
    path('record_interaction/', views.record_interaction, name='record_interaction'),
    path('search/', views.search_books, name='search_books'),
    path('get_book_cover_urls/', views.get_book_cover_urls, name='get_book_cover_urls'),
    path('get_book_genres/', views.get_book_genres, name='get_book_genres'),
    path('get_book_summary/', views.get_book_summary, name='get_book_summary'),
]