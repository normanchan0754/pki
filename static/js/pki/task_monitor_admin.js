document.addEventListener("DOMContentLoaded", function () {

    const form = document.querySelector("#changelist-form");

    if (!form)
        return;

    form.addEventListener("submit", function () {

        const action = document.querySelector('select[name="action"]');

        if (!action || !action.value)
            return;

        window.open(
            "/pkiapp/task-monitor/",
            "TaskMonitor"
        );

    });

});