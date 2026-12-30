(function (root) {
    'use strict';

    function esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function dl(blob, name) {
        const a = document.createElement('a');
        a.style.display = 'none';
        a.href = URL.createObjectURL(blob);
        a.download = name;
        document.body.appendChild(a);
        a.click();
        setTimeout(() => {
            try { document.body.removeChild(a); } catch (_) {}
            try { URL.revokeObjectURL(a.href); } catch (_) {}
        }, 250);
    }

    function histFmtDate(ts) {
        const d = new Date(ts);
        const pad = n => String(n).padStart(2, '0');
        return `${pad(d.getDate())}.${pad(d.getMonth() + 1)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
    }

    function formatJournalDate(item) {
        if (!item) return '—';
        if (item.date_iso) {
            const d = new Date(item.date_iso);
            if (!isNaN(d.getTime())) {
                const pad = n => String(n).padStart(2, '0');
                return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
            }
        }
        if (item.created_at && typeof item.created_at === 'string') {
            const val = item.created_at.trim();
            if (!val || val === 'Invalid Date') return '—';
            if (/^\d{2}\.\d{2}\.\d{4}/.test(val)) return val;
            const d = new Date(val.replace(' ', 'T'));
            if (!isNaN(d.getTime())) {
                const pad = n => String(n).padStart(2, '0');
                return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
            }
            return val;
        }
        return '—';
    }

    function getJournalTimestamp(item) {
        if (!item) return 0;
        if (item.date_iso) {
            const t = new Date(item.date_iso).getTime();
            if (!isNaN(t)) return t;
        }
        if (item.created_at) {
            const m = String(item.created_at).match(/^(\d{2})\.(\d{2})\.(\d{4})(?:\s+(\d{2}):(\d{2}))?/);
            if (m) {
                return new Date(Number(m[3]), Number(m[2]) - 1, Number(m[1]), Number(m[4] || 0), Number(m[5] || 0)).getTime();
            }
            const t = new Date(String(item.created_at).replace(' ', 'T')).getTime();
            if (!isNaN(t)) return t;
        }
        return 0;
    }

    root.esc = esc;
    root.dl = dl;
    root.histFmtDate = histFmtDate;
    root.formatJournalDate = formatJournalDate;
    root.getJournalTimestamp = getJournalTimestamp;
})(typeof window !== 'undefined' ? window : globalThis);

