/*
 * EAGLENICE LEAN BUILDER
 * Global configuration and shared runtime state.
 *
 * IMPORTANT:
 * The Django template must define window.BUILDER_BOOTSTRAP
 * before this file is loaded.
 */
(function (window, document) {
    'use strict';

    const bootstrapData = window.BUILDER_BOOTSTRAP;

    if (!bootstrapData) {
        throw new Error(
            'BUILDER_BOOTSTRAP is not defined. ' +
            'Load the Django bootstrap block before config.js.'
        );
    }

    /*
     * Keep the original global variable names for compatibility
     * with the current BUILDER business functions.
     */
    window.URLS = Object.freeze({
        createWorkstation:
            String(bootstrapData.urls?.createWorkstation || ''),

        releaseLayout:
            String(bootstrapData.urls?.releaseLayout || ''),

        saveLayout:
            String(bootstrapData.urls?.saveLayout || ''),

        saveAsLayout:
            String(bootstrapData.urls?.saveAsLayout || ''),

        exportBalanceExcel:
            String(bootstrapData.urls?.exportBalanceExcel || ''),

        saveRelationships:
            String(bootstrapData.urls?.saveRelationships || ''),

        loadRelationships:
            String(bootstrapData.urls?.loadRelationships || ''),

        relationshipsProcessList:
            String(bootstrapData.urls?.relationshipsProcessList || ''),

        layoutList:
            String(bootstrapData.urls?.layoutList || ''),

        draftLayout:
            String(bootstrapData.urls?.draftLayout || ''),

        splitOperation:
            String(bootstrapData.urls?.splitOperation || ''),

        mergeOperation:
            String(bootstrapData.urls?.mergeOperation || '')
    });

    /*
     * Released 的 Layout 為唯讀，由 readonly.js 統一攔截所有修改操作。
     */
    window.LAYOUT_STATUS =
        String(bootstrapData.layoutStatus || 'Draft');

    window.LAYOUT_READONLY =
        window.LAYOUT_STATUS === 'Released';

    window.CURRENT_LAYOUT_ID =
        Number(bootstrapData.layoutId || 0);

    /*
     * SAVED_GROUPS is the authoritative saved workstation source.
     */
    window.SAVED_GROUPS =
        Array.isArray(bootstrapData.savedGroups)
            ? bootstrapData.savedGroups
            : [];

    window.MACHINE_MODELS =
        Array.isArray(bootstrapData.machineModels)
            ? bootstrapData.machineModels
            : [];

    /*
     * Shared mutable runtime state.
     * These names intentionally remain global during the first
     * refactoring stage so existing functions continue to work.
     */
    window.layoutDirty = false;
    window.currentMachineOp = null;
    window.selectedMachineModel = null;
    window.relationshipsProcessPreviewData = [];

    window.onbeforeunload = function () {
        if (window.layoutDirty) {
            return '● Unsaved';
        }

        return undefined;
    };

    /*
     * Namespace prepared for the following refactoring stages.
     * Existing code does not need to use it yet.
     */
    window.BuilderApp = window.BuilderApp || {};

    window.BuilderApp.config = {
        urls: window.URLS,
        layoutId: window.CURRENT_LAYOUT_ID
    };

    window.BuilderApp.data = {
        savedGroups: window.SAVED_GROUPS,
        machineModels: window.MACHINE_MODELS
    };

    window.BuilderApp.state = {
        get dirty() {
            return window.layoutDirty;
        },

        set dirty(value) {
            window.layoutDirty = Boolean(value);
        },

        get currentMachineOp() {
            return window.currentMachineOp;
        },

        set currentMachineOp(value) {
            window.currentMachineOp = value;
        },

        get selectedMachineModel() {
            return window.selectedMachineModel;
        },

        set selectedMachineModel(value) {
            window.selectedMachineModel = value;
        }
    };

})(window, document);
