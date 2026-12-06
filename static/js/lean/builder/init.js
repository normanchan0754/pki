/*
 * EAGLENICE LEAN BUILDER
 * Page initialization and top-level event binding.
 *
 * Load this file after the current BUILDER business-functions script.
 */
(function (window, document) {
    'use strict';

    function requireFunction(functionName) {
        if (typeof window[functionName] !== 'function') {
            throw new Error(
                'BUILDER initialization failed: ' +
                functionName +
                '() is not available.'
            );
        }
    }

    function bindOperationSearch() {
        const searchInput =
            document.getElementById('opSearch');

        if (!searchInput) {
            console.warn(
                'BUILDER: #opSearch was not found.'
            );
            return;
        }

        searchInput.addEventListener(
            'input',
            window.filterOperationPool
        );
    }

    function bindRelationshipsSearch() {
        document.addEventListener(
            'input',
            function (event) {
                if (
                    event.target.id !==
                    'relationshipsProcessSearch'
                ) {
                    return;
                }

                window.renderRelationshipsProcessList(
                    event.target.value
                );
            }
        );
    }

    function createOperationPoolSortable() {
        const operationPool =
            document.getElementById('operationPool');

        if (!operationPool) {
            console.warn(
                'BUILDER: #operationPool was not found.'
            );
            return null;
        }

        return new window.Sortable(
            operationPool,
            {
                group: 'shared',
                animation: 150
            }
        );
    }

    function createWorkspaceSortable(
        workspaceId,
        sectionName
    ) {
        const workspace =
            document.getElementById(workspaceId);

        if (!workspace) {
            console.warn(
                'BUILDER: #' +
                workspaceId +
                ' was not found.'
            );
            return null;
        }

        return new window.Sortable(
            workspace,
            {
                group: {
                    name: sectionName,
                    pull: true,
                    put: ['shared']
                },

                animation: 150,
                draggable: '.workstation-card',
                handle: '.station-drag',

                onAdd: function (event) {
                    if (
                        event.item.classList.contains(
                            'operation-card'
                        )
                    ) {
                        window.createWorkstation(
                            event
                        );
                    }
                },

                onEnd: function (event) {
                    if (
                        !event.item.classList.contains(
                            'workstation-card'
                        )
                    ) {
                        return;
                    }

                    window.updateStationSort();
                    window.markDirty();
                }
            }
        );
    }

    function restoreCompactMode() {
        if (
            window.localStorage.getItem(
                'builderCompactMode'
            ) !== '1'
        ) {
            return;
        }

        /*
         * The current toggle function both changes the body class
         * and updates the Compact button, so call it once here.
         */
        window.toggleCompactMode();
    }

    function initializeBuilder() {
        requireFunction('filterOperationPool');
        requireFunction('restoreLayout');
        requireFunction('updateActionButtons');
        requireFunction('renderRelationshipsProcessList');
        requireFunction('createWorkstation');
        requireFunction('updateStationSort');
        requireFunction('markDirty');
        requireFunction('toggleCompactMode');

        if (typeof window.Sortable !== 'function') {
            throw new Error(
                'BUILDER initialization failed: ' +
                'SortableJS is not loaded.'
            );
        }

        bindOperationSearch();
        bindRelationshipsSearch();

        createOperationPoolSortable();

        createWorkspaceSortable(
            'workspace_sewing',
            'CHINH'
        );

        createWorkspaceSortable(
            'workspace_finishing',
            'PHU'
        );

        /*
         * Restore saved workstations only after all base
         * event handlers and Sortable containers are ready.
         */
        window.restoreLayout();

        window.updateActionButtons();
        restoreCompactMode();

        window.BuilderApp =
            window.BuilderApp || {};

        window.BuilderApp.initialized = true;

        console.log(
            'BUILDER initialized'
        );
    }

    if (
        document.readyState === 'loading'
    ) {
        document.addEventListener(
            'DOMContentLoaded',
            initializeBuilder,
            {once: true}
        );
    } else {
        initializeBuilder();
    }

})(window, document);
