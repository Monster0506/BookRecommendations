from django.db import models

class Book(models.Model):
    isbn = models.CharField(primary_key=True, max_length=13)
    title = models.CharField(max_length=255)
    author = models.CharField(max_length=255)
    publication_year = models.IntegerField(null=True)
    publisher = models.CharField(max_length=255, null=True)
    description = models.TextField(null=True)
    cover_url = models.URLField(max_length=255, null=True, blank=True)
    genre = models.CharField(max_length=100, null=True, blank=True)