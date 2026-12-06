from django.db import models
from django.contrib.auth.models import User
from datetime import date # 注意这里是 date，不是 datetime

class Log_user(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='logs')
    task_id = models.CharField(max_length=36, null=True, blank=True)  # 任務 ID（如 Celery 任務）
    level = models.CharField(max_length=20)
    message = models.TextField()
    logdate_date = models.DateField(default=date.today)
    progress = models.CharField(max_length=20)
    showed_bool=models.BooleanField(default=False, verbose_name='已經顯示')
    def __str__(self):
        return f"{self.user.username} - {self.level} - {self.message} - {self.progress}-{self.task_id}"

    class Meta:
        ordering = ['-logdate_date']

class Log_session(models.Model):
    session_key = models.CharField(max_length=32, null=True, blank=True)  # 會話標識
    task_id = models.CharField(max_length=36, null=True, blank=True)  # 任務 ID（如 Celery 任務）
    level = models.CharField(max_length=20)
    message = models.TextField()
    logdate_date = models.DateField(default=date.today)
    progress = models.CharField(max_length=20)
    showed_bool=models.BooleanField(default=False, verbose_name='已經顯示')

    def __str__(self):
        return f"{self.session_key or self.task_id} - {self.level} - {self.message} - {self.logdate_date}"

    class Meta:
        ordering = ['-logdate_date']
        # indexes = [
        #     models.Index(fields=['session_key', 'logdate_date']),
        #     models.Index(fields=['task_id', 'logdate_date']),
        # ]