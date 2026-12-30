(function (root) {
    'use strict';

    async function loadJournalData() {
        const tbody = document.getElementById('journal-table-body');
        if (tbody) {
            tbody.innerHTML = '<tr><td colspan="6" style="padding:24px; text-align:center; color:#94a3b8;">Загрузка данных...</td></tr>';
        }
        try {
            const res = await fetch('/api/journal');
            if (!res.ok) throw new Error('HTTP ' + res.status);
            const data = await res.json();
            root.ECState.journalData = Array.isArray(data) ? data : (data.entries || []);
            renderJournalTable();
        } catch (e) {
            if (tbody) {
                tbody.innerHTML = `<tr><td colspan="6" style="padding:24px; text-align:center; color:#ef4444;">Ошибка загрузки журнала: ${root.esc(e.message)}</td></tr>`;
            }
        }
    }

    function renderJournalTable() {
        const tbody = document.getElementById('journal-table-body');
        if (!tbody) return;
        const allItems = root.ECState.journalData || [];
        const searchVal = (document.getElementById('journal-search')?.value || '').toLowerCase().trim();
        const sortVal = document.getElementById('journal-sort')?.value || 'desc';

        let list = [...allItems];
        if (searchVal) {
            list = list.filter(item =>
                (item.title || '').toLowerCase().includes(searchVal) ||
                (item.authors || '').toLowerCase().includes(searchVal) ||
                (item.analyzed_by || '').toLowerCase().includes(searchVal) ||
                (item.filename || item.original_filename || '').toLowerCase().includes(searchVal)
            );
        }

        list.sort((a, b) => {
            const da = root.getJournalTimestamp(a);
            const db = root.getJournalTimestamp(b);
            return sortVal === 'asc' ? (da - db) : (db - da);
        });

        const countEl = document.getElementById('journal-count');
        if (countEl) countEl.textContent = `Показано записей: ${list.length} (из ${allItems.length})`;

        if (list.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" style="padding:24px; text-align:center; color:#94a3b8;">Записи не найдены</td></tr>';
            return;
        }

        tbody.innerHTML = list.map(item => {
            const dt = root.formatJournalDate(item);
            const authors = item.authors ? root.esc(item.authors) : '<span style="color:#94a3b8; font-style:italic;">Не указаны</span>';
            const operator = item.analyzed_by ? root.esc(item.analyzed_by) : '<span style="color:#94a3b8;">—</span>';
            const fileDisplayName = item.filename || item.original_filename || 'файл';
            const dlBtn = item.has_file
                ? `<a href="/api/journal/${item.id}/download_article" class="btn-sm" style="background:#e0f2fe; color:#0284c7; border:1px solid #bae6fd; padding:5px 10px; border-radius:6px; text-decoration:none; display:inline-flex; align-items:center; gap:4px; font-weight:600;" title="Скачать ${root.esc(fileDisplayName)}">Скачать</a>`
                : '<span style="color:#cbd5e1; font-size:0.85em;">—</span>';

            return `
                <tr style="border-bottom:1px solid #f1f5f9;">
                    <td style="padding:10px 12px; color:#64748b; font-size:0.85em; white-space:nowrap;">${root.esc(dt)}</td>
                    <td style="padding:10px 12px; font-weight:600; color:#1e293b;">${root.esc(item.title)}</td>
                    <td style="padding:10px 12px; color:#334155;">${authors}</td>
                    <td style="padding:10px 12px; color:#0f766e; font-weight:500;">${operator}</td>
                    <td style="padding:10px 12px; text-align:center;">${dlBtn}</td>
                    <td style="padding:10px 12px; text-align:center;">
                        <div style="display:inline-flex; gap:6px;">
                            <button type="button" data-action="open-entry" data-entry-id="${item.id}" class="btn-sm" style="background:#f8fafc; border:1px solid #cbd5e1; padding:5px 10px; border-radius:6px; cursor:pointer;" title="Открыть результаты">Просмотр</button>
                            <button type="button" data-action="delete-entry" data-entry-id="${item.id}" class="btn-sm" style="background:#fef2f2; color:#dc2626; border:1px solid #fecaca; padding:5px 8px; border-radius:6px; cursor:pointer;" title="Удалить запись">✕</button>
                        </div>
                    </td>
                </tr>
            `;
        }).join('');
    }

    async function histOpen(entry) {
        root.ECState.histActiveId = entry.id;
        document.querySelectorAll('.hist-card').forEach(c => c.classList.remove('hist-card-active'));
        const activeCard = document.querySelector(`.hist-card[data-id="${entry.id}"]`);
        if (activeCard) activeCard.classList.add('hist-card-active');

        const resultSection = document.getElementById('result-section');
        const statusText = document.getElementById('status-text');
        const errorMsg = document.getElementById('error-msg');
        if (errorMsg) errorMsg.textContent = '';
        if (resultSection) resultSection.style.display = 'block';
        if (statusText) statusText.textContent = 'Загрузка из истории…';
        resultSection?.scrollIntoView({ behavior: 'smooth', block: 'start' });

        try {
            const r = await root.csrfFetch(`/history/${entry.id}`);
            if (!r.ok) {
                if (statusText) statusText.textContent = '';
                if (errorMsg) errorMsg.textContent = 'Нет сохранённых данных для этой записи — повторите анализ статьи.';
                return;
            }
            const contentType = r.headers.get('content-type') || '';
            if (!contentType.includes('application/json')) {
                if (statusText) statusText.textContent = '';
                if (errorMsg) errorMsg.textContent = 'Сессия устарела. Обновите страницу и войдите в сервис снова.';
                return;
            }
            const data = await r.json();
            root.ECState.currentResult = data;
            root.ECState.histRestoring = true;
            root.ECJobs.displayResult(data);
            root.ECState.histRestoring = false;
            if (statusText) statusText.textContent = '';
            resultSection?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        } catch (e) {
            if (statusText) statusText.textContent = '';
            if (errorMsg) errorMsg.textContent = 'Ошибка загрузки: ' + e.message;
        }
    }

    async function loadHistEntry(id) {
        if (!id) return;
        if (root.ECMain && typeof root.ECMain.switchMainTab === 'function') {
            root.ECMain.switchMainTab('analysis');
        }
        await histOpen({ id: Number(id) });
    }

    function histRender(arr) {
        if (arr) root.ECState.histCache = arr;
        const cache = root.ECState.histCache || [];
        const list = document.getElementById('hist-list');
        const empty = document.getElementById('hist-empty');
        const cntEl = document.getElementById('hist-count');
        const q = (document.getElementById('hist-search')?.value || '').toLowerCase().trim();
        if (!list) return;

        [...list.querySelectorAll('.hist-card')].forEach(c => c.remove());

        const visible = q
            ? cache.filter(e =>
                (e.title || '').toLowerCase().includes(q) ||
                (e.authors || '').toLowerCase().includes(q))
            : cache;

        if (cntEl) cntEl.textContent = String(cache.length);

        if (!visible.length) {
            if (empty) empty.style.display = '';
            return;
        }
        if (empty) empty.style.display = 'none';

        visible.forEach(entry => {
            const card = document.createElement('div');
            card.className = 'hist-card';
            card.dataset.id = String(entry.id);
            if (entry.id === root.ECState.histActiveId) card.classList.add('hist-card-active');

            const authorsHtml = entry.authors
                ? `<div class="hist-card-authors">${root.esc(entry.authors)}</div>`
                : '<div class="hist-card-authors-empty">авторы не определены</div>';

            card.innerHTML = `
                <button type="button" class="hist-del" data-action="delete-hist" data-entry-id="${entry.id}" title="Удалить из истории">✕</button>
                <div class="hist-card-title">${root.esc(entry.title)}</div>
                ${authorsHtml}
                <div class="hist-card-date">${root.histFmtDate(entry.ts)}</div>
            `;
            list.appendChild(card);
        });
    }

    async function histLoad() {
        try {
            const r = await root.csrfFetch('/history');
            if (!r.ok) return;
            histRender(await r.json());
        } catch (_) {}
    }

    async function histDelete(id) {
        root.ECState.histCache = (root.ECState.histCache || []).filter(e => Number(e.id) !== Number(id));
        histRender();
        try {
            await root.csrfFetch(`/api/journal/${id}`, { method: 'DELETE' });
            await loadJournalData();
        } catch (_) {
            histLoad();
        }
    }

    function toggleHistory() {
        const sidebar = document.getElementById('hist-sidebar');
        const toggle = document.getElementById('history-toggle');
        if (!sidebar || !toggle) return;
        const isOpen = sidebar.classList.toggle('hist-mobile-open');
        toggle.setAttribute('aria-expanded', String(isOpen));
        toggle.textContent = isOpen ? 'Закрыть историю' : 'История';
    }

    function histReposition() {
        const sidebar = document.getElementById('hist-sidebar');
        const toggle = document.getElementById('history-toggle');
        if (!sidebar) return;
        if (window.innerWidth > 1100) {
            sidebar.classList.remove('hist-mobile-open');
            sidebar.style.left = '';
            if (toggle) {
                toggle.style.display = '';
                toggle.setAttribute('aria-expanded', 'false');
                toggle.textContent = 'История';
            }
        }
    }

    function initJournal() {
        document.getElementById('journal-search')?.addEventListener('input', renderJournalTable);
        document.getElementById('journal-sort')?.addEventListener('change', renderJournalTable);
        document.getElementById('journal-refresh-btn')?.addEventListener('click', loadJournalData);
        document.getElementById('hist-search')?.addEventListener('input', () => histRender());
        document.getElementById('history-toggle')?.addEventListener('click', toggleHistory);

        document.getElementById('journal-table-body')?.addEventListener('click', (ev) => {
            const btn = ev.target.closest('button[data-action]');
            if (!btn) return;
            const entryId = Number(btn.dataset.entryId);
            if (btn.dataset.action === 'open-entry') loadHistEntry(entryId);
            else if (btn.dataset.action === 'delete-entry') histDelete(entryId);
        });

        document.getElementById('hist-list')?.addEventListener('click', (ev) => {
            const delBtn = ev.target.closest('button[data-action="delete-hist"]');
            if (delBtn) {
                ev.stopPropagation();
                histDelete(Number(delBtn.dataset.entryId));
                return;
            }
            const card = ev.target.closest('.hist-card');
            if (card) {
                histOpen({ id: Number(card.dataset.id) });
            }
        });

        window.addEventListener('resize', histReposition);
        requestAnimationFrame(() => {
            histReposition();
            histLoad();
        });
    }

    root.ECJournal = {
        initJournal,
        loadJournalData,
        renderJournalTable,
        histLoad,
        histRender,
        histOpen,
        histDelete
    };
})(typeof window !== 'undefined' ? window : globalThis);

