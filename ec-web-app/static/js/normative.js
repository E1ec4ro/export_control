(function (root) {
    'use strict';

    async function loadNormativeDocs() {
        const tbody = document.getElementById('normative-page-table-body');
        if (tbody) {
            tbody.innerHTML = '<tr><td colspan="6" style="padding:24px; text-align:center; color:#94a3b8;">Загрузка документов...</td></tr>';
        }
        try {
            const res = await fetch('/api/normative_docs');
            if (!res.ok) throw new Error('HTTP ' + res.status);
            root.ECState.normativeDocs = await res.json();
            renderNormativePageTable();
        } catch (e) {
            if (tbody) {
                tbody.innerHTML = `<tr><td colspan="6" style="padding:24px; text-align:center; color:#ef4444;">Ошибка: ${root.esc(e.message)}</td></tr>`;
            }
        }
    }

    function renderNormativePageTable() {
        const tbody = document.getElementById('normative-page-table-body');
        if (!tbody) return;
        const docs = root.ECState.normativeDocs || [];
        tbody.innerHTML = docs.map(doc => {
            const isEnabled = doc.enabled !== false;
            const btnBg = isEnabled ? '#dcfce7' : '#fee2e2';
            const btnBorder = isEnabled ? '#22c55e' : '#ef4444';
            const btnColor = isEnabled ? '#15803d' : '#b91c1c';
            const dotColor = isEnabled ? '#16a34a' : '#dc2626';
            const dotHtml = `<span style="width:8px; height:8px; border-radius:50%; background:${dotColor}; display:inline-block; flex-shrink:0;"></span>`;
            const label = isEnabled ? 'Учитывать' : 'Не учитывать';
            const tooltip = isEnabled
                ? 'Сейчас: Учитывать. Нажмите для изменения на «Не учитывать»'
                : 'Сейчас: Не учитывать. Нажмите для изменения на «Учитывать»';
            const filename = doc.local_text || '—';
            const safeId = root.esc(doc.id);
            const shortFile = filename.length > 20 ? filename.substring(0, 20) + '...' : filename;

            return `
                <tr class="norm-row" style="border-bottom:1px solid #e2e8f0; transition:background 0.15s;">
                    <td style="padding:12px 14px; font-weight:700; color:#1e293b; font-size:1.02em;">${safeId}</td>
                    <td style="padding:12px 14px;">
                        <input type="text" data-field="title" data-doc-id="${safeId}" value="${root.esc(doc.title || doc.id)}"
                               style="width:100%; padding:6px 10px; border:1px solid #cbd5e1; border-radius:6px; font-size:0.92em;">
                    </td>
                    <td style="padding:12px 14px;">
                        <input type="text" data-field="revision" data-doc-id="${safeId}" value="${root.esc(doc.revision || '')}"
                               style="width:100%; padding:6px 10px; border:1px solid #cbd5e1; border-radius:6px; font-size:0.86em; color:#475569;">
                    </td>
                    <td style="padding:12px 14px; text-align:center;">
                        <button type="button" data-action="open-editor" data-doc-id="${safeId}"
                                style="background:#f1f5f9; border:1px solid #cbd5e1; color:#334155; padding:6px 12px; border-radius:6px; cursor:pointer; font-size:0.84em; font-weight:600; display:inline-flex; align-items:center; gap:4px;"
                                title="Открыть и редактировать файл ${root.esc(filename)}">
                            ${root.esc(shortFile)}
                        </button>
                    </td>
                    <td style="padding:12px 14px; text-align:center;">
                        <button type="button" data-action="toggle" data-doc-id="${safeId}"
                                title="${root.esc(tooltip)}"
                                style="background:${btnBg}; border:2px solid ${btnBorder}; color:${btnColor}; padding:8px 16px; border-radius:8px; cursor:pointer; font-weight:700; font-size:0.88em; min-width:145px; display:inline-flex; align-items:center; justify-content:center; gap:6px; box-shadow:0 1px 2px rgba(0,0,0,0.05);">
                            ${dotHtml} <span>${label}</span>
                        </button>
                    </td>
                    <td style="padding:12px 14px; text-align:center;">
                        <div style="display:flex; justify-content:center; gap:6px;">
                            <button type="button" data-action="save-row" data-doc-id="${safeId}"
                                    style="background:#0284c7; border:none; color:#fff; padding:6px 10px; border-radius:6px; cursor:pointer; font-weight:600; font-size:0.82em;"
                                    title="Сохранить изменения наименования и редакции">
                                Сохранить
                            </button>
                            <button type="button" data-action="delete" data-doc-id="${safeId}"
                                    style="background:#fee2e2; border:1px solid #fca5a5; color:#b91c1c; padding:6px 10px; border-radius:6px; cursor:pointer; font-weight:600; font-size:0.82em;"
                                    title="Удалить документ из системы">
                                Удалить
                            </button>
                        </div>
                    </td>
                </tr>
            `;
        }).join('');
    }

    async function toggleNormativeDoc(docId) {
        const doc = (root.ECState.normativeDocs || []).find(d => String(d.id) === String(docId));
        if (!doc) return;
        const newStatus = !(doc.enabled !== false);
        try {
            const res = await root.csrfFetch(`/api/normative_docs/${encodeURIComponent(docId)}/toggle`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ enabled: newStatus })
            });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            if (data.success) {
                doc.enabled = data.enabled;
                renderNormativePageTable();
            } else {
                alert('Не удалось изменить статус документа.');
            }
        } catch (e) {
            alert('Ошибка переключения статуса: ' + e.message);
        }
    }

    async function saveNormativeDocRow(docId, rowEl) {
        const title = rowEl?.querySelector('input[data-field="title"]')?.value;
        const revision = rowEl?.querySelector('input[data-field="revision"]')?.value;
        try {
            const res = await root.csrfFetch(`/api/normative_docs/${encodeURIComponent(docId)}/edit`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title, revision })
            });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            if (data.success) {
                alert('✓ Изменения документа сохранены!');
                const doc = (root.ECState.normativeDocs || []).find(d => String(d.id) === String(docId));
                if (doc) {
                    doc.title = title;
                    doc.revision = revision;
                }
            }
        } catch (e) {
            alert('Ошибка сохранения: ' + e.message);
        }
    }

    function openAddNormativeDocModal() {
        const modal = document.getElementById('add-normative-doc-modal');
        if (!modal) return;
        document.getElementById('add-norm-id').value = '';
        document.getElementById('add-norm-title').value = '';
        document.getElementById('add-norm-revision').value = '';
        document.getElementById('add-norm-filename').value = '';
        document.getElementById('add-norm-content').value = '';
        document.getElementById('add-norm-enabled').checked = true;
        modal.style.display = 'flex';
    }

    function closeAddNormativeDocModal() {
        const modal = document.getElementById('add-normative-doc-modal');
        if (modal) modal.style.display = 'none';
    }

    async function submitNewNormativeDoc() {
        const id = document.getElementById('add-norm-id')?.value.trim();
        const title = document.getElementById('add-norm-title')?.value.trim();
        const revision = document.getElementById('add-norm-revision')?.value.trim();
        const filename = document.getElementById('add-norm-filename')?.value.trim();
        const content = document.getElementById('add-norm-content')?.value;
        const enabled = document.getElementById('add-norm-enabled')?.checked;

        if (!id) {
            alert('Пожалуйста, укажите идентификатор или номер документа (например: 1290 или ПП-РФ-2138).');
            return;
        }
        if (!title) {
            alert('Пожалуйста, укажите наименование нормативного документа.');
            return;
        }

        try {
            const res = await root.csrfFetch('/api/normative_docs/add', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id, title, revision, filename, content, enabled })
            });
            if (!res.ok) {
                const err = await res.json().catch(() => ({}));
                throw new Error(err.error || `HTTP ${res.status}`);
            }
            const data = await res.json();
            if (data.success) {
                alert('✓ Документ успешно добавлен в систему!');
                closeAddNormativeDocModal();
                loadNormativeDocs();
            } else {
                alert('Не удалось добавить документ: ' + (data.error || 'неизвестная ошибка'));
            }
        } catch (e) {
            alert('Ошибка при добавлении документа: ' + e.message);
        }
    }

    async function deleteNormativeDoc(docId) {
        if (!confirm(`Вы действительно хотите удалить документ "${docId}" из системы?`)) return;
        try {
            const res = await root.csrfFetch(`/api/normative_docs/${encodeURIComponent(docId)}/delete`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' }
            });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            if (data.success) {
                alert('✓ Документ удален из системы.');
                loadNormativeDocs();
            } else {
                alert('Не удалось удалить документ.');
            }
        } catch (e) {
            alert('Ошибка при удалении: ' + e.message);
        }
    }

    async function openNormativeDocEditor(docId) {
        root.ECState.activeEditingDocId = docId;
        const modal = document.getElementById('normative-doc-editor-modal');
        const titleEl = document.getElementById('normative-editor-title');
        const metaEl = document.getElementById('normative-editor-meta');
        const textarea = document.getElementById('normative-editor-textarea');
        const statusEl = document.getElementById('normative-editor-status');

        if (modal) modal.style.display = 'flex';
        if (statusEl) statusEl.textContent = '⏳ Загрузка текста файла...';
        if (textarea) textarea.value = '';

        try {
            const res = await fetch(`/api/normative_docs/${encodeURIComponent(docId)}/file_content`);
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            if (titleEl) titleEl.textContent = `Файл нормативного акта: ${data.filename || docId}`;
            if (metaEl) metaEl.textContent = `Документ ID: ${docId} | Путь: data/${data.filename}`;
            if (textarea) textarea.value = data.content || '';
            if (statusEl) statusEl.textContent = '';
        } catch (e) {
            if (statusEl) {
                statusEl.textContent = '❌ Ошибка загрузки файла: ' + e.message;
                statusEl.style.color = '#dc2626';
            }
        }
    }

    function closeNormativeDocEditor() {
        const modal = document.getElementById('normative-doc-editor-modal');
        if (modal) modal.style.display = 'none';
        root.ECState.activeEditingDocId = null;
    }

    async function saveCurrentNormativeFile() {
        const docId = root.ECState.activeEditingDocId;
        if (!docId) return;
        const textarea = document.getElementById('normative-editor-textarea');
        const statusEl = document.getElementById('normative-editor-status');
        const content = textarea?.value || '';

        if (statusEl) {
            statusEl.textContent = '⏳ Сохранение...';
            statusEl.style.color = '#0284c7';
        }
        try {
            const res = await root.csrfFetch(`/api/normative_docs/${encodeURIComponent(docId)}/file_content`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ content })
            });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            if (data.success) {
                if (statusEl) {
                    statusEl.textContent = '✓ Файл успешно сохранен!';
                    statusEl.style.color = '#16a34a';
                }
                setTimeout(() => { if (statusEl) statusEl.textContent = ''; }, 3000);
            } else {
                throw new Error(data.error || 'Ошибка сервера');
            }
        } catch (e) {
            if (statusEl) {
                statusEl.textContent = '❌ Ошибка сохранения: ' + e.message;
                statusEl.style.color = '#dc2626';
            }
        }
    }

    function initNormative() {
        const tbody = document.getElementById('normative-page-table-body');
        if (tbody) {
            tbody.addEventListener('click', (ev) => {
                const btn = ev.target.closest('button[data-action]');
                if (!btn) return;
                const docId = btn.dataset.docId;
                const action = btn.dataset.action;
                if (action === 'open-editor') openNormativeDocEditor(docId);
                else if (action === 'toggle') toggleNormativeDoc(docId);
                else if (action === 'save-row') saveNormativeDocRow(docId, btn.closest('tr'));
                else if (action === 'delete') deleteNormativeDoc(docId);
            });
        }
        document.getElementById('norm-add-open-btn')?.addEventListener('click', openAddNormativeDocModal);
        document.getElementById('norm-refresh-btn')?.addEventListener('click', loadNormativeDocs);
        document.getElementById('norm-add-close-x')?.addEventListener('click', closeAddNormativeDocModal);
        document.getElementById('norm-add-cancel-btn')?.addEventListener('click', closeAddNormativeDocModal);
        document.getElementById('btn-save-new-normative')?.addEventListener('click', submitNewNormativeDoc);
        document.getElementById('norm-editor-close-x')?.addEventListener('click', closeNormativeDocEditor);
        document.getElementById('norm-editor-close-btn')?.addEventListener('click', closeNormativeDocEditor);
        document.getElementById('btn-save-normative-file')?.addEventListener('click', saveCurrentNormativeFile);
    }

    root.ECNormative = {
        initNormative,
        loadNormativeDocs,
        renderNormativePageTable
    };
})(typeof window !== 'undefined' ? window : globalThis);

