/*
 * EAGLENICE LEAN BUILDER
 * Layout save, Save As, Release and Excel export module.
 *
 * Required globals:
 *   URLS
 *   CURRENT_LAYOUT_ID
 *   SAVED_GROUPS
 *   layoutDirty
 *   getMachineGroupNames()
 *   refreshAllBalanceUI()
 *   updateActionButtons()
 */
(function (window, document) {
    'use strict';

    function getCookie(name) {
        let cookieValue = null;

        if (
            !document.cookie ||
            document.cookie === ''
        ) {
            return cookieValue;
        }

        const cookies =
            document.cookie.split(';');

        for (
            let index = 0;
            index < cookies.length;
            index += 1
        ) {
            const cookie =
                cookies[index].trim();

            if (
                cookie.substring(
                    0,
                    name.length + 1
                ) ===
                name + '='
            ) {
                cookieValue =
                    decodeURIComponent(
                        cookie.substring(
                            name.length + 1
                        )
                    );

                break;
            }
        }

        return cookieValue;
    }

    function getRequiredUrl(
        key,
        fallback = ''
    ) {
        const url =
            window.URLS?.[key] ||
            fallback;

        if (!url) {
            throw new Error(
                `BUILDER URLS.${key} is not configured.`
            );
        }

        return url;
    }

    async function readJsonResponse(
        response,
        defaultMessage
    ) {
        let data;

        try {
            data =
                await response.json();
        } catch (error) {
            throw new Error(
                defaultMessage +
                '：服务器返回的不是 JSON。'
            );
        }

        if (
            !response.ok ||
            data?.success === false
        ) {
            throw new Error(
                data?.message ||
                defaultMessage
            );
        }

        return data;
    }

    function collectLayoutData() {
        const stations = [];

        document
            .querySelectorAll(
                '.workstation-card'
            )
            .forEach(
                function (card) {
                    const station = {
                        group_id:
                            card.dataset.groupId,

                        section:
                            card.dataset.section,

                        group_name:
                            card.querySelector(
                                '.group-name'
                            )?.value || '',

                        machine_groups:
                            [],

                        operations:
                            []
                    };

                    const machineNames =
                        typeof window
                            .getMachineGroupNames ===
                        'function'
                            ? window
                                .getMachineGroupNames(
                                    card
                                )
                            : {};

                    Object.keys(
                        machineNames
                    ).forEach(
                        function (machine) {
                            station
                                .machine_groups
                                .push({
                                    machine:
                                        machine,

                                    machine_group_name:
                                        machineNames[
                                            machine
                                        ]
                                });
                        }
                    );

                    card
                        .querySelectorAll(
                            '.operation-card'
                        )
                        .forEach(
                            function (
                                operation,
                                operationIndex
                            ) {
                                station
                                    .operations
                                    .push({
                                        op_id:
                                            operation
                                                .dataset
                                                .id,

                                        sort_no:
                                            operationIndex +
                                            1,

                                        machine:
                                            operation
                                                .dataset
                                                .machine ||
                                            '',

                                        machine_model_id:
                                            operation
                                                .dataset
                                                .machineModelId ||
                                            ''
                                    });
                            }
                        );

                    stations.push(
                        station
                    );
                }
            );

        return stations;
    }

    function markDirty() {
        window.layoutDirty = true;

        if (
            typeof window
                .updateActionButtons ===
            'function'
        ) {
            window
                .updateActionButtons();
        }

        window.dispatchEvent(
            new CustomEvent(
                'builder:dirty-changed',
                {
                    detail: {
                        dirty: true
                    }
                }
            )
        );
    }

    function markSaved() {
        window.layoutDirty = false;

        if (
            typeof window
                .updateActionButtons ===
            'function'
        ) {
            window
                .updateActionButtons();
        }

        window.dispatchEvent(
            new CustomEvent(
                'builder:dirty-changed',
                {
                    detail: {
                        dirty: false
                    }
                }
            )
        );
    }

    async function saveLayout() {
        const stations =
            collectLayoutData();

        try {
            const response =
                await fetch(
                    getRequiredUrl(
                        'saveLayout'
                    ),
                    {
                        method: 'POST',

                        headers: {
                            'Content-Type':
                                'application/json',

                            'X-CSRFToken':
                                getCookie(
                                    'csrftoken'
                                )
                        },

                        body:
                            JSON.stringify({
                                layout_id:
                                    window
                                        .CURRENT_LAYOUT_ID,

                                stations:
                                    stations
                            })
                    }
                );

            await readJsonResponse(
                response,
                'Layout 保存失败'
            );

            /*
             * Keep SAVED_GROUPS authoritative after save
             * for Relationships and later UI operations.
             * The browser representation is updated from
             * the successfully saved DOM state.
             */
            window.SAVED_GROUPS =
                stations.map(
                    function (station) {
                        return {
                            ...station,
                            operations:
                                station
                                    .operations
                                    .map(
                                        function (
                                            operation
                                        ) {
                                            const card =
                                                document
                                                    .querySelector(
                                                        `.operation-card[data-id="${CSS.escape(
                                                            String(
                                                                operation
                                                                    .op_id
                                                            )
                                                        )}"]`
                                                    );

                                            return {
                                                ...operation,

                                                op_code:
                                                    card
                                                        ?.dataset
                                                        .code ||
                                                    '',

                                                op_name:
                                                    card
                                                        ?.dataset
                                                        .name ||
                                                    '',

                                                ie_time:
                                                    card
                                                        ?.dataset
                                                        .ie ||
                                                    0,

                                                machine_type:
                                                    operation
                                                        .machine
                                            };
                                        }
                                    )
                        };
                    }
                );

            if (
                window.BuilderApp
                    ?.data
            ) {
                window.BuilderApp
                    .data
                    .savedGroups =
                    window.SAVED_GROUPS;
            }

            markSaved();

            alert(
                'Layout 已保存'
            );

            return true;

        } catch (error) {
            console.error(
                'Save Layout failed:',
                error
            );

            alert(
                'Layout 保存失败：' +
                error.message
            );

            return false;
        }
    }

    function getNextVersionName(
        currentVersion
    ) {
        const normalizedVersion =
            String(
                currentVersion || ''
            ).trim();

        const match =
            normalizedVersion.match(
                /^(.*)-(\d+)$/
            );

        if (match) {
            const base =
                match[1];

            const number =
                Number.parseInt(
                    match[2],
                    10
                );

            return (
                base +
                '-' +
                (
                    number + 1
                )
            );
        }

        return (
            normalizedVersion +
            '-1'
        );
    }

    function showSaveAsModal() {
        const currentVersion =
            document
                .getElementById(
                    'Version'
                )
                ?.textContent
                ?.trim() || '';

        const versionInput =
            document
                .getElementById(
                    'version_name'
                );

        if (versionInput) {
            versionInput.value =
                getNextVersionName(
                    currentVersion
                );
        }

        const modalElement =
            document
                .getElementById(
                    'saveAsModal'
                );

        if (!modalElement) {
            console.error(
                'BUILDER: saveAsModal not found.'
            );

            return;
        }

        window.bootstrap
            .Modal
            .getOrCreateInstance(
                modalElement
            )
            .show();
    }

    async function saveAsLayout() {
        const versionName =
            document
                .getElementById(
                    'version_name'
                )
                ?.value
                ?.trim() || '';

        const remark =
            document
                .getElementById(
                    'version_remark'
                )
                ?.value
                ?.trim() || '';

        if (!versionName) {
            alert(
                '請輸入版本名稱'
            );

            return;
        }

        try {
            const response =
                await fetch(
                    getRequiredUrl(
                        'saveAsLayout'
                    ),
                    {
                        method: 'POST',

                        headers: {
                            'Content-Type':
                                'application/json',

                            'X-CSRFToken':
                                getCookie(
                                    'csrftoken'
                                )
                        },

                        body:
                            JSON.stringify({
                                source_layout_id:
                                    window
                                        .CURRENT_LAYOUT_ID,

                                version:
                                    versionName,

                                remark:
                                    remark,

                                stations:
                                    collectLayoutData()
                            })
                    }
                );

            const data =
                await readJsonResponse(
                    response,
                    'Save As 失敗'
                );

            markSaved();

            window.bootstrap
                .Modal
                .getInstance(
                    document
                        .getElementById(
                            'saveAsModal'
                        )
                )
                ?.hide();

            alert(
                'Save As OK'
            );

            /*
             * Preserve the current route convention.
             */
            window.location.href =
                `/pkiapp/builder/${data.layout_id}/`;

        } catch (error) {
            console.error(
                'Save As failed:',
                error
            );

            alert(
                'Save As 失敗：' +
                error.message
            );
        }
    }

    async function draftLayout() {
        if (
            !window.confirm(
                '確認將此 Layout 返回 Draft 狀態？\n' +
                '返回後可以再次修改，修改完成後需要重新 Release。'
            )
        ) {
            return;
        }

        try {
            const response =
                await fetch(
                    getRequiredUrl(
                        'draftLayout'
                    ),
                    {
                        method: 'POST',

                        headers: {
                            'Content-Type':
                                'application/json',

                            'X-CSRFToken':
                                getCookie(
                                    'csrftoken'
                                )
                        }
                    }
                );

            await readJsonResponse(
                response,
                '返回 Draft 失敗'
            );

            alert(
                '已返回 Draft 狀態'
            );

            window.location.reload();

        } catch (error) {
            console.error(
                'Draft failed:',
                error
            );

            alert(
                '返回 Draft 失敗：' +
                error.message
            );
        }
    }

    async function releaseLayout() {
        window
            .refreshAllBalanceUI?.();

        const unassignedOperations =
            document
                .querySelectorAll(
                    '#operationPool > .operation-card'
                )
                .length;

        const confirmMessage =
            unassignedOperations > 0
                ? `工序池還有 ${unassignedOperations} 個 OP 未分配。\n\n` +
                  '確認 Release 此 Layout？\n' +
                  'Release 後未排的 OP 將會清空（無法復原），狀態會變成 Released。'
                : '確認 Release 此 Layout？Release 後狀態會變成 Released。';

        if (
            !window.confirm(
                confirmMessage
            )
        ) {
            return;
        }

        try {
            const saveResponse =
                await fetch(
                    getRequiredUrl(
                        'saveLayout'
                    ),
                    {
                        method: 'POST',

                        headers: {
                            'Content-Type':
                                'application/json',

                            'X-CSRFToken':
                                getCookie(
                                    'csrftoken'
                                )
                        },

                        body:
                            JSON.stringify({
                                layout_id:
                                    window
                                        .CURRENT_LAYOUT_ID,

                                stations:
                                    collectLayoutData()
                            })
                    }
                );

            await readJsonResponse(
                saveResponse,
                'Release 前保存失敗'
            );

            const releaseResponse =
                await fetch(
                    getRequiredUrl(
                        'releaseLayout'
                    ),
                    {
                        method: 'POST',

                        headers: {
                            'Content-Type':
                                'application/json',

                            'X-CSRFToken':
                                getCookie(
                                    'csrftoken'
                                )
                        }
                    }
                );

            const releaseData =
                await readJsonResponse(
                    releaseResponse,
                    'Release 失敗'
                );

            markSaved();

            const deletedCount =
                Number(releaseData?.deleted_operations || 0);

            alert(
                deletedCount > 0
                    ? `Release OK，已清空 ${deletedCount} 個未排的 OP`
                    : 'Release OK'
            );

            window.location.href =
                releaseData.redirect_url ||
                getRequiredUrl(
                    'layoutList'
                );

        } catch (error) {
            console.error(
                'Release failed:',
                error
            );

            alert(
                'Release 失敗：' +
                error.message
            );
        }
    }

    function getText(elementId) {
        return (
            document
                .getElementById(
                    elementId
                )
                ?.textContent ||
            ''
        ).trim();
    }

    function collectExcelStations() {
        const stations = [];

        document
            .querySelectorAll(
                '.workstation-card'
            )
            .forEach(
                function (
                    card,
                    stationIndex
                ) {
                    const station = {
                        ws_no:
                            stationIndex + 1,

                        group_id:
                            card.dataset.groupId,

                        section:
                            card.dataset.section,

                        group_name:
                            card.querySelector(
                                '.group-name'
                            )?.value || '',

                        total_ie:
                            card.querySelector(
                                '.total-ie'
                            )?.textContent || 0,

                        op_count:
                            card.querySelectorAll(
                                '.operation-card'
                            ).length,

                        gap:
                            card.querySelector(
                                '.balance-value'
                            )?.textContent || 0,

                        operations:
                            []
                    };

                    card
                        .querySelectorAll(
                            '.operation-card'
                        )
                        .forEach(
                            function (
                                operation,
                                operationIndex
                            ) {
                                station
                                    .operations
                                    .push({
                                        sort_no:
                                            operationIndex +
                                            1,

                                        op_id:
                                            operation
                                                .dataset
                                                .id,

                                        op_code:
                                            operation
                                                .dataset
                                                .code,

                                        op_name:
                                            operation
                                                .dataset
                                                .name,

                                        ie:
                                            operation
                                                .dataset
                                                .ie,

                                        machine:
                                            operation
                                                .dataset
                                                .machine,

                                        machine_model_id:
                                            operation
                                                .dataset
                                                .machineModelId ||
                                            ''
                                    });
                            }
                        );

                    stations.push(
                        station
                    );
                }
            );

        return stations;
    }

    async function exportExcel() {
        window
            .refreshAllBalanceUI?.();

        try {
            const response =
                await fetch(
                    getRequiredUrl(
                        'exportBalanceExcel'
                    ),
                    {
                        method: 'POST',

                        headers: {
                            'Content-Type':
                                'application/json',

                            'X-CSRFToken':
                                getCookie(
                                    'csrftoken'
                                )
                        },

                        body:
                            JSON.stringify({
                                layout_id:
                                    window
                                        .CURRENT_LAYOUT_ID,

                                style_no:
                                    getText(
                                        'sumStyle'
                                    ),

                                description:
                                    getText(
                                        'sumLine'
                                    ),

                                version:
                                    getText(
                                        'Version'
                                    ),

                                sum_stations:
                                    getText(
                                        'sumStations'
                                    ),

                                total_ie:
                                    getText(
                                        'sumSAM'
                                    ),

                                total_ops:
                                    getText(
                                        'countOPS'
                                    ),

                                max_ie:
                                    getText(
                                        'sumMaxIE'
                                    ),

                                avg_ie:
                                    getText(
                                        'sumAvgIE'
                                    ),

                                pcs_hour:
                                    getText(
                                        'sumPcsHour'
                                    ),

                                pcs_8h:
                                    getText(
                                        'sumPcs8H'
                                    ),

                                pcs_95h:
                                    getText(
                                        'sumPcs95H'
                                    ),

                                phu_vs_chinh:
                                    getText(
                                        'sumPhuVsChinh'
                                    ),

                                balance:
                                    getText(
                                        'sumBalance'
                                    ),

                                chinh_balance:
                                    getText(
                                        'sumChinhBal'
                                    ),

                                phu_balance:
                                    getText(
                                        'sumPhuBal'
                                    ),

                                stations:
                                    collectExcelStations()
                            })
                    }
                );

            if (!response.ok) {
                let message =
                    'Excel 导出失败';

                try {
                    const errorData =
                        await response.json();

                    message =
                        errorData.message ||
                        message;

                } catch (error) {
                    // Keep default message.
                }

                throw new Error(
                    message
                );
            }

            const blob =
                await response.blob();

            const objectUrl =
                window.URL
                    .createObjectURL(
                        blob
                    );

            const anchor =
                document
                    .createElement(
                        'a'
                    );

            const style =
                getText(
                    'sumStyle'
                );

            const version =
                getText(
                    'Version'
                ) ||
                'layout';

            anchor.href =
                objectUrl;

            anchor.download =
                `${style}_${version}.xlsx`;

            document.body
                .appendChild(
                    anchor
                );

            anchor.click();
            anchor.remove();

            window.URL
                .revokeObjectURL(
                    objectUrl
                );

        } catch (error) {
            console.error(
                'Export Excel failed:',
                error
            );

            alert(
                'Excel 导出失败：' +
                error.message
            );
        }
    }

    Object.assign(
        window,
        {
            getCookie,
            collectLayoutData,
            markDirty,
            markSaved,
            saveLayout,
            getNextVersionName,
            showSaveAsModal,
            saveAsLayout,
            releaseLayout,
            draftLayout,
            collectExcelStations,
            exportExcel
        }
    );

    window.BuilderApp =
        window.BuilderApp || {};

    window.BuilderApp.save = {
        collect:
            collectLayoutData,

        save:
            saveLayout,

        saveAs:
            saveAsLayout,

        release:
            releaseLayout,

        draft:
            draftLayout,

        exportExcel:
            exportExcel,

        markDirty,
        markSaved
    };

})(window, document);
