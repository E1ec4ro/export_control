(function (root) {
    'use strict';

    function getFstecRiskBadge(riskLevel, hasFstecItems) {
        if (!hasFstecItems) {
            return { color: '#64748b', label: 'ФСТЭК НЕ ПРИМЕНЯЛСЯ' };
        }

        const risk = String(riskLevel || '').trim().toLocaleLowerCase('ru');
        if (risk.includes('высок')) {
            return { color: '#d32f2f', label: 'ВЫСОКИЙ РИСК' };
        }
        if (risk.includes('средн')) {
            return { color: '#FF9800', label: 'СРЕДНИЙ РИСК' };
        }
        if (risk.includes('низк')) {
            return { color: '#4CAF50', label: 'НИЗКИЙ РИСК' };
        }
        return { color: '#64748b', label: 'РИСК НЕ ОЦЕНЁН' };
    }

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = getFstecRiskBadge;
    } else {
        root.getFstecRiskBadge = getFstecRiskBadge;
    }
})(typeof window !== 'undefined' ? window : globalThis);
