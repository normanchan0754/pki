from django.core.management.base import BaseCommand

from pki.services.task.worker import Worker


class Command(BaseCommand):

    help = "Task Worker"

    def handle(self, *args, **options):

        Worker().run()