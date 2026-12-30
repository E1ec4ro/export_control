(function (root) {
    'use strict';

    const DEFAULT_DROP_ICON_SVG = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="12" y1="18" x2="12" y2="12"></line><polyline points="9 15 12 12 15 15"></polyline></svg>';
    const ATTACHED_DROP_ICON_SVG = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><polyline points="9 15 11.5 17.5 16 12.5"></polyline></svg>';

    function switchMainTab(tab) {
        const analysisBtn = document.getElementById('tab-btn-analysis');
        const journalBtn = document.getElementById('tab-btn-journal');
        const normBtn = document.getElementById('tab-btn-normative');
        const analysisView = document.getElementById('analysis-view');
        const journalView = document.getElementById('journal-view');
        const normView = document.getElementById('normative-docs-view');

        [analysisBtn, journalBtn, normBtn].forEach(b => b && b.classList.remove('active'));
        if (tab === 'analysis') {
            if (analysisView) analysisView.style.display = '';
            if (journalView) journalView.style.display = 'none';
            if (normView) normView.style.display = 'none';
            if (analysisBtn) analysisBtn.classList.add('active');
        } else if (tab === 'journal') {
            if (analysisView) analysisView.style.display = 'none';
            if (journalView) journalView.style.display = '';
            if (normView) normView.style.display = 'none';
            if (journalBtn) journalBtn.classList.add('active');
            root.ECJournal?.loadJournalData();
        } else if (tab === 'normative') {
            if (analysisView) analysisView.style.display = 'none';
            if (journalView) journalView.style.display = 'none';
            if (normView) normView.style.display = '';
            if (normBtn) normBtn.classList.add('active');
            root.ECNormative?.loadNormativeDocs();
        }
    }

    function updateFileName() {
        const fileInput = document.getElementById('file-upload');
        const dropArea = document.getElementById('drop-area');
        const fileNameSpan = document.getElementById('file-name');
        const iconEl = document.getElementById('drop-icon');
        const titleEl = document.getElementById('drop-title');
        const subEl = document.getElementById('drop-subtitle');
        const f = fileInput?.files?.[0];
        if (f) {
            dropArea?.classList.add('has-file');
            if (iconEl) iconEl.innerHTML = ATTACHED_DROP_ICON_SVG;
            if (titleEl) titleEl.textContent = 'Файл прикреплён: ' + f.name;
            const sizeMb = f.size >= 1024 * 1024
                ? (f.size / (1024 * 1024)).toFixed(2) + ' МБ'
                : Math.max(1, Math.round(f.size / 1024)) + ' КБ';
            if (subEl) subEl.textContent = `Размер: ${sizeMb} · документ готов к анализу`;
            if (fileNameSpan) fileNameSpan.textContent = 'Заменить файл';
        } else {
            dropArea?.classList.remove('has-file');
            if (iconEl) iconEl.innerHTML = DEFAULT_DROP_ICON_SVG;
            if (titleEl) titleEl.textContent = 'Перетащите статью сюда или нажмите для выбора';
            if (subEl) subEl.textContent = 'PDF, DOCX, DOC, TXT, RTF · Макс. 50 МБ';
            if (fileNameSpan) fileNameSpan.textContent = 'Выбрать файл статьи';
        }
    }

    async function handleAuthorCertUpload(input) {
        if (!input.files || !input.files[0]) return;
        const file = input.files[0];
        const statusEl = document.getElementById('author-cert-status');
        const st = root.ECState;
        if (statusEl) {
            statusEl.textContent = 'Извлечение авторов...';
            statusEl.style.color = '#64748b';
        }
        try {
            const formData = new FormData();
            formData.append('file', file);
            const res = await root.csrfFetch('/api/parse_author_certificate', {
                method: 'POST',
                body: formData
            });
            if (!res.ok) {
                const errData = await res.json().catch(() => ({}));
                throw new Error(errData.error || ('HTTP ' + res.status));
            }
            const data = await res.json();
            const authList = Array.isArray(data.authors) ? data.authors : (data.authors ? [data.authors] : []);
            const authStr = Array.isArray(data.authors) ? data.authors.join(', ') : (data.authors || '');
            if (data.success && (authList.length > 0 || authStr)) {
                st.parsedAuthorCert = authList;
                st.parsedAuthorCertStr = authStr;
                if (data.mgtu_authors) st.parsedMgtuAuthors = data.mgtu_authors;
                if (data.non_mgtu_authors) st.parsedNonMgtuAuthors = data.non_mgtu_authors;
                if (data.affiliation) st.parsedAffiliation = data.affiliation;
                if (data.title) st.parsedTitle = data.title;
                if (data.page_count) st.parsedPageCount = data.page_count;
                if (data.publication_details) st.parsedPubDetails = data.publication_details;
                if (statusEl) {
                    statusEl.textContent = '✓ ' + authStr + (data.title ? ' | «' + data.title + '»' : '');
                    statusEl.style.color = '#16a34a';
                }
                const resAuth = document.getElementById('result-authors');
                if (resAuth) {
                    resAuth.textContent = authStr;
                    const resAuthSec = document.getElementById('result-authors-section');
                    if (resAuthSec) resAuthSec.style.display = '';
                }
                if (data.title) {
                    const resTitle = document.getElementById('result-title');
                    if (resTitle) resTitle.textContent = data.title;
                }
                if (data.affiliation) {
                    const resAff = document.getElementById('result-affiliation');
                    if (resAff) {
                        resAff.textContent = data.affiliation;
                        const resAffSec = document.getElementById('result-affiliation-section');
                        if (resAffSec) resAffSec.style.display = '';
                    }
                }
                if (st.currentResult) {
                    st.currentResult.authors = authStr;
                    st.currentResult.authors_list = authList;
                    if (data.title) st.currentResult.title = data.title;
                    if (data.affiliation) st.currentResult.affiliation = data.affiliation;
                }
            } else if (statusEl) {
                statusEl.textContent = data.error || 'Авторы не найдены в справке';
                statusEl.style.color = '#eab308';
            }
        } catch (e) {
            if (statusEl) {
                statusEl.textContent = 'Ошибка анализа авторской справки: ' + e.message;
                statusEl.style.color = '#dc2626';
            }
        }
    }

    function renderPreKeywords() {
        const cont = document.getElementById('pre-manual-keywords');
        if (!cont) return;
        cont.innerHTML = '';
        const list = root.ECState.preManualKeywords || [];
        if (list.length === 0) {
            cont.innerHTML = '<span id="no-pre-kw" style="font-size:12.5px; color:#94a3b8; font-style:italic;">Ключевые слова не добавлены (будут извлечены из статьи)</span>';
            return;
        }
        list.forEach((kw, idx) => {
            const chip = document.createElement('span');
            chip.className = 'kw-chip';
            chip.innerHTML = `<span>${root.esc(kw)}</span><button type="button" data-action="remove-pre-kw" data-idx="${idx}" class="kw-remove" title="Удалить">✕</button>`;
            cont.appendChild(chip);
        });
    }

    function showAddPreKwInput() {
        const box = document.getElementById('pre-kw-input-box');
        if (box) {
            box.style.display = 'flex';
            const inp = document.getElementById('pre-kw-input');
            if (inp) { inp.value = ''; inp.focus(); }
        }
    }

    function cancelAddPreKw() {
        const box = document.getElementById('pre-kw-input-box');
        if (box) box.style.display = 'none';
    }

    function confirmAddPreKw() {
        const inp = document.getElementById('pre-kw-input');
        if (!inp) return;
        const val = inp.value.trim();
        const list = root.ECState.preManualKeywords;
        if (val && !list.includes(val)) {
            list.push(val);
            renderPreKeywords();
        }
        inp.value = '';
        cancelAddPreKw();
    }

    function openAccountFioModal() {
        const m = document.getElementById('account-fio-modal');
        const inp = document.getElementById('account-fio-input');
        if (inp) inp.value = root.ECState.currentUserFio || '';
        if (m) m.style.display = 'flex';
    }

    function closeAccountFioModal() {
        const m = document.getElementById('account-fio-modal');
        if (m) m.style.display = 'none';
    }

    async function saveAccountFio() {
        const inp = document.getElementById('account-fio-input');
        const val = (inp ? inp.value : '').trim();
        const res = await root.csrfFetch('/api/account/profile', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ full_name: val })
        });
        if (!res.ok) return alert('Не удалось сохранить ФИО');
        const data = await res.json();
        root.ECState.currentUserFio = data.full_name || '';
        const pill = document.getElementById('user-profile-pill');
        if (pill) pill.textContent = root.ECState.currentUserFio || root.ECState.currentUserEmail;
        closeAccountFioModal();
    }

    async function loadSettings() {
        const st = root.ECState;
        try {
            const url = st.isAdmin ? '/settings' : '/api/settings';
            const r = await root.csrfFetch(url);
            if (r.ok) st.currentSettings = await r.json();
        } catch (_) {}
    }

    function rebuildModelSel(keep) {
        const s = document.getElementById('settings-model-select');
        if (!s) return;
        s.innerHTML = '';
        (root.ECState.currentSettings.ollama_models || []).forEach(m => {
            const o = document.createElement('option');
            o.value = m;
            o.textContent = m;
            if (m === keep) o.selected = true;
            s.appendChild(o);
        });
        if (!s.value && root.ECState.currentSettings.ollama_models?.length) {
            s.value = root.ECState.currentSettings.ollama_models[0];
        }
    }

    function rebuildPromptSel(keep) {
        const s = document.getElementById('settings-prompt-select');
        if (!s) return;
        s.innerHTML = '';
        Object.entries(root.ECState.allPrompts || {}).forEach(([k, v]) => {
            const o = document.createElement('option');
            o.value = k;
            o.textContent = v.title;
            if (k === keep) o.selected = true;
            s.appendChild(o);
        });
        if (!s.value) s.value = Object.keys(root.ECState.allPrompts || {})[0] || '';
    }

    async function loadPrompts() {
        if (!root.ECState.isAdmin) return;
        try {
            const r = await root.csrfFetch('/prompts');
            if (r.ok) root.ECState.allPrompts = await r.json();
        } catch (_) {}
    }

    async function uploadLogo(input) {
        const file = input.files[0];
        if (!file) return;
        const status = document.getElementById('logo-upload-status');
        if (status) status.textContent = 'Загрузка...';
        const fd = new FormData();
        fd.append('logo', file);
        try {
            const r = await root.csrfFetch('/upload_logo', { method: 'POST', body: fd });
            const d = await r.json();
            if (d.success) {
                if (status) {
                    status.textContent = '✓ Загружено';
                    status.style.color = '#2e7d32';
                }
                const logoImg = document.getElementById('site-logo-left');
                if (logoImg) logoImg.src = d.logo_url + '?t=' + Date.now();
                root.ECState.currentSettings.logo_filename = d.logo_url.split('/').pop();
            } else if (status) {
                status.textContent = '✗ ' + (d.error || 'Ошибка');
                status.style.color = '#c62828';
            }
        } catch (_) {
            if (status) {
                status.textContent = '✗ Ошибка сети';
                status.style.color = '#c62828';
            }
        }
        input.value = '';
    }

    function initAdminModals() {
        const st = root.ECState;
        if (!st.isAdmin) return;
        document.getElementById('open-settings-btn')?.addEventListener('click', () => {
            st.settingsSnapshot = JSON.parse(JSON.stringify(st.currentSettings));
            rebuildModelSel(st.currentSettings.active_model);
            rebuildPromptSel(st.currentSettings.active_prompt_key);
            const row = document.getElementById('ollama-add-row');
            if (row) row.style.display = 'none';
            const modal = document.getElementById('settings-modal');
            if (modal) modal.style.display = 'flex';
        });
        const closeSettings = () => {
            if (st.settingsSnapshot) {
                st.currentSettings = st.settingsSnapshot;
                st.settingsSnapshot = null;
            }
            const modal = document.getElementById('settings-modal');
            if (modal) modal.style.display = 'none';
        };
        document.getElementById('settings-close-x')?.addEventListener('click', closeSettings);
        document.getElementById('settings-cancel-btn')?.addEventListener('click', closeSettings);
        document.getElementById('settings-save-btn')?.addEventListener('click', async () => {
            st.currentSettings.active_model = document.getElementById('settings-model-select')?.value || st.currentSettings.active_model;
            st.currentSettings.active_prompt_key = document.getElementById('settings-prompt-select')?.value || st.currentSettings.active_prompt_key;
            const r = await root.csrfFetch('/settings', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(st.currentSettings)
            });
            const d = await r.json();
            if (d.error) return alert('Ошибка: ' + d.error);
            st.currentSettings = d.settings;
            st.settingsSnapshot = null;
            const modal = document.getElementById('settings-modal');
            if (modal) modal.style.display = 'none';
        });
        document.getElementById('ollama-show-add-btn')?.addEventListener('click', () => {
            const row = document.getElementById('ollama-add-row');
            if (row) row.style.display = 'flex';
            document.getElementById('new-ollama-input')?.focus();
        });
        document.getElementById('ollama-cancel-add-btn')?.addEventListener('click', () => {
            const row = document.getElementById('ollama-add-row');
            if (row) row.style.display = 'none';
        });
        document.getElementById('ollama-confirm-add-btn')?.addEventListener('click', () => {
            const v = (document.getElementById('new-ollama-input')?.value || '').trim();
            if (!v) return;
            if (!st.currentSettings.ollama_models) st.currentSettings.ollama_models = [];
            st.currentSettings.ollama_models.push(v);
            rebuildModelSel(v);
            const row = document.getElementById('ollama-add-row');
            if (row) row.style.display = 'none';
        });
        document.getElementById('ollama-remove-btn')?.addEventListener('click', () => {
            const v = document.getElementById('settings-model-select')?.value;
            if (!v || (st.currentSettings.ollama_models || []).length <= 1) return;
            st.currentSettings.ollama_models = st.currentSettings.ollama_models.filter(m => m !== v);
            rebuildModelSel(st.currentSettings.ollama_models[0]);
        });
        document.getElementById('logo-file-input')?.addEventListener('change', (ev) => uploadLogo(ev.target));
        document.getElementById('prompt-edit-btn')?.addEventListener('click', () => {
            const k = document.getElementById('settings-prompt-select')?.value;
            if (!k || !st.allPrompts[k]) return alert('Выберите промпт');
            st.editingPromptKey = k;
            document.getElementById('prompt-modal-title').textContent = 'Редактировать промпт';
            document.getElementById('prompt-edit-title').value = st.allPrompts[k].title || '';
            document.getElementById('prompt-edit-content').value = st.allPrompts[k].content || '';
            document.getElementById('prompt-modal').style.display = 'flex';
        });
        document.getElementById('prompt-add-btn')?.addEventListener('click', () => {
            st.editingPromptKey = null;
            document.getElementById('prompt-modal-title').textContent = 'Добавить промпт';
            document.getElementById('prompt-edit-title').value = '';
            document.getElementById('prompt-edit-content').value = '';
            document.getElementById('prompt-modal').style.display = 'flex';
        });
        const closePrompt = () => {
            const pm = document.getElementById('prompt-modal');
            if (pm) pm.style.display = 'none';
        };
        document.getElementById('prompt-close-x')?.addEventListener('click', closePrompt);
        document.getElementById('prompt-cancel-btn')?.addEventListener('click', closePrompt);
        document.getElementById('prompt-save-btn')?.addEventListener('click', async () => {
            const title = (document.getElementById('prompt-edit-title')?.value || '').trim();
            const content = (document.getElementById('prompt-edit-content')?.value || '').trim();
            if (!title || !content) return alert('Заполните название и содержимое промпта');
            const key = st.editingPromptKey || ('prompt_' + Date.now());
            const r = await root.csrfFetch('/prompts', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ key, title, content })
            });
            const d = await r.json();
            if (d.error) return alert(d.error);
            st.allPrompts = d.prompts;
            rebuildPromptSel(key);
            closePrompt();
        });
        document.getElementById('prompt-del-btn')?.addEventListener('click', async () => {
            const k = document.getElementById('settings-prompt-select')?.value;
            if (!k) return;
            const r = await root.csrfFetch('/prompts/' + encodeURIComponent(k), { method: 'DELETE' });
            const d = await r.json();
            if (d.error) return alert(d.error);
            st.allPrompts = d.prompts;
            rebuildPromptSel(Object.keys(st.allPrompts)[0] || '');
        });
    }

    function initMain() {
        document.getElementById('tab-btn-analysis')?.addEventListener('click', () => switchMainTab('analysis'));
        document.getElementById('tab-btn-journal')?.addEventListener('click', () => switchMainTab('journal'));
        document.getElementById('tab-btn-normative')?.addEventListener('click', () => switchMainTab('normative'));

        const fileInput = document.getElementById('file-upload');
        const dropArea = document.getElementById('drop-area');
        fileInput?.addEventListener('change', updateFileName);
        if (dropArea) {
            ['dragenter', 'dragover'].forEach(evName => {
                dropArea.addEventListener(evName, (ev) => {
                    ev.preventDefault();
                    ev.stopPropagation();
                    dropArea.classList.add('drag-active');
                });
            });
            ['dragleave', 'drop'].forEach(evName => {
                dropArea.addEventListener(evName, (ev) => {
                    ev.preventDefault();
                    ev.stopPropagation();
                    dropArea.classList.remove('drag-active');
                });
            });
            dropArea.addEventListener('drop', (ev) => {
                if (ev.dataTransfer?.files?.length && fileInput) {
                    fileInput.files = ev.dataTransfer.files;
                    updateFileName();
                }
            });
        }

        document.getElementById('author-cert-file')?.addEventListener('change', (ev) => handleAuthorCertUpload(ev.target));

        document.getElementById('pre-kw-add-btn')?.addEventListener('click', (ev) => {
            ev.preventDefault();
            ev.stopPropagation();
            const disc = document.getElementById('pre-kw-disclosure');
            if (disc) disc.open = true;
            showAddPreKwInput();
        });
        document.getElementById('pre-kw-confirm-btn')?.addEventListener('click', confirmAddPreKw);
        document.getElementById('pre-kw-cancel-btn')?.addEventListener('click', cancelAddPreKw);
        document.getElementById('pre-kw-input')?.addEventListener('keydown', (ev) => {
            if (ev.key === 'Enter') confirmAddPreKw();
            if (ev.key === 'Escape') cancelAddPreKw();
        });
        document.getElementById('pre-manual-keywords')?.addEventListener('click', (ev) => {
            const btn = ev.target.closest('button[data-action="remove-pre-kw"]');
            if (!btn) return;
            root.ECState.preManualKeywords.splice(Number(btn.dataset.idx), 1);
            renderPreKeywords();
        });

        document.getElementById('user-profile-pill')?.addEventListener('click', openAccountFioModal);
        document.getElementById('account-fio-close-x')?.addEventListener('click', closeAccountFioModal);
        document.getElementById('account-fio-cancel-btn')?.addEventListener('click', closeAccountFioModal);
        document.getElementById('save-account-fio-btn')?.addEventListener('click', saveAccountFio);

        document.querySelectorAll('.modal-overlay').forEach(overlay => {
            overlay.addEventListener('click', (ev) => {
                if (ev.target === overlay) overlay.style.display = 'none';
            });
        });

        initAdminModals();
        root.ECCommission?.initCommission();
        root.ECNormative?.initNormative();
        root.ECJournal?.initJournal();
        root.ECJobs?.initJobs();

        loadSettings();
        loadPrompts();
    }

    root.ECMain = {
        switchMainTab
    };

    if (typeof document !== 'undefined') {
        document.addEventListener('DOMContentLoaded', initMain);
    }
})(typeof window !== 'undefined' ? window : globalThis);

