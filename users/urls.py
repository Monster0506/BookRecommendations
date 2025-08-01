from django.urls import path
from . import views

app_name = 'users'

urlpatterns = [
    path('register/', views.register, name='register'),
    path('profile/', views.profile, name='profile'),
    path('remove_interaction/', views.remove_interaction, name='remove_interaction'),
]
