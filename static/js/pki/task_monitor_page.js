console.log("task_monitor_page.js v2 loaded");
let timer = null;

let currentInterval = 1000;

// 连续没有 RUNNING Task 的開始時間
let idleStartTime = null;

function startPolling(interval = 1000) {

    currentInterval = interval;

    clearInterval(timer);

    timer = setInterval(loadTasksWrapper, currentInterval);

}

function stopPolling() {

    clearInterval(timer);

    timer = null;

    console.log("Task Monitor paused.");

    const status = document.getElementById("monitorStatus");

    if (status)
        status.innerHTML = "Monitoring paused";

    const btn = document.getElementById("resumeBtn");

    if (btn)
        btn.style.display = "inline-block";

}

async function loadTasksWrapper() {

    const hasRunning = await loadTasks();

    // 有任務
    if (hasRunning) {

        idleStartTime = null;

        if (currentInterval !== 1000)
            startPolling(1000);

    } else {

        if (!idleStartTime)
            idleStartTime = Date.now();

        const idleSeconds =
            (Date.now() - idleStartTime) / 1000;

        if (idleSeconds < 30) {

            if (currentInterval !== 1000)
                startPolling(1000);

        } else if (idleSeconds < 300) {

            if (currentInterval !== 60000)
                startPolling(60000);

        } else {

            stopPolling();

        }

    }

// 不管有没有 Running，都刷新 Log
    if (currentTaskId !== null) {
        await loadLogs();
    }

    // 第一次沒有任務
    if (!idleStartTime)
        idleStartTime = Date.now();

    const idleSeconds =
        (Date.now() - idleStartTime) / 1000;

    // 0~30 秒：每 1 秒查一次
    if (idleSeconds < 30) {

        if (currentInterval !== 1000)
            startPolling(1000);

    }
    // 30 秒 ~ 5 分鐘：每 60 秒查一次
    else if (idleSeconds < 300) {

        if (currentInterval !== 60000)
            startPolling(60000);

    }
    // 超過 5 分鐘：停止
    else {

        stopPolling();

    }
}

document.addEventListener(
    "visibilitychange",
    function () {

        if (document.hidden) {

            stopPolling();

        } else {

            idleStartTime = null;

            loadTasksWrapper();

            startPolling(1000);

        }

    }
);

document.addEventListener(
    "DOMContentLoaded",
    function () {

        const btn = document.getElementById("resumeBtn");

        if (btn) {

            btn.addEventListener(
                "click",
                function () {

                    this.style.display = "none";

                    idleStartTime = null;

                    loadTasksWrapper();

                    startPolling(1000);

                }
            );

        }

        loadTasksWrapper();

        startPolling(1000);

    }
);