/*
 * EAGLENICE LEAN BUILDER
 * Summary, balance indicators and action-button state.
 *
 * Load order:
 * 1. config.js
 * 2. summary.js
 * 3. current inline BUILDER business functions
 * 4. init.js
 */
(function (window, document) {
    'use strict';

    function getNumberFromElement(
        parent,
        selector
    ) {
        const element =
            parent?.querySelector(selector);

        const rawValue =
            element?.textContent || '0';

        const numberValue =
            Number.parseFloat(rawValue);

        return Number.isFinite(numberValue)
            ? numberValue
            : 0;
    }

    function setText(
        elementId,
        value
    ) {
        const element =
            document.getElementById(elementId);

        if (element) {
            element.textContent = value;
        }
    }

    function updateActionButtons() {
        const hasUnsaved =
            Boolean(window.layoutDirty);

        /*
         * Keep the current BUILDER rule:
         * - Save and Save As are enabled only when dirty.
         * - Excel and Release are disabled while dirty.
         */
        window.jQuery('#btnSave')
            .prop('disabled', !hasUnsaved);

        window.jQuery('#btnSaveAs')
            .prop('disabled', !hasUnsaved);

        window.jQuery('#btnExcel')
            .prop('disabled', hasUnsaved);

        window.jQuery('#btnRelease')
            .prop('disabled', hasUnsaved);
    }

    function getBalanceBadgeClass(balance) {
        if (balance >= 90) {
            return 'bg-success';
        }

        if (balance >= 80) {
            return 'bg-warning';
        }

        return 'bg-danger';
    }

    function setBalanceBadge(
        elementId,
        balance
    ) {
        const badge =
            document.getElementById(elementId);

        if (!badge) {
            return;
        }

        badge.textContent =
            balance.toFixed(0) + '%';

        badge.className =
            'badge ' +
            getBalanceBadgeClass(balance);
    }

    function calculateSectionBalance(section) {
        const cards =
            document.querySelectorAll(
                `.workstation-card[data-section="${section}"]`
            );

        if (cards.length === 0) {
            return 0;
        }

        let totalIE = 0;
        let maxIE = 0;

        cards.forEach(function (card) {
            const ie =
                getNumberFromElement(
                    card,
                    '.total-ie'
                );

            totalIE += ie;
            maxIE = Math.max(maxIE, ie);
        });

        if (maxIE === 0) {
            return 0;
        }

        return (
            totalIE /
            (
                maxIE *
                cards.length
            )
        ) * 100;
    }

    function calcSectionData(section) {
        const cards =
            document.querySelectorAll(
                `.workstation-card[data-section="${section}"]`
            );

        const wsCount = cards.length;

        let opCount = 0;
        let totalIE = 0;
        let maxIE = 0;

        cards.forEach(function (card) {
            const ie =
                getNumberFromElement(
                    card,
                    '.total-ie'
                );

            const ops =
                getNumberFromElement(
                    card,
                    '.op-count'
                );

            totalIE += ie;
            opCount += ops;
            maxIE = Math.max(maxIE, ie);
        });

        let balance = 0;

        if (
            wsCount > 0 &&
            maxIE > 0
        ) {
            balance =
                (
                    totalIE /
                    (
                        maxIE *
                        wsCount
                    )
                ) * 100;
        }

        return {
            ws: wsCount,
            ops: opCount,
            ie: totalIE,
            balance: Math.round(balance)
        };
    }

    function refreshStationMetrics(groupId) {
        const card =
            document.querySelector(
                `.workstation-card[data-group-id="${groupId}"]`
            );

        if (!card) {
            return;
        }

        const operations =
            card.querySelectorAll(
                '.operation-card'
            );

        let totalIE = 0;
        const machineSet = new Set();

        operations.forEach(function (operation) {
            totalIE +=
                Number.parseFloat(
                    operation.dataset.ie || '0'
                ) || 0;

            if (operation.dataset.machine) {
                machineSet.add(
                    operation.dataset.machine
                );
            }
        });

        const totalIEElement =
            card.querySelector('.total-ie');

        const operationCountElement =
            card.querySelector('.op-count');

        const balanceElement =
            card.querySelector('.balance-value');

        const machineCountElement =
            card.querySelector('.machine-count');

        if (totalIEElement) {
            totalIEElement.textContent =
                totalIE.toFixed(0);
        }

        if (operationCountElement) {
            operationCountElement.textContent =
                String(operations.length);
        }

        /*
         * Preserve the current temporary value.
         * refreshStationBalance() replaces it with GAP.
         */
        if (balanceElement) {
            balanceElement.textContent =
                String(operations.length);
        }

        if (machineCountElement) {
            machineCountElement.textContent =
                String(machineSet.size);
        }
    }

    function refreshStationBalance(section) {
        const cards =
            document.querySelectorAll(
                `.workstation-card[data-section="${section}"]`
            );

        let maxIE = 0;

        cards.forEach(function (card) {
            maxIE = Math.max(
                maxIE,
                getNumberFromElement(
                    card,
                    '.total-ie'
                )
            );
        });

        cards.forEach(function (card) {
            const ie =
                getNumberFromElement(
                    card,
                    '.total-ie'
                );

            const gap =
                maxIE - ie;

            const gapPercentage =
                maxIE > 0
                    ? (
                        gap /
                        maxIE
                    ) * 100
                    : 0;

            const gapElement =
                card.querySelector(
                    '.balance-value'
                );

            if (!gapElement) {
                return;
            }

            gapElement.textContent =
                String(gap);

            gapElement.classList.remove(
                'text-danger',
                'text-white',
                'bg-danger',
                'fw-bold',
                'px-1',
                'rounded'
            );

            card.classList.remove(
                'ws-bottleneck'
            );

            if (gap === 0) {
                card.classList.add(
                    'ws-bottleneck'
                );

                gapElement.classList.add(
                    'text-white',
                    'bg-danger',
                    'fw-bold',
                    'px-1',
                    'rounded'
                );

                return;
            }

            if (gapPercentage > 10) {
                gapElement.classList.add(
                    'text-danger',
                    'fw-bold'
                );
            }
        });
    }

    function updateSectionHeader(
        section,
        targetId,
        data
    ) {
        let balance = data.bal;

        if (
            data.ws > 0 &&
            data.max_ie > 0
        ) {
            balance =
                (
                    data.ie /
                    (
                        data.max_ie *
                        data.ws
                    )
                ) * 100;
        }

        const color =
            getBalanceBadgeClass(balance);

        if (section === 'CHINH') {
            setBalanceBadge(
                'sumChinhBal',
                balance
            );
        }

        if (section === 'PHU') {
            setBalanceBadge(
                'sumPhuBal',
                balance
            );
        }

        const target =
            document.getElementById(targetId);

        if (!target) {
            return;
        }

        target.innerHTML = `
            <div class="d-flex justify-content-between small mb-1">
                <span>MAX IE:${data.max_ie}</span>
                <span>WS:${data.ws}</span>
                <span>OPS:${data.ops}</span>
                <span>IE:${data.ie.toFixed(0)}</span>
            </div>

            <div class="progress" style="height:12px;">
                <div
                    class="progress-bar ${color}"
                    role="progressbar"
                    style="width:${balance}%">
                    ${balance.toFixed(0)}%
                </div>
            </div>
        `;
    }

    function refreshSectionSummary() {
        const summary = {
            CHINH: {
                ws: 0,
                ops: 0,
                ie: 0,
                max_ie: 0,
                bal: 0
            },

            PHU: {
                ws: 0,
                ops: 0,
                ie: 0,
                max_ie: 0,
                bal: 0
            }
        };

        document
            .querySelectorAll(
                '.workstation-card'
            )
            .forEach(function (card) {
                const section =
                    card.dataset.section;

                if (!summary[section]) {
                    return;
                }

                const totalIE =
                    getNumberFromElement(
                        card,
                        '.total-ie'
                    );

                const operationCount =
                    card.querySelectorAll(
                        '.operation-card'
                    ).length;

                summary[section].ws += 1;
                summary[section].ops +=
                    operationCount;

                summary[section].bal +=
                    calculateSectionBalance(
                        section
                    );

                summary[section].ie +=
                    totalIE;

                summary[section].max_ie =
                    Math.max(
                        summary[section].max_ie,
                        totalIE
                    );
            });

        updateSectionHeader(
            'CHINH',
            'chinhSummary',
            summary.CHINH
        );

        updateSectionHeader(
            'PHU',
            'phuSummary',
            summary.PHU
        );
    }

    function resetTopSummary() {
        const chinhBadge =
            document.getElementById(
                'sumChinhBal'
            );

        const phuBadge =
            document.getElementById(
                'sumPhuBal'
            );

        if (chinhBadge) {
            chinhBadge.textContent = '0%';
            chinhBadge.className =
                'badge bg-secondary';
        }

        if (phuBadge) {
            phuBadge.textContent = '0%';
            phuBadge.className =
                'badge bg-secondary';
        }

        setText('sumStations', '0');
        setText('sumSAM', '0');
        setText('countOPS', '0');
        setText('sumMaxIE', '0');
        setText('sumAvgIE', '0');
        setText('sumPcsHour', '0');
        setText('sumPcs8H', '0');
        setText('sumPcs95H', '0');
        setText('sumBalance', '0%');
        setText('sumPhuVsChinh', '0%');
    }

    function refreshSummary() {
        let totalIE = 0;
        let totalOperations = 0;

        const stationIEs = [];

        const sectionMaxIE = {
            CHINH: 0,
            PHU: 0
        };

        document
            .querySelectorAll(
                '.workstation-card'
            )
            .forEach(function (card) {
                let stationIE = 0;

                card
                    .querySelectorAll(
                        '.operation-card'
                    )
                    .forEach(function (operation) {
                        const ie =
                            Number.parseFloat(
                                operation.dataset.ie ||
                                '0'
                            ) || 0;

                        stationIE += ie;
                        totalIE += ie;
                        totalOperations += 1;
                    });

                if (stationIE > 0) {
                    stationIEs.push(
                        stationIE
                    );
                }

                const section =
                    card.dataset.section;

                if (
                    Object.hasOwn(
                        sectionMaxIE,
                        section
                    )
                ) {
                    sectionMaxIE[section] =
                        Math.max(
                            sectionMaxIE[section],
                            stationIE
                        );
                }
            });

        if (stationIEs.length === 0) {
            resetTopSummary();
            return;
        }

        const workstationCount =
            stationIEs.length;

        const maxIE =
            Math.max(...stationIEs);

        const averageIE =
            totalIE /
            workstationCount;

        const piecesPerHour =
            maxIE > 0
                ? 3600 / maxIE
                : 0;

        const pieces8Hours =
            piecesPerHour * 8;

        const pieces95Hours =
            piecesPerHour * 9.5;

        const balance =
            maxIE > 0
                ? (
                    totalIE /
                    (
                        maxIE *
                        workstationCount
                    )
                ) * 100
                : 0;

        setText(
            'sumSAM',
            totalIE.toFixed(0)
        );

        setText(
            'countOPS',
            String(totalOperations)
        );

        setText(
            'sumStations',
            String(workstationCount)
        );

        setText(
            'sumMaxIE',
            maxIE.toFixed(0)
        );

        setText(
            'sumAvgIE',
            averageIE.toFixed(0)
        );

        setText(
            'sumPcsHour',
            piecesPerHour.toFixed(1)
        );

        setText(
            'sumPcs8H',
            pieces8Hours.toFixed(0)
        );

        setText(
            'sumPcs95H',
            pieces95Hours.toFixed(0)
        );

        const balanceElement =
            document.getElementById(
                'sumBalance'
            );

        if (balanceElement) {
            balanceElement.textContent =
                balance.toFixed(1) + '%';

            balanceElement.className =
                'badge ' +
                getBalanceBadgeClass(balance);
        }

        let phuVsChinh = 0;

        /*
         * Preserve the existing formula:
         * (CHINH max IE - PHU max IE) / PHU max IE
         */
        if (
            sectionMaxIE.PHU > 0 &&
            sectionMaxIE.CHINH > 0
        ) {
            phuVsChinh =
                (
                    (
                        sectionMaxIE.CHINH -
                        sectionMaxIE.PHU
                    ) /
                    sectionMaxIE.PHU
                ) * 100;
        }

        const phuVsChinhElement =
            document.getElementById(
                'sumPhuVsChinh'
            );

        if (phuVsChinhElement) {
            phuVsChinhElement.textContent =
                phuVsChinh.toFixed(0) + '%';

            phuVsChinhElement.className =
                phuVsChinh >= 0 &&
                phuVsChinh <= 10
                    ? 'text-success'
                    : 'text-danger';
        }
    }

    function refreshOpPoolCount() {
        const count =
            document.querySelectorAll(
                '#operationPool > .operation-card'
            ).length;

        setText(
            'opPoolCount',
            String(count)
        );
    }

    function updateGroupIE(
        groupId,
        totalIE
    ) {
        const card =
            document.querySelector(
                `.workstation-card[data-group-id="${groupId}"]`
            );

        const ieElement =
            card?.querySelector(
                '.total-ie'
            );

        if (!ieElement) {
            return;
        }

        ieElement.textContent =
            Number(totalIE).toFixed(2);

        ieElement.classList.remove(
            'ie-green',
            'ie-yellow',
            'ie-red'
        );

        if (totalIE < 25) {
            ieElement.classList.add(
                'ie-green'
            );
        } else if (totalIE < 35) {
            ieElement.classList.add(
                'ie-yellow'
            );
        } else {
            ieElement.classList.add(
                'ie-red'
            );
        }
    }

    function updateBalance(
        groupId,
        totalIE
    ) {
        const target = 50;

        const difference =
            Number(totalIE) -
            target;

        const card =
            document.querySelector(
                `.workstation-card[data-group-id="${groupId}"]`
            );

        const balanceElement =
            card?.querySelector(
                '.balance-value'
            );

        if (!balanceElement) {
            return;
        }

        balanceElement.textContent =
            difference.toFixed(1);

        balanceElement.classList.remove(
            'balance-green',
            'balance-yellow',
            'balance-red'
        );

        if (difference > 5) {
            balanceElement.classList.add(
                'balance-red'
            );
        } else if (difference < -5) {
            balanceElement.classList.add(
                'balance-yellow'
            );
        } else {
            balanceElement.classList.add(
                'balance-green'
            );
        }
    }

    /*
     * Export with the existing global names so no current
     * BUILDER caller needs to be changed.
     */
    Object.assign(window, {
        updateActionButtons,
        getBalanceBadgeClass,
        setBalanceBadge,
        calculateSectionBalance,
        calcSectionData,
        refreshStationMetrics,
        refreshStationBalance,
        updateSectionHeader,
        refreshSectionSummary,
        refreshSummary,
        refreshOpPoolCount,
        updateGroupIE,
        updateBalance
    });

    window.BuilderApp =
        window.BuilderApp || {};

    window.BuilderApp.summary = {
        refresh: refreshSummary,
        refreshSections:
            refreshSectionSummary,
        refreshStation:
            refreshStationMetrics,
        refreshStationBalance,
        refreshPoolCount:
            refreshOpPoolCount,
        updateActionButtons
    };

})(window, document);
