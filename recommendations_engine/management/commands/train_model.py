from django.core.management.base import BaseCommand
from recommendations_engine.engine import train_and_save_model

class Command(BaseCommand):
    help = 'Trains the Surprise recommendation model and saves it to disk.'

    def handle(self, *args, **options):
        self.stdout.write('Starting model training...')
        train_and_save_model()
        self.stdout.write(self.style.SUCCESS('Model training complete.'))
