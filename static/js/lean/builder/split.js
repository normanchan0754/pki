/*
 * EAGLENICE LEAN BUILDER
 * OP 拆分 / 合併還原
 *
 * - 只能拆分 OP 池中尚未分配的 OP
 * - 各份 IE 時間總和必須等於原本的 IE 時間
 * - 拆分出來的 OP 全部在 OP 池時，可以合併還原
 * - 操作完成後重新載入頁面，因此執行前必須先儲存
 */
(function (window, document) {
    'use strict';

    let modal = null;
    let currentCard = null;

    // ---------- 樣式：剪刀按鈕只在 OP 池顯示 ----------
    const style = document.createElement('style');
    style.textContent =
        '.op-split-btn{display:none;margin-left:4px;cursor:pointer;color:#6c757d;}' +
        '.op-split-btn:hover{color:#0d6efd;}' +
        '#operationPool .op-split-btn{display:inline-block;}';
    document.head.appendChild(style);

    // ---------- 共用 ----------
    function ensureSaved() {
        if (window.layoutDirty) {
            alert('目前有尚未儲存的修改，請先按 Save 儲存後再拆分或合併 OP。');
            return false;
        }
        return true;
    }

    async function postJson(urlKey, body) {
        const url = window.URLS && window.URLS[urlKey];
        if (!url) {
            throw new Error(`BUILDER URLS.${urlKey} is not configured.`);
        }

        const response = await fetch(url, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': window.getCookie('csrftoken')
            },
            body: JSON.stringify(body)
        });

        let data = {};
        try {
            data = await response.json();
        } catch (e) {
            throw new Error(`HTTP ${response.status}`);
        }

        if (!response.ok || !data.success) {
            throw new Error(data.message || `HTTP ${response.status}`);
        }
        return data;
    }

    // ---------- 拆分視窗 ----------
    function buildModal() {
        const el = document.createElement('div');
        el.className = 'modal fade';
        el.id = 'splitOperationModal';
        el.tabIndex = -1;
        el.innerHTML = `
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content">
                    <div class="modal-header py-2">
                        <h6 class="modal-title"><i class="bi bi-scissors"></i> 拆分 OP</h6>
                        <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                    </div>
                    <div class="modal-body">
                        <div class="mb-2 small">
                            <b id="splitOpTitle"></b><br>
                            原 IE 時間：<b id="splitOpIe"></b>
                        </div>
                        <div class="d-flex align-items-center gap-2 mb-2">
                            <label class="small mb-0">拆成</label>
                            <input id="splitPartCount" type="number" min="2" max="10" value="2"
                                   class="form-control form-control-sm" style="width:80px">
                            <span class="small">份</span>
                            <button id="splitEvenBtn" type="button"
                                    class="btn btn-sm btn-outline-secondary">平均分配</button>
                        </div>
                        <div id="splitPartList"></div>
                        <div class="small mt-2">
                            合計：<b id="splitSum"></b> / <span id="splitTarget"></span>
                            <span id="splitSumHint" class="ms-2"></span>
                        </div>
                    </div>
                    <div class="modal-footer py-2">
                        <button type="button" class="btn btn-sm btn-secondary" data-bs-dismiss="modal">取消</button>
                        <button id="splitConfirmBtn" type="button" class="btn btn-sm btn-primary">確認拆分</button>
                    </div>
                </div>
            </div>`;
        document.body.appendChild(el);

        el.querySelector('#splitPartCount').addEventListener('change', renderEvenParts);
        el.querySelector('#splitEvenBtn').addEventListener('click', renderEvenParts);
        el.querySelector('#splitPartList').addEventListener('input', updateSum);
        el.querySelector('#splitConfirmBtn').addEventListener('click', confirmSplit);

        return new window.bootstrap.Modal(el);
    }

    function originalIe() {
        return parseInt(currentCard.dataset.ie, 10) || 0;
    }

    // 平均分配，餘數放在最後一份
    function renderEvenParts() {
        const input = document.getElementById('splitPartCount');
        let count = parseInt(input.value, 10) || 2;
        count = Math.min(Math.max(count, 2), 10);
        input.value = count;

        const total = originalIe();
        const base = Math.floor(total / count);
        const list = document.getElementById('splitPartList');
        list.innerHTML = '';

        for (let i = 1; i <= count; i++) {
            const value = i === count ? total - base * (count - 1) : base;
            list.insertAdjacentHTML('beforeend', `
                <div class="input-group input-group-sm mb-1">
                    <span class="input-group-text" style="width:110px">
                        ${currentCard.dataset.code}-${i}
                    </span>
                    <input type="number" min="1" step="1" value="${value}"
                           class="form-control split-part-ie">
                </div>`);
        }
        updateSum();
    }

    function readParts() {
        return Array.from(document.querySelectorAll('#splitPartList .split-part-ie'))
            .map(function (el) { return parseInt(el.value, 10); });
    }

    function updateSum() {
        const parts = readParts();
        const sum = parts.reduce(function (a, b) { return a + (b || 0); }, 0);
        const target = originalIe();
        const valid = sum === target && parts.every(function (p) { return p > 0; });

        document.getElementById('splitSum').textContent = sum;
        document.getElementById('splitTarget').textContent = target;
        const hint = document.getElementById('splitSumHint');
        hint.textContent = valid ? '✓' : '總和必須等於原 IE 時間，且每份大於 0';
        hint.className = 'ms-2 ' + (valid ? 'text-success' : 'text-danger');
        document.getElementById('splitConfirmBtn').disabled = !valid;
    }

    function openSplitOperation(card) {
        if (!ensureSaved()) {
            return;
        }
        currentCard = card;

        if (originalIe() < 2) {
            alert('IE 時間小於 2，無法拆分。');
            return;
        }

        modal = modal || buildModal();
        document.getElementById('splitOpTitle').textContent =
            `${card.dataset.code}  ${card.dataset.name}`;
        document.getElementById('splitOpIe').textContent = originalIe();
        document.getElementById('splitPartCount').value = 2;
        renderEvenParts();
        modal.show();
    }

    async function confirmSplit() {
        const btn = document.getElementById('splitConfirmBtn');
        btn.disabled = true;

        try {
            await postJson('splitOperation', {
                operation_id: currentCard.dataset.id,
                parts: readParts()
            });
            modal.hide();
            window.location.reload();
        } catch (error) {
            alert('拆分失敗：' + error.message);
            btn.disabled = false;
        }
    }

    // ---------- 合併還原 ----------
    async function mergeSplitOperation(card) {
        if (!ensureSaved()) {
            return;
        }
        if (!window.confirm(
            `確認合併還原「${card.dataset.code}」所屬的拆分 OP？\n` +
            '所有拆分出來的 OP 會被刪除，恢復成原本的一個 OP。\n' +
            '（拆分出來的 OP 必須全部在 OP 池中）'
        )) {
            return;
        }

        try {
            await postJson('mergeOperation', {
                operation_id: card.dataset.id
            });
            window.location.reload();
        } catch (error) {
            alert('合併失敗：' + error.message);
        }
    }

    // ---------- 事件：OP 池中的剪刀 / 合併按鈕 ----------
    document.addEventListener('click', function (event) {
        const btn = event.target.closest('#operationPool .op-split-btn');
        if (!btn) {
            return;
        }
        event.preventDefault();
        event.stopPropagation();

        const card = btn.closest('.operation-card');
        if (!card) {
            return;
        }

        // 透過 window 呼叫，Released 時會被 readonly.js 攔截
        if (card.dataset.parentId) {
            window.mergeSplitOperation(card);
        } else {
            window.openSplitOperation(card);
        }
    }, true);

    Object.assign(window, {
        openSplitOperation,
        mergeSplitOperation
    });

})(window, document);
