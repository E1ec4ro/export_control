(function (root) {
    'use strict';

    let boot = {};
    if (typeof document !== 'undefined') {
        const el = document.getElementById('ec-boot-config');
        if (el && el.textContent) {
            try {
                boot = JSON.parse(el.textContent);
            } catch (_) {
                boot = {};
            }
        }
    }

    const email = boot.currentUserEmail || '';
    const defaults = boot.analysisDefaults || {};

    root.ECState = {
        currentUserEmail: email,
        currentUserFio: boot.currentUserFio || '',
        isAdmin: Boolean(boot.isAdmin),
        serverCommissionProfiles: boot.commissionProfiles || {},
        expertProfileKey: 'ec-expert-profiles:' + email,
        activeCommissionKey: 'ec-active-commission:' + email,
        currentSettings: { ollama_models: [], ...defaults },
        settingsSnapshot: null,
        allPrompts: {},
        editingPromptKey: null,
        currentResult: null,
        preManualKeywords: [],
        histCache: [],
        histActiveId: null,
        histRestoring: false,
        journalData: [],
        normativeDocs: [],
        activeEditingDocId: null,
        parsedAuthorCert: null,
        parsedAuthorCertStr: '',
        parsedMgtuAuthors: null,
        parsedNonMgtuAuthors: null,
        parsedAffiliation: '',
        parsedTitle: '',
        parsedPageCount: null,
        parsedPubDetails: null
    };
})(typeof window !== 'undefined' ? window : globalThis);

