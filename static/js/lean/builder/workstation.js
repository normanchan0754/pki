/*
 * EAGLENICE LEAN BUILDER
 * Workstation rendering, restoration and drag/drop module.
 *
 * Load after:
 *   config.js
 *   summary.js
 *   machine_group.js
 *
 * Load before:
 *   init.js
 */
(function (window, document) {
    'use strict';

    function escapeHtml(value) {
        return String(value ?? '')
            .replaceAll('&', '&amp;')
            .replaceAll('<', '&lt;')
            .replaceAll('>', '&gt;')
            .replaceAll('"', '&quot;')
            .replaceAll("'", '&#039;');
    }

    function createTemporaryGroupId() {
        return (
            'tmp_' +
            Date.now() +
            '_' +
            Math.floor(
                Math.random() * 1000
            )
        );
    }

    function getWorkspaceBySection(section) {
        return document.getElementById(
            section === 'PHU'
                ? 'workspace_finishing'
                : 'workspace_sewing'
        );
    }

    function buildOperationCard(operation) {
        const ie =
            operation.ie_time ??
            operation.ie ??
            0;

        const machine =
            String(
                operation.machine_type ??
                operation.machine ??
                ''
            );

        const operationId =
            operation.op_id ??
            operation.id ??
            '';

        const operationName =
            String(
                operation.op_name ?? ''
            );

        const operationCode =
            String(
                operation.op_code ?? ''
            );

        const machineModelId =
            operation.machine_model_id ??
            '';

        const detailId =
            operation.detail_id ??
            '';

        return `
            <div class="operation-card"
                 data-id="${escapeHtml(operationId)}"
                 data-name="${escapeHtml(operationName)}"
                 data-code="${escapeHtml(operationCode)}"
                 data-ie="${escapeHtml(ie)}"
                 data-machine="${escapeHtml(machine)}"
                 data-machine-model-id="${escapeHtml(machineModelId)}"
                 data-detail-id="${escapeHtml(detailId)}">

                <span class="section-tag sewing"></span>

                <span class="op-machine"
                      title="點擊選擇 Machine Model"
                      onclick="showMachinePicker(this)">
                    ${escapeHtml(machine.substring(0, 3))}
                </span>

                <span class="op-code">
                    ${escapeHtml(operationCode)}
                </span>

                <span class="op-name"
                      title="${escapeHtml(operationName)}">
                    ${escapeHtml(operationName)}
                </span>

                <span class="op-ie">
                    ${escapeHtml(ie)}
                </span>
            </div>
        `;
    }

    function renderWorkstationCard(
        data,
        insertBeforeElement = null
    ) {
        const section =
            data.section === 'PHU'
                ? 'PHU'
                : 'CHINH';

        const sectionClass =
            section === 'PHU'
                ? 'ws-phu'
                : 'ws-chinh';

        const groupId =
            String(
                data.group_id ?? ''
            );

        const groupName =
            String(
                data.group_name ?? ''
            );

        const totalIE =
            Number(
                data.total_ie ?? 0
            ) || 0;

        const html = `
            <div class="card workstation-card ${sectionClass}"
                 data-group-id="${escapeHtml(groupId)}"
                 data-section="${escapeHtml(section)}"
                 style="left:6px;top:6px;">

                <div class="card-header workstation-header">
                    <div class="station-head">
                        <span class="station-drag"
                              style="cursor:move;font-weight:bold;">
                            ☰
                        </span>

                        <span class="head-kpi">
                            IE:
                            <span class="total-ie">
                                ${totalIE.toFixed(0)}
                            </span>
                        </span>

                        <span class="head-kpi">
                            OP:
                            <span class="op-count">0</span>
                        </span>

                        <span class="head-kpi">
                            MC:
                            <span class="badge bg-primary me-2 machine-count">
                                0
                            </span>
                        </span>

                        <span class="head-kpi">
                            G:
                            <span class="balance-value">0</span>
                        </span>

                        <button type="button"
                                class="btn btn-sm btn-light"
                                onclick="toggleDetail(this)">
                            ▼
                        </button>
                    </div>

                    <input class="form-control form-control-sm group-name mt-1"
                           value="${escapeHtml(groupName)}"
                           onchange="saveGroupName(this)">
                </div>

                <div class="card-body group-box detail-body"
                     data-group-id="${escapeHtml(groupId)}">
                </div>
            </div>
        `;

        const workspace =
            getWorkspaceBySection(section);

        if (!workspace) {
            throw new Error(
                'BUILDER: workspace not found for section ' +
                section
            );
        }

        let stationCard;

        if (
            insertBeforeElement &&
            insertBeforeElement.parentElement ===
                workspace
        ) {
            insertBeforeElement.insertAdjacentHTML(
                'beforebegin',
                html
            );

            stationCard =
                insertBeforeElement
                    .previousElementSibling;
        } else {
            workspace.insertAdjacentHTML(
                'beforeend',
                html
            );

            stationCard =
                workspace.lastElementChild;
        }

        const machineGroupNames = {};

        (
            Array.isArray(
                data.machine_groups
            )
                ? data.machine_groups
                : []
        ).forEach(function (machineGroup) {
            const machine =
                String(
                    machineGroup.machine ?? ''
                );

            if (!machine) {
                return;
            }

            machineGroupNames[machine] =
                String(
                    machineGroup
                        .machine_group_name ??
                    machine
                );
        });

        stationCard.dataset.machineGroupNames =
            JSON.stringify(
                machineGroupNames
            );

        const groupBox =
            stationCard.querySelector(
                '.group-box'
            );

        bindGroupSortable(
            groupBox
        );

        return stationCard;
    }

    function restoreOperations(group) {
        const stationCard =
            document.querySelector(
                `.workstation-card[data-group-id="${CSS.escape(
                    String(group.group_id)
                )}"]`
            );

        if (!stationCard) {
            return;
        }

        const box =
            stationCard.querySelector(
                '.group-box'
            );

        if (!box) {
            return;
        }

        const operations =
            Array.isArray(
                group.operations
            )
                ? [...group.operations]
                : [];

        operations
            .sort(
                function (first, second) {
                    return (
                        Number(
                            first.sort_no || 0
                        ) -
                        Number(
                            second.sort_no || 0
                        )
                    );
                }
            )
            .forEach(
                function (operation) {
                    box.insertAdjacentHTML(
                        'beforeend',
                        buildOperationCard(
                            operation
                        )
                    );
                }
            );
    }

    function restoreLayout() {
        const savedGroups =
            Array.isArray(
                window.SAVED_GROUPS
            )
                ? window.SAVED_GROUPS
                : [];

        savedGroups.forEach(
            function (group) {
                const operations =
                    Array.isArray(
                        group.operations
                    )
                        ? group.operations
                        : [];

                /*
                 * Empty saved groups are not rendered.
                 */
                if (operations.length === 0) {
                    return;
                }

                renderWorkstationCard(
                    group
                );

                restoreOperations(
                    group
                );
            }
        );

        if (
            typeof window
                .refreshAllBalanceUI ===
            'function'
        ) {
            window.refreshAllBalanceUI();
        }
    }

    function attachOperationCard(
        stationCard,
        operationCard,
        detailId = null
    ) {
        const box =
            stationCard?.querySelector(
                '.group-box'
            );

        if (
            !box ||
            !operationCard
        ) {
            return;
        }

        box.appendChild(
            operationCard
        );

        if (detailId) {
            operationCard.dataset.detailId =
                detailId;
        }
    }

    function afterOperationChanged(
        newGroupId = null,
        oldGroupId = null
    ) {
        window.setTimeout(
            function () {
                if (
                    typeof window
                        .refreshAllBalanceUI ===
                    'function'
                ) {
                    window
                        .refreshAllBalanceUI();
                }

                if (
                    typeof window
                        .refreshOpPoolCount ===
                    'function'
                ) {
                    window
                        .refreshOpPoolCount();
                }

                if (
                    typeof window.markDirty ===
                    'function'
                ) {
                    window.markDirty();
                }

                window.dispatchEvent(
                    new CustomEvent(
                        'builder:operation-changed',
                        {
                            detail: {
                                newGroupId,
                                oldGroupId
                            }
                        }
                    )
                );
            },
            0
        );
    }

    function removeAllEmptyStations() {
        document
            .querySelectorAll(
                '.workstation-card'
            )
            .forEach(
                function (card) {
                    const operationCount =
                        card.querySelectorAll(
                            '.group-box .operation-card'
                        ).length;

                    if (
                        operationCount === 0
                    ) {
                        card.remove();
                    }
                }
            );
    }

    function removeEmptyStation(groupId) {
        const card =
            document.querySelector(
                `.workstation-card[data-group-id="${CSS.escape(
                    String(groupId)
                )}"]`
            );

        if (!card) {
            return;
        }

        const operationCount =
            card.querySelectorAll(
                '.operation-card'
            ).length;

        if (operationCount === 0) {
            card.remove();
        }
    }

    function createWorkstation(event) {
        const operationCard =
            event?.item;

        const targetWorkspace =
            event?.to;

        if (
            !operationCard ||
            !targetWorkspace
        ) {
            return;
        }

        const section =
            String(
                targetWorkspace.dataset.section ||
                'CHINH'
            );

        const temporaryGroupId =
            createTemporaryGroupId();

        const firstOperationCode =
            String(
                operationCard.dataset.code ||
                ''
            );

        const stationData = {
            group_id:
                temporaryGroupId,

            section:
                section,

            /*
             * New workstation name defaults to the
             * first operation code.
             */
            group_name:
                firstOperationCode,

            total_ie:
                0,

            machine_groups:
                []
        };

        let insertBeforeElement = null;

        if (
            Number.isInteger(
                event.newIndex
            )
        ) {
            const workstationCards =
                Array.from(
                    targetWorkspace
                        .querySelectorAll(
                            ':scope > .workstation-card'
                        )
                );

            insertBeforeElement =
                workstationCards[
                    event.newIndex
                ] || null;
        }

        const stationCard =
            renderWorkstationCard(
                stationData,
                insertBeforeElement
            );

        attachOperationCard(
            stationCard,
            operationCard
        );

        afterOperationChanged(
            temporaryGroupId,
            null
        );
    }

    function addOperationToGroup(event) {
        afterOperationChanged(
            event?.to?.dataset
                ?.groupId || null,
            null
        );
    }

    function moveOperation(event) {
        afterOperationChanged(
            event?.to?.dataset
                ?.groupId || null,

            event?.from?.dataset
                ?.groupId || null
        );
    }

    function removeOperation(event) {
        if (event?.item) {
            event.item.dataset.detailId =
                '';
        }

        afterOperationChanged(
            null,

            event?.from?.dataset
                ?.groupId || null
        );
    }

    function updateSortNo(event) {
        if (
            event?.to?.id ===
            'operationPool'
        ) {
            return;
        }

        afterOperationChanged(
            event?.to?.dataset
                ?.groupId || null,

            event?.from?.dataset
                ?.groupId || null
        );
    }

    function handleOperationAdd(event) {
        if (
            event?.from?.id ===
            'operationPool'
        ) {
            addOperationToGroup(
                event
            );

            return;
        }

        if (
            event?.from?.classList
                ?.contains(
                    'group-box'
                )
        ) {
            moveOperation(
                event
            );
        }
    }

    function handleOperationRemove(event) {
        if (
            event?.to?.id ===
            'operationPool'
        ) {
            removeOperation(
                event
            );
        }
    }

    function bindGroupSortable(box) {
        if (
            !box ||
            box.dataset.sortableBound ===
                '1'
        ) {
            return;
        }

        if (
            typeof window.Sortable !==
            'function'
        ) {
            throw new Error(
                'BUILDER: SortableJS is not loaded.'
            );
        }

        new window.Sortable(
            box,
            {
                group: 'shared',
                animation: 150,
                draggable:
                    '.operation-card',
                filter:
                    '.machine-group-header',
                preventOnFilter:
                    false,

                onAdd:
                    handleOperationAdd,

                onRemove:
                    handleOperationRemove,

                onEnd:
                    updateSortNo
            }
        );

        box.dataset.sortableBound =
            '1';
    }

    function updateStationSort() {
        const stationOrder =
            [];

        document
            .querySelectorAll(
                '.workstation-card'
            )
            .forEach(
                function (card, index) {
                    stationOrder.push({
                        group_id:
                            card.dataset.groupId,

                        sort_no:
                            index + 1
                    });
                }
            );

        if (
            typeof window.markDirty ===
            'function'
        ) {
            window.markDirty();
        }

        window.dispatchEvent(
            new CustomEvent(
                'builder:station-order-changed',
                {
                    detail: {
                        stations:
                            stationOrder
                    }
                }
            )
        );

        return stationOrder;
    }

    function saveGroupName(element) {
        const card =
            element?.closest(
                '.workstation-card'
            );

        if (!card) {
            return;
        }

        const groupId =
            String(
                card.dataset.groupId ||
                ''
            );

        const value =
            element.value;

        /*
         * Update SAVED_GROUPS only for a group that
         * already exists in the saved source.
         *
         * Temporary groups remain represented by
         * the current DOM input until Save.
         */
        const savedGroup =
            (
                Array.isArray(
                    window.SAVED_GROUPS
                )
                    ? window.SAVED_GROUPS
                    : []
            ).find(
                function (group) {
                    return (
                        String(
                            group.group_id
                        ) === groupId
                    );
                }
            );

        if (savedGroup) {
            savedGroup.group_name =
                value;
        }

        if (
            typeof window.markDirty ===
            'function'
        ) {
            window.markDirty();
        }
    }

    function refreshAllBalanceUI() {
        removeAllEmptyStations();

        document
            .querySelectorAll(
                '.workstation-card'
            )
            .forEach(
                function (card) {
                    if (
                        typeof window
                            .rebuildMachineGroups ===
                        'function'
                    ) {
                        window
                            .rebuildMachineGroups(
                                card
                            );
                    }

                    const groupId =
                        card.dataset.groupId;

                    if (
                        groupId &&
                        typeof window
                            .refreshStationMetrics ===
                        'function'
                    ) {
                        window
                            .refreshStationMetrics(
                                groupId
                            );
                    }
                }
            );

        window.refreshStationBalance?.(
            'CHINH'
        );

        window.refreshStationBalance?.(
            'PHU'
        );

        window.refreshSectionSummary?.();
        window.refreshSummary?.();
    }

    Object.assign(
        window,
        {
            buildOperationCard,
            renderWorkstationCard,
            restoreOperations,
            restoreLayout,
            attachOperationCard,
            afterOperationChanged,
            removeAllEmptyStations,
            removeEmptyStation,
            createWorkstation,
            addOperationToGroup,
            moveOperation,
            removeOperation,
            updateSortNo,
            handleOperationAdd,
            handleOperationRemove,
            bindGroupSortable,
            updateStationSort,
            saveGroupName,
            refreshAllBalanceUI
        }
    );

    window.BuilderApp =
        window.BuilderApp || {};

    window.BuilderApp.workstation = {
        render:
            renderWorkstationCard,

        restore:
            restoreLayout,

        create:
            createWorkstation,

        removeEmpty:
            removeAllEmptyStations,

        updateOrder:
            updateStationSort,

        refresh:
            refreshAllBalanceUI
    };

})(window, document);
