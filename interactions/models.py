from django.db import models
from django.conf import settings
from book_catalog.models import Book

class UserInteraction(models.Model):
    INTERACTION_CHOICES = (
        ('LIKE', 'Like'),
        ('DISLIKE', 'Dislike'),
        ('SKIP', 'Skip'),
    )

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    book = models.ForeignKey(Book, on_delete=models.CASCADE)
    interaction_type = models.CharField(max_length=10, choices=INTERACTION_CHOICES)
    rating_value = models.IntegerField(null=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'book')