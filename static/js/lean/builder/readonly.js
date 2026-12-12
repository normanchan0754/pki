/*
 * EAGLENICE LEAN BUILDER
 * Released Layout 唯讀模式。
 *
 * 必須在 config.js 之後、core.js 之前載入：
 * 1. 立即包裝 SortableJS，讓所有拖拉容器都建立為 disabled。
 * 2. 頁面載入後攔截所有會修改 Layout 的全域函式。
 * 後端也有相同的檢查（released_layout_response），前端只是提供即時提示。
 */
(function (window, document) {
    'use strict';

    if (!window.LAYOUT_READONLY) {
        return;
    }

    const READONLY_MESSAGE =
        '此 Layout 已 Release，禁止修改。\n' +
        '如需修改，請先按 Draft 按鈕返回草稿狀態。';

    /*
     * 1. 所有 Sortable 實例一律 disabled（包含之後動態建立的工作站）。
     */
    if (typeof window.Sortable === 'function') {
        const OriginalSortable = window.Sortable;

        function ReadonlySortable(element, options) {
            return new OriginalSortable(
                element,
                Object.assign({}, options, { disabled: true })
            );
        }

        Object.assign(ReadonlySortable, OriginalSortable);
        ReadonlySortable.prototype = OriginalSortable.prototype;
        ReadonlySortable.create = function (element, options) {
            return new ReadonlySortable(element, options);
        };

        window.Sortable = ReadonlySortable;
    }

    /*
     * 2. 會修改資料的函式改為只顯示提示。
     */
    const BLOCKED_FUNCTIONS = [
        'saveLayout',
        'showSaveAsModal',
        'saveAsLayout',
        'releaseLayout',
        'createWorkstation',
        'saveGroupName',
        'openSplitOperation',
        'mergeSplitOperation',
        'showMachinePicker',
        'applySelectedMachine',
        'selectMachineModel',
        'saveRelationshipsToDatabase',
        'clearRelationshipsCanvas',
        'cleanInvalidRelationshipsNodes'
    ];

    function blockEdits() {
        BLOCKED_FUNCTIONS.forEach(function (name) {
            if (typeof window[name] === 'function') {
                window[name] = function () {
                    alert(READONLY_MESSAGE);
                };
            }
        });

        // markDirty 靜默忽略，避免 Save 按鈕被啟用
        window.markDirty = function () {};

        document.body.classList.add('layout-readonly');

        lockEditFields(document);
        observeNewFields();
    }

    /*
     * 2b. 輸入框唯讀。
     * 搜尋／篩選用的欄位只影響畫面顯示，不修改資料，所以保留可用。
     */
    const ALLOWED_FIELD_IDS = [
        'opSearch',
        'machineSearch',
        'relationshipsProcessSearch',
        'relationshipsShowAdded'
    ];

    const FIELD_SELECTOR =
        'input, select, textarea, [contenteditable="true"]';

    function lockField(field) {
        if (
            ALLOWED_FIELD_IDS.includes(field.id) ||
            field.dataset.readonlyLocked === '1'
        ) {
            return;
        }

        const type = (field.type || '').toLowerCase();

        if (field.isContentEditable) {
            field.setAttribute('contenteditable', 'false');
        } else if (
            field.tagName === 'SELECT' ||
            ['checkbox', 'radio', 'file', 'range', 'color'].includes(type)
        ) {
            field.disabled = true;
        } else {
            field.readOnly = true;
        }

        field.dataset.readonlyLocked = '1';
        field.title = '此 Layout 已 Release，禁止修改';
    }

    function lockEditFields(root) {
        if (root.matches && root.matches(FIELD_SELECTOR)) {
            lockField(root);
        }

        if (root.querySelectorAll) {
            root.querySelectorAll(FIELD_SELECTOR).forEach(lockField);
        }
    }

    // 工作站卡片等是動態產生的，新增到畫面時也要鎖定
    function observeNewFields() {
        new MutationObserver(function (mutations) {
            mutations.forEach(function (mutation) {
                mutation.addedNodes.forEach(function (node) {
                    if (node.nodeType === 1) {
                        lockEditFields(node);
                    }
                });
            });
        }).observe(document.body, { childList: true, subtree: true });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', blockEdits);
    } else {
        blockEdits();
    }

    /*
     * 3. 視覺提示：隱藏拖拉把手、游標改為一般箭頭。
     */
    const style = document.createElement('style');
    style.textContent =
        'body.layout-readonly .station-drag{display:none!important;}' +
        'body.layout-readonly .op-split-btn{display:none!important;}' +
        'body.layout-readonly .operation-card,' +
        'body.layout-readonly .workstation-card{cursor:default!important;}' +
        'body.layout-readonly [data-readonly-locked="1"]{' +
        'background-color:#e9ecef!important;cursor:not-allowed!important;}';
    document.head.appendChild(style);

})(window, document);
