from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model

User = get_user_model()

class Command(BaseCommand):
    help = 'Counts the total number of users in the database.'

    def handle(self, *args, **options):
        user_count = User.objects.count()
        self.stdout.write(self.style.SUCCESS(f'Total number of users: {user_count}'))
