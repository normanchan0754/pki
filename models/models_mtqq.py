from django.db import models

class MQTT_Log(models.Model):

    topic = models.CharField(
        max_length=255,
        db_index=True,
        verbose_name='Topic'
    )

    payload = models.TextField(
        verbose_name='Payload'
    )

    json_data = models.JSONField(
        null=True,
        blank=True,
        verbose_name='JSON'
    )

    qos = models.PositiveSmallIntegerField(default=0)

    retain = models.BooleanField(default=False)

    recv_time = models.DateTimeField(
        auto_now_add=True,
        db_index=True
    )

    class Meta:
        db_table = 'mqtt_log'
        ordering = ['-recv_time']

    def __str__(self):
        return self.topic