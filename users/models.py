from django.contrib.auth.models import AbstractUser
from django.db import models

class User(AbstractUser):
    has_enough_ratings_for_personal_recs = models.BooleanField(default=False)