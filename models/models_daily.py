from django.db import models


class dailyoptions(models.Model):
    config_id = models.CharField(max_length=50, blank=True, verbose_name="Config ID")
    name = models.CharField(max_length=100, blank=True, verbose_name="Name")
    description = models.CharField(max_length=200, blank=True, verbose_name="Description")
    keywords = models.CharField(max_length=100, blank=True, verbose_name="Keywords")
    webkeywords = models.CharField(max_length=100, blank=True, verbose_name="Web Keywords")
    purpose = models.CharField(max_length=100, blank=True, verbose_name="Purpose")
    username = models.CharField(max_length=100, blank=True, verbose_name="Username")

    periods = models.JSONField(default=list)
    items = models.JSONField(default=list)
    itemTypes = models.JSONField(default=list)

    showTotal = models.CharField(max_length=5, blank=True)

    # HTTP
    serverUrl = models.URLField(blank=True)
    apikey_text = models.CharField(max_length=100, blank=True, verbose_name="API Key")

    # MQTT
    uploadType = models.CharField(
        max_length=10,
        choices=[
            ("HTTP", "HTTP"),
            ("MQTT", "MQTT"),
        ],
        default="HTTP"
    )
    mqttUrl = models.CharField(max_length=255, blank=True)
    mqttPublishTopic = models.CharField(max_length=255, blank=True)
    mqttSubscribeTopic = models.CharField(max_length=255, blank=True)
    mqttUser = models.CharField(max_length=100, blank=True)
    mqttPassword = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.name or self.config_id
    class Meta:
        verbose_name = u'Daily 1.0 options'
        verbose_name_plural = verbose_name


class dailymaster(models.Model):
    config_id = models.CharField(max_length=50, blank=True,verbose_name="configID")
    name = models.CharField(max_length=20, blank=True,verbose_name="name")
    datadate = models.DateField(blank=True, null=True, verbose_name="datadate")
    username = models.CharField(max_length=20, blank=True,verbose_name="username")
    keywords = models.CharField(max_length=20, blank=True,verbose_name="keywords")
    description= models.CharField(max_length=50, blank=True, verbose_name='description')
    note = models.CharField(max_length=100, blank=True,verbose_name="note")
    webkeywords= models.CharField(max_length=20, blank=True, verbose_name='webkeywords')
    showTotal= models.CharField(max_length=5, blank=True, verbose_name='showTotal')

class dailydetail(models.Model):
    master = models.ForeignKey(dailymaster, on_delete=models.CASCADE, related_name='dailydetail')
    period = models.CharField(max_length=20, blank=True,verbose_name="period")
    item = models.CharField(max_length=50, blank=True,verbose_name="item")
    data = models.CharField(max_length=50, blank=True,verbose_name="data")
    sort_order= models.IntegerField(default=0, verbose_name='數量')