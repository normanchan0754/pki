/**
 * ScanPageManager - 負責處理所有 KC 頁面的交互邏輯
 */
const ScanPageManager = {
    init: function(config) {
        this.cfg = config;
        this.$table = $('#table');
        this.$remoteTable = $('#remoteFileTable');
        this.selections = [];
        this.remoteSelections = [];

        this.initMainTable();
        this.bindEvents();
        this.initQrOptions();
    },

    bindEvents: function() {
        // 使用箭頭函數 () => 確保內部 this 依舊指向 ScanPageManager

        // 1. 已列印篩選
        $('#id_showprinted_boolean').on('change', () => {
            $('#id_showprinted_boolean').closest('form').submit();
        });

        // 2. 本地 CSV 匯入
        $('#importfile').on('click', () => this.handleLocalImport());

        // 3. 打印 (Excel)
        $('#sendbackend').on('click', () => this.handlePrintXls());

        // 4. 遠端匯入 Modal 邏輯
        $('#remoteimport').on('click', () => {
            const today = new Date().toISOString().split('T')[0];
            $('#remoteDate').val(today);
            this.$remoteTable.bootstrapTable('removeAll');
            $('#remoteImportModal').modal('show');
        });

        // 修正點：使用箭頭函數解決 "this.queryRemoteFiles is not a function"
        $('#remoteQuery').on('click', () => this.queryRemoteFiles());

        $('#remoteConfirm').on('click', () => {
            if (this.remoteSelections.length === 0) return alert('請選擇檔案');
            $('#remoteImportModal').modal('hide');
        });

        $('#remoteImportModal').on('hidden.bs.modal', () => {
            if (this.remoteSelections.length > 0) {
                this.startStreamImport();
            }
        });

        // 修正點：使用箭頭函數解決 "this.generateQrPdf is not a function"
        $('#confirmQrPdf').on('click', () => this.generateQrPdf());
    },

    // --- 補齊缺失的功能方法 ---

    // 遠端檔案查詢
    queryRemoteFiles: function() {
        const selDate = $('#remoteDate').val();
        if (!selDate) return alert('請選擇日期');

        const $btn = $('#remoteQuery');
        $btn.prop('disabled', true).html('<i class="fa fa-spinner fa-spin"></i> 查詢中...');

        $.ajax({
            url: this.cfg.urls.remoteList,
            type: 'GET',
            data: { remote_date: selDate, process: 'KC', FUN: 'list' },
            success: (response) => {
                if (response.success && Array.isArray(response.files)) {
                    this.$remoteTable.bootstrapTable('load', response.files);
                } else {
                    alert('查詢失敗：' + (response.error || '格式錯誤'));
                }
            },
            error: () => alert('網路請求失敗'),
            complete: () => $btn.prop('disabled', false).html('<i class="fa fa-search"></i> 查詢')
        });
    },

    // 產生 QR PDF
    generateQrPdf: function() {
        const options = $('.qr-option:checked').map((_, el) => $(el).val()).get();
        if (options.length === 0) return alert('請至少選擇一個部門');

        const postData = {
            options: options,
            barcodeDept: this.cfg.barcodeDept,
            process: this.cfg.process,
            show_printed: $('#id_showprinted_boolean').prop('checked')
        };

        $.ajax({
            url: this.cfg.urls.generatePdf,
            type: 'POST',
            data: JSON.stringify(postData),
            contentType: 'application/json',
            headers: { "X-CSRFToken": this.cfg.csrfToken },
            success: (data) => {
                $('#output').html(data);
                $('#qrPdfModal').modal('hide');
            },
            error: () => alert('產生 PDF 失敗')
        });
    },

    // 打印 Excel
    handlePrintXls: function() {
        const selectedData = this.$table.bootstrapTable('getSelections');
        const ids = $.map(selectedData, row => row.id);

        $.ajax({
            url: this.cfg.urls.printXls,
            type: 'POST',
            data: JSON.stringify(ids),
            contentType: 'application/json',
            headers: { "X-CSRFToken": this.cfg.csrfToken },
            xhrFields: { responseType: 'blob' },
            success: (response) => {
                const url = window.URL.createObjectURL(new Blob([response]));
                const a = document.createElement('a');
                a.href = url;
                a.download = 'pki_scan.xlsx';
                a.click();
                this.$table.bootstrapTable('refresh');
            }
        });
    },

    initMainTable: function() {
        this.$table.bootstrapTable({
            url: this.cfg.urls.tableData,
            columns: [[
                { field: 'state', checkbox: true },
                { title: 'FILE NO', field: 'orderno_text', sortable: true },
                { title: 'PC NO', field: 'jobno_text', sortable: true },
                { field: 'barcodeDept', title: 'DEPT', align: 'center' },
                { field: 'style_text', title: 'STYLE' },
                { title: 'ID', field: 'id' },
                { title: 'Created', field: 'created_at', formatter: (v) => v ? new Date(v).toLocaleDateString() : '-' }
            ]]
        });

        this.$table.on('check.bs.table uncheck.bs.table check-all.bs.table uncheck-all.bs.table', () => {
            this.updateToolbar();
        });

        this.$remoteTable.on('check.bs.table uncheck.bs.table check-all.bs.table uncheck-all.bs.table', () => {
            this.remoteSelections = this.$remoteTable.bootstrapTable('getSelections').map(r => r.filename);
            $('#remoteConfirm').prop('disabled', this.remoteSelections.length === 0);
        });
    },

    updateToolbar: function() {
        const sel = this.$table.bootstrapTable('getSelections');
        const isChecked = $('#id_showprinted_boolean').prop('checked');
        $('#sendbackend').prop('disabled', isChecked || !sel.length);
    },

    handleLocalImport: function() {
        const input = $('<input type="file" accept=".csv" style="display:none">').appendTo('body');
        input.on('change', (e) => {
            const file = e.target.files[0];
            const formData = new FormData();
            formData.append('csv_file', file);
            formData.append('barcodeDept', this.cfg.barcodeDept);

            $.ajax({
                url: this.cfg.urls.fileImport,
                type: 'POST',
                data: formData,
                processData: false, contentType: false,
                headers: { "X-CSRFToken": this.cfg.csrfToken },
                success: (res) => {
                    alert(res.message);
                    this.$table.bootstrapTable('refresh');
                }
            });
        });
        input.click().remove();
    },

    startStreamImport: function() {
        const $status = $('#remoteImportStatus');
        $status.html('<div class="text-success"><i class="fa fa-spin fa-spinner"></i> 正在匯入...</div><div id="importLog" class="bg-light p-2 mt-2" style="max-height:200px; overflow-y:auto"></div>');

        const formData = new FormData();
        this.remoteSelections.forEach(f => formData.append('remote_file', f));
        formData.append('barcodeDept', this.cfg.barcodeDept);

        fetch(this.cfg.urls.remoteStream, {
            method: 'POST',
            body: formData,
            headers: { "X-CSRFToken": this.cfg.csrfToken }
        }).then(async (response) => {
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                const lines = decoder.decode(value).split('\n');
                lines.forEach(line => {
                    if (!line.trim()) return;
                    try {
                        const data = JSON.parse(line);
                        $('#importLog').append(`<div>${data.status || data.message}</div>`);
                    } catch(e) {}
                });
            }
            this.$table.bootstrapTable('refresh');
            this.remoteSelections = [];
        });
    },

    initQrOptions: function() {
        const $qrAll = $('#qrAll');
        const $others = $('.qr-option:not(#qrAll)');
        $qrAll.on('change', function() { $others.prop('checked', $(this).is(':checked')); });
        $others.on('change', function() { $qrAll.prop('checked', $others.filter(':checked').length === $others.length); });
    }
};