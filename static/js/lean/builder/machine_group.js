/*
 * EAGLENICE LEAN BUILDER
 * Machine Group and Machine Picker module.
 *
 * Load after config.js and summary.js, but before init.js.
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

    function getMachineGroupNames(card) {
        if (!card) {
            return {};
        }

        try {
            const parsed =
                JSON.parse(
                    card.dataset.machineGroupNames ||
                    '{}'
                );

            return (
                parsed &&
                typeof parsed === 'object' &&
                !Array.isArray(parsed)
            )
                ? parsed
                : {};

        } catch (error) {
            console.warn(
                'BUILDER: invalid machineGroupNames:',
                error
            );

            return {};
        }
    }

    function saveMachineGroupName(element) {
        const card =
            element?.closest(
                '.workstation-card'
            );

        if (!card) {
            return;
        }

        const machine =
            String(
                element.dataset.machine || ''
            ).trim();

        if (!machine) {
            return;
        }

        const names =
            getMachineGroupNames(card);

        names[machine] =
            element.value.trim() ||
            machine;

        card.dataset.machineGroupNames =
            JSON.stringify(names);

        if (
            typeof window.markDirty ===
            'function'
        ) {
            window.markDirty();
        }
    }

    function createMachineGroupHeader(
        machine,
        groupName,
        totalIE
    ) {
        const header =
            document.createElement('div');

        header.className =
            'machine-group-header';

        header.dataset.machine =
            machine;

        const input =
            document.createElement('input');

        input.className =
            'form-control form-control-sm ' +
            'machine-group-name';

        input.value =
            groupName;

        input.dataset.machine =
            machine;

        input.style.height = '22px';
        input.style.fontSize = '11px';
        input.style.padding = '1px 4px';

        input.addEventListener(
            'change',
            function () {
                saveMachineGroupName(this);
            }
        );

        input.addEventListener(
            'click',
            function (event) {
                event.stopPropagation();
            }
        );

        const ieElement =
            document.createElement('span');

        ieElement.className =
            'machine-group-ie ms-1';

        ieElement.textContent =
            Number(totalIE || 0)
                .toFixed(0);

        header.append(
            input,
            ieElement
        );

        return header;
    }

    function rebuildMachineGroups(card) {
        if (!card) {
            return;
        }

        const box =
            card.querySelector(
                '.group-box'
            );

        if (!box) {
            return;
        }

        /*
         * Read operation cards before clearing the group box.
         */
        const operations =
            Array.from(
                box.querySelectorAll(
                    '.operation-card'
                )
            );

        if (operations.length === 0) {
            box.replaceChildren();
            return;
        }

        const groups =
            new Map();

        const names =
            getMachineGroupNames(card);

        operations.forEach(
            function (operation) {
                const machine =
                    String(
                        operation.dataset.machine ||
                        'NO MACHINE'
                    );

                if (!groups.has(machine)) {
                    groups.set(
                        machine,
                        []
                    );
                }

                groups
                    .get(machine)
                    .push(operation);
            }
        );

        box.replaceChildren();

        groups.forEach(
            function (
                machineOperations,
                machine
            ) {
                const totalIE =
                    machineOperations.reduce(
                        function (
                            total,
                            operation
                        ) {
                            return (
                                total +
                                (
                                    Number(
                                        operation.dataset.ie ||
                                        0
                                    ) || 0
                                )
                            );
                        },
                        0
                    );

                const groupName =
                    names[machine] ||
                    machine;

                const header =
                    createMachineGroupHeader(
                        machine,
                        groupName,
                        totalIE
                    );

                box.appendChild(header);

                machineOperations.forEach(
                    function (operation) {
                        box.appendChild(
                            operation
                        );
                    }
                );
            }
        );
    }

    function showMachinePicker(
        element,
        clickEvent = null
    ) {
        const activeEvent =
            clickEvent ||
            window.event;

        activeEvent
            ?.stopPropagation();

        window.currentMachineOp =
            element?.closest(
                '.operation-card'
            ) || null;

        window.selectedMachineModel =
            null;

        const searchInput =
            document.getElementById(
                'machineSearch'
            );

        if (searchInput) {
            searchInput.value = '';
        }

        renderMachineList();
        clearMachinePreview();

        const modalElement =
            document.getElementById(
                'machinePickerModal'
            );

        if (!modalElement) {
            console.error(
                'BUILDER: machinePickerModal not found.'
            );
            return;
        }

        window.bootstrap.Modal
            .getOrCreateInstance(
                modalElement
            )
            .show();
    }

    function renderMachineList() {
        const searchInput =
            document.getElementById(
                'machineSearch'
            );

        const listElement =
            document.getElementById(
                'machineList'
            );

        if (!listElement) {
            return;
        }

        const keyword =
            String(
                searchInput?.value || ''
            )
                .trim()
                .toLowerCase();

        const machineModels =
            Array.isArray(
                window.MACHINE_MODELS
            )
                ? window.MACHINE_MODELS
                : [];

        const html =
            machineModels
                .filter(
                    function (model) {
                        const text = [
                            model.code,
                            model.name,
                            model.description
                        ]
                            .join(' ')
                            .toLowerCase();

                        return text.includes(
                            keyword
                        );
                    }
                )
                .map(
                    function (model) {
                        const icon =
                            model.icon_url
                                ? `
                                    <img
                                        src="${escapeHtml(model.icon_url)}"
                                        alt=""
                                        style="
                                            width:28px;
                                            height:28px;
                                            object-fit:contain;
                                        ">
                                  `
                                : `
                                    <span class="badge bg-secondary">
                                        ${escapeHtml(model.code)}
                                    </span>
                                  `;

                        return `
                            <div
                                class="machine-item border rounded p-2 mb-1"
                                style="cursor:pointer;"
                                onclick="selectMachineModel(${Number(model.id)})"
                                ondblclick="applySelectedMachine()">

                                <div class="d-flex align-items-center gap-2">
                                    ${icon}

                                    <div>
                                        <div>
                                            <b>${escapeHtml(model.code)}</b>
                                            -
                                            ${escapeHtml(model.name)}
                                        </div>

                                        <div class="text-muted small">
                                            ${escapeHtml(model.description || '')}
                                        </div>
                                    </div>
                                </div>
                            </div>
                        `;
                    }
                )
                .join('');

        listElement.innerHTML = html;
    }

    function selectMachineModel(id) {
        const machineModels =
            Array.isArray(
                window.MACHINE_MODELS
            )
                ? window.MACHINE_MODELS
                : [];

        window.selectedMachineModel =
            machineModels.find(
                function (model) {
                    return (
                        String(model.id) ===
                        String(id)
                    );
                }
            ) || null;

        const selected =
            window.selectedMachineModel;

        if (!selected) {
            clearMachinePreview();
            return;
        }

        const image =
            document.getElementById(
                'machinePreviewImage'
            );

        if (image) {
            if (selected.image_url) {
                image.src =
                    selected.image_url;

                image.style.display = '';
            } else {
                image.removeAttribute('src');
                image.style.display = 'none';
            }
        }

        const code =
            document.getElementById(
                'machinePreviewCode'
            );

        const name =
            document.getElementById(
                'machinePreviewName'
            );

        const description =
            document.getElementById(
                'machinePreviewDescription'
            );

        if (code) {
            code.textContent =
                selected.code || '';
        }

        if (name) {
            name.textContent =
                selected.name || '';
        }

        if (description) {
            description.textContent =
                selected.description || '';
        }
    }

    function clearMachinePreview() {
        const image =
            document.getElementById(
                'machinePreviewImage'
            );

        if (image) {
            image.removeAttribute('src');
            image.style.display = 'none';
        }

        [
            'machinePreviewCode',
            'machinePreviewName',
            'machinePreviewDescription'
        ].forEach(
            function (elementId) {
                const element =
                    document.getElementById(
                        elementId
                    );

                if (element) {
                    element.textContent = '';
                }
            }
        );
    }

    function applySelectedMachine() {
        const operation =
            window.currentMachineOp;

        const machineModel =
            window.selectedMachineModel;

        if (
            !operation ||
            !machineModel
        ) {
            return;
        }

        operation.dataset.machine =
            machineModel.code || '';

        operation.dataset.machineModelId =
            machineModel.id || '';

        const machineElement =
            operation.querySelector(
                '.op-machine'
            );

        if (machineElement) {
            machineElement.textContent =
                String(
                    machineModel.code || ''
                ).substring(0, 3);

            machineElement.title =
                machineModel.name || '';
        }

        const workstation =
            operation.closest(
                '.workstation-card'
            );

        if (workstation) {
            rebuildMachineGroups(
                workstation
            );

            if (
                typeof window
                    .refreshAllBalanceUI ===
                'function'
            ) {
                window.refreshAllBalanceUI();
            }
        }

        if (
            typeof window.markDirty ===
            'function'
        ) {
            window.markDirty();
        }

        const modalElement =
            document.getElementById(
                'machinePickerModal'
            );

        if (modalElement) {
            window.bootstrap.Modal
                .getInstance(
                    modalElement
                )
                ?.hide();
        }
    }

    Object.assign(
        window,
        {
            getMachineGroupNames,
            saveMachineGroupName,
            rebuildMachineGroups,
            showMachinePicker,
            renderMachineList,
            selectMachineModel,
            clearMachinePreview,
            applySelectedMachine
        }
    );

    window.BuilderApp =
        window.BuilderApp || {};

    window.BuilderApp.machineGroup = {
        getNames:
            getMachineGroupNames,

        saveName:
            saveMachineGroupName,

        rebuild:
            rebuildMachineGroups,

        openPicker:
            showMachinePicker,

        renderPicker:
            renderMachineList,

        selectMachine:
            selectMachineModel,

        applyMachine:
            applySelectedMachine
    };

})(window, document);
