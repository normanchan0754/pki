from .models import ScheduledTask
from pki.services.task.service import TaskService
from datetime import (
    datetime,
    timedelta,
    time,
)
import calendar
from django.utils import timezone
from django.db import transaction


class Scheduler:
    def get_next_monthday(self, current_date, monthdays):

        monthdays = sorted(monthdays)

        year = current_date.year
        month = current_date.month

        while True:

            last_day = calendar.monthrange(year, month)[1]

            for day in monthdays:

                if day > last_day:
                    continue

                candidate = datetime(year, month, day).date()

                if candidate > current_date:
                    return candidate

            if month == 12:
                month = 1
                year += 1
            else:
                month += 1

    def run(self):
        now = timezone.now()
        task_ids = (
            ScheduledTask.objects
            .filter(
                enabled=True,
                next_run__lte=now,
            )
            .values_list("id", flat=True)
        )

        for task_id in task_ids:
            with transaction.atomic():
                try:
                    task = (
                        ScheduledTask.objects
                        .select_for_update(skip_locked=True)
                        .get(pk=task_id)
                    )
                except ScheduledTask.DoesNotExist:
                    continue

                if task.next_run > now:
                    continue

                self.update_next_run(task, now)
            print(f"{task.name} execute(task)")
            self.execute(task)


    def should_run(self, task, now):

        if not task.enabled:
            return False

        if task.start_date and now.date() < task.start_date:
            return False
        if task.end_date and now.date() > task.end_date:
            task.enabled = False
            task.save(
                update_fields=[
                    "enabled",
                ]
            )

            return False

        if task.next_run is None:
            self.init_next_run(task, now)

        return task.next_run <= now

    def init_next_run(self, task, now):

        if task.start_date:
            run_date = task.start_date
        else:
            run_date = now.date()

        if task.start_time:
            run_time = task.start_time
        else:
            run_time = time(0, 0)

        task.next_run = datetime.combine(
            run_date,
            run_time,
        )

        task.save(
            update_fields=[
                "next_run",
            ]
        )



    def update_next_run(self, task, now):
        # print(f"old={task.next_run}")
        # print(
        #     task.name,
        #     task.schedule_type,
        #     task.repeat_unit,
        #     task.repeat_every,
        # )
        if task.schedule_type == "ONCE":
            task.enabled = False
        elif task.schedule_type == "INTERVAL":
            if task.repeat_unit == "MINUTE":
                task.next_run = now + timedelta(
                    minutes=task.repeat_every
                )
            elif task.repeat_unit == "HOUR":

                task.next_run = now + timedelta(
                    hours=task.repeat_every
                )
        elif task.schedule_type == "DAILY":
            # 下一次
            next_run = task.next_run
            if task.repeat_unit == "MINUTE":
                next_run += timedelta(
                    minutes=task.repeat_every
                )
            elif task.repeat_unit == "HOUR":

                next_run += timedelta(
                    hours=task.repeat_every
                )
            # 今天结束时间
            if task.end_time:
                end_today = datetime.combine(
                    next_run.date(),
                    task.end_time,
                )
                # 超过今天结束时间
                if next_run > end_today:
                    next_day = next_run.date() + timedelta(days=1)

                    next_run = datetime.combine(
                        next_day,
                        task.start_time,
                    )

            task.next_run = next_run
        elif task.schedule_type == "WEEKLY":
            next_run = task.next_run
            if task.repeat_unit == "MINUTE":
                next_run += timedelta(
                    minutes=task.repeat_every
                )
            elif task.repeat_unit == "HOUR":
                next_run += timedelta(
                    hours=task.repeat_every
                )
            if task.end_time:
                end_today = datetime.combine(
                    next_run.date(),
                    task.end_time,
                )
                if next_run > end_today:

                    try:
                        weekdays = sorted(
                            int(x.strip())
                            for x in task.weekdays.split(",")
                            if x.strip()
                        )
                    except (AttributeError, ValueError):
                        raise ValueError(f"Task {task.id}: Invalid weekdays format: {task.weekdays!r}")

                    if not weekdays:
                        raise ValueError(f"Task {task.id}: Weekdays is empty.")

                    if any(day not in range(7) for day in weekdays):
                        raise ValueError(
                            f"Task {task.id}: Invalid weekdays {weekdays}. Valid values are 0-6."
                        )

                    next_day = next_run.date() + timedelta(days=1)
                    for _ in range(7):
                        if next_day.weekday() in weekdays:
                            break
                        next_day += timedelta(days=1)
                    else:
                        raise ValueError(
                            f"Task {task.id}: Cannot find matching weekday in {weekdays}"
                        )
                    next_run = datetime.combine(
                        next_day,
                        task.start_time,
                    )
            task.next_run = next_run
        elif task.schedule_type == "MONTHLY":
            next_run = task.next_run
            if task.repeat_unit == "MINUTE":
                next_run += timedelta(
                    minutes=task.repeat_every
                )
            elif task.repeat_unit == "HOUR":
                next_run += timedelta(
                    hours=task.repeat_every
                )
            if task.end_time:
                end_today = datetime.combine(
                    next_run.date(),
                    task.end_time,
                )
                if next_run > end_today:
                    monthdays = [
                        int(x)
                        for x in task.monthdays.split(",")
                        if x.strip()
                    ]
                    next_date = self.get_next_monthday(
                        next_run.date() + timedelta(days=1),
                        monthdays,
                    )
                    next_run = datetime.combine(
                        next_date,
                        task.start_time,
                    )
            task.next_run = next_run

        task.last_run = now

        # while task.next_run <= now:
        #     if task.repeat_unit == "MINUTE":
        #         task.next_run += timedelta(minutes=task.repeat_every)
        #     elif task.repeat_unit == "HOUR":
        #         task.next_run += timedelta(hours=task.repeat_every)

        print(f"new={task.next_run}")

        task.save(
            update_fields=[
                "enabled",
                "next_run",
                "last_run",
            ]
        )
        print("saved")

    def execute(self, task):
        print(task.data)
        TaskService.create(
            cmd=task.cmd,
            task=task.name,
            module="SCHEDULER",
            priority=task.priority,
            data=task.data,
        )


