from .test_task import execute as test_execute
from .erp_import import execute as erp_import_execute
from .daily_update import execute as daily_update_execute

TASKS = {
    "TEST": test_execute,
    "ERP_IMPORT": erp_import_execute,
    "DAILY_IMPORT": daily_update_execute,
}