/*
 * EAGLENICE LEAN BUILDER
 * General UI and display controls.
 */
(function (window, document) {
    'use strict';

    function filterOperationPool() {
        const searchInput =
            document.getElementById('opSearch');

        const keyword =
            String(searchInput?.value || '')
                .trim()
                .toLowerCase();

        document
            .querySelectorAll(
                '#operationPool .operation-card'
            )
            .forEach(function (card) {
                const searchableText = [
                    card.dataset.code || '',
                    card.dataset.name || '',
                    card.dataset.machine || ''
                ]
                    .join(' ')
                    .toLowerCase();

                card.style.display =
                    searchableText.includes(keyword)
                        ? ''
                        : 'none';
            });
    }

    function updateCompactButton(isCompact) {
        const button =
            document.getElementById('btnCompact');

        if (!button) {
            return;
        }

        button.classList.toggle(
            'btn-secondary',
            isCompact
        );

        button.classList.toggle(
            'btn-outline-secondary',
            !isCompact
        );

        const icon =
            button.querySelector('i');

        if (!icon) {
            return;
        }

        icon.classList.toggle(
            'bi-arrows-collapse',
            !isCompact
        );

        icon.classList.toggle(
            'bi-arrows-expand',
            isCompact
        );
    }

    function toggleCompactMode(forceState = null) {
        const shouldCompact =
            typeof forceState === 'boolean'
                ? forceState
                : !document.body.classList.contains(
                    'compact-mode'
                );

        document.body.classList.toggle(
            'compact-mode',
            shouldCompact
        );

        window.localStorage.setItem(
            'builderCompactMode',
            shouldCompact ? '1' : '0'
        );

        updateCompactButton(
            shouldCompact
        );
    }

    function toggleWorkspace(
        workspaceId,
        button
    ) {
        const wrapper =
            document.getElementById(
                workspaceId + '_wrapper'
            );

        if (!wrapper) {
            return;
        }

        const isCollapsed =
            wrapper.style.display === 'none';

        wrapper.style.display =
            isCollapsed ? '' : 'none';

        if (button) {
            button.textContent =
                isCollapsed ? '▼' : '▶';
        }
    }

    function toggleAllCards(
        section,
        button
    ) {
        const cards =
            document.querySelectorAll(
                `.workstation-card[data-section="${section}"]`
            );

        const shouldCollapse =
            button?.dataset.state !==
            'collapsed';

        cards.forEach(function (card) {
            const body =
                card.querySelector(
                    '.detail-body'
                );

            const arrow =
                card.querySelector(
                    '.workstation-header button.btn-light'
                );

            if (!body) {
                return;
            }

            body.style.display =
                shouldCollapse ? 'none' : '';

            if (arrow) {
                arrow.textContent =
                    shouldCollapse ? '▶' : '▼';
            }
        });

        if (!button) {
            return;
        }

        button.dataset.state =
            shouldCollapse
                ? 'collapsed'
                : 'expanded';

        button.textContent =
            shouldCollapse ? '⊞' : '⊟';
    }

    function toggleOpPool() {
        const operationPanel =
            document.getElementById(
                'opPoolPanel'
            );

        const workPanel =
            document.getElementById(
                'workAreaPanel'
            );

        const button =
            document.getElementById(
                'togglePoolBtn'
            );

        if (
            !operationPanel ||
            !workPanel
        ) {
            return;
        }

        const isCollapsed =
            operationPanel.classList.contains(
                'op-pool-collapsed'
            );

        if (isCollapsed) {
            operationPanel.className =
                'col-3';

            workPanel.className =
                'col-9';

            operationPanel.classList.remove(
                'op-pool-collapsed'
            );

            if (button) {
                button.textContent = '◀';
            }

            return;
        }

        operationPanel.className =
            'col-1 op-pool-collapsed';

        workPanel.className =
            'col-11';

        if (button) {
            button.textContent = '▶';
        }
    }

    function toggleDetail(button) {
        const card =
            button?.closest(
                '.workstation-card'
            );

        const body =
            card?.querySelector(
                '.detail-body'
            );

        if (!body) {
            return;
        }

        const isCollapsed =
            body.style.display === 'none';

        body.style.display =
            isCollapsed ? '' : 'none';

        if (button) {
            button.textContent =
                isCollapsed ? '▼' : '▶';
        }
    }

    /*
     * Legacy helper retained during refactoring.
     * Current section summaries are normally rendered by summary.js.
     */
    function renderSectionSummary(summary) {
        const container =
            document.getElementById(
                'sectionSummary'
            );

        if (
            !container ||
            !summary ||
            typeof summary !== 'object'
        ) {
            return;
        }

        let html = '';

        Object.keys(summary)
            .forEach(function (section) {
                const data =
                    summary[section] || {};

                const workstationCount =
                    Number(data.ws || 0);

                const maxIE =
                    Number(data.max_ie || 0);

                const totalIE =
                    Number(data.ie || 0);

                const balance =
                    workstationCount > 0 &&
                    maxIE > 0
                        ? (
                            totalIE /
                            (
                                maxIE *
                                workstationCount
                            )
                        ) * 100
                        : 0;

                html += `
                    <div class="col-md-6">
                        <div class="card shadow-sm">
                            <div class="card-body py-2">
                                <div class="d-flex justify-content-between">
                                    <b>${section}</b>
                                    <span>
                                        IE: ${totalIE.toFixed(2)}
                                        WS: ${workstationCount}
                                        OPS: ${Number(data.ops || 0)}
                                    </span>
                                </div>

                                <div class="progress mt-1">
                                    <div
                                        class="progress-bar"
                                        style="width:${balance.toFixed(1)}%">
                                        ${balance.toFixed(1)}%
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                `;
            });

        container.innerHTML = html;
    }

    Object.assign(
        window,
        {
            filterOperationPool,
            toggleCompactMode,
            toggleWorkspace,
            toggleAllCards,
            toggleOpPool,
            toggleDetail,
            renderSectionSummary
        }
    );

    window.BuilderApp =
        window.BuilderApp || {};

    window.BuilderApp.core = {
        filterOperationPool,
        toggleCompactMode,
        toggleWorkspace,
        toggleAllCards,
        toggleOpPool,
        toggleDetail
    };

})(window, document);
