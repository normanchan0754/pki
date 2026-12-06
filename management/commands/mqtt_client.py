from django.core.management.base import BaseCommand
import time




class Command(BaseCommand):
    help = "Start MQTT Client"

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("Starting MQTT Client..."))
        from pki.mqtt_service import start_mqtt
        mqtt = start_mqtt()

        try:
            while True:
                time.sleep(1)

        except KeyboardInterrupt:

            mqtt.disconnect()