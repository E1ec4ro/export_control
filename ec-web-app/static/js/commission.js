(function (root) {
    'use strict';

    const DEFAULT_MSTU_PROFILES = {
        'Институт энергетики и автоматизированных систем': {
            institution: 'Институт энергетики и автоматизированных систем',
            director: 'А.В. Варганов',
            director_title: 'директор института энергетики и автоматизированных систем',
            commission_order: 'приказ № 105/ОД от 15.02.2024 г.',
            izek_code: '15',
            expert_group_leader: 'Варганов А.В.',
            commission: 'Комиссия внутреннего экспортного контроля организации',
            experts: [
                { fio: 'Ю.Н. Кондрашова', position: 'зам. директора ИЭиАС по НР' },
                { fio: 'А.А. Николаев', position: 'зав. кафедрой АЭПиМ' },
                { fio: 'Е.А. Панова', position: 'зав. кафедрой ЭСРЗ' }
            ],
            commission_members: ['Ю.Н. Кондрашова', 'А.А. Николаев', 'Е.А. Панова'],
            publication_mode: 'Открытое опубликование',
            expert_recommendation: ''
        },
        'Институт металлургии, машиностроения и материалообработки': {
            institution: 'Институт металлургии, машиностроения и материалообработки',
            director: 'А.С. Савинов',
            director_title: 'директор института металлургии, машиностроения и материалообработки',
            commission_order: 'приказ № 108/ОД от 18.02.2024 г.',
            izek_code: '16',
            expert_group_leader: 'Корчунов А.Г.',
            commission: 'Комиссия внутреннего экспортного контроля организации',
            experts: [
                { fio: 'М.В. Андросенко', position: 'зам. директора ИМММ по НР' },
                { fio: 'С.В. Юдина', position: 'зам. директора ИМММ по УР' },
                { fio: 'А.С. Харченко', position: 'зав. кафедрой МиС' }
            ],
            commission_members: ['М.В. Андросенко', 'С.В. Юдина', 'А.С. Харченко', 'А.Б. Моллер', 'С.И. Платов'],
            publication_mode: 'Открытое опубликование',
            expert_recommendation: ''
        }
    };

    function _readRowsFromDom() {
        const listEl = document.getElementById('commission-experts-list');
        if (!listEl) return [];
        const rows = [];
        listEl.querySelectorAll('.comm-member-row').forEach(row => {
            const fio = (row.querySelector('.comm-exp-fio')?.value || '').trim();
            const position = (row.querySelector('.comm-exp-pos')?.value || '').trim();
            if (fio || position) rows.push({ fio, position });
        });
        return rows;
    }

    function _shortInstLabel(inst) {
        const map = {
            'Институт энергетики и автоматизированных систем': 'ИЭиАС',
            'Институт металлургии, машиностроения и материалообработки': 'ИММиМ',
            'Институт горного дела и транспорта': 'ИГДиТ',
            'Институт строительства, архитектуры и искусства': 'ИСАиИ',
            'Институт естествознания и стандартизации': 'ИЕиС',
            'Институт гуманитарного образования': 'ИГО',
            'Институт экономики и управления': 'ИЭиУ',
            'Многопрофильный колледж': 'МпК'
        };
        return map[inst] || inst || 'Не указано';
    }

    function syncCommissionSummary() {
        const sel = document.getElementById('expert-institution');
        if (!sel) return;
        const inst = sel.value === '__custom__'
            ? ((document.getElementById('expert-institution-custom')?.value || '').trim() || 'Другое подразделение')
            : sel.value;
        const rows = _readRowsFromDom().filter(r => r.fio);
        const count = rows.length;
        const leader = (document.getElementById('expert-leader')?.value || '').trim();
        const director = (document.getElementById('expert-director')?.value || '').trim();
        const izek = (document.getElementById('expert-izek-code')?.value || '').trim();
        const order = (document.getElementById('expert-order')?.value || '').trim();

        const topEl = document.getElementById('commission-summary-text');
        if (topEl) {
            const parts = [_shortInstLabel(inst), `${count} чел.`];
            if (izek) parts.push(`ИЗЭК ${izek}`);
            topEl.textContent = parts.join(' · ');
        }

        const resEl = document.getElementById('result-commission-summary');
        if (resEl) {
            const names = rows.map(r => r.fio).join(', ') || 'не заданы';
            resEl.innerHTML =
                `<strong>${root.esc(inst)}</strong>` +
                (director ? ` · Директор: ${root.esc(director)}` : '') +
                (leader ? ` · Рук. ЭГ: ${root.esc(leader)}` : '') +
                (order ? ` · ${root.esc(order)}` : '') +
                `<br>Эксперты (${count}): ${root.esc(names)}`;
        }
    }

    function syncCommissionToLegacyInputs() {
        const rows = _readRowsFromDom();
        for (let i = 1; i <= 3; i++) {
            const fEl = document.getElementById(`exp${i}-fio`);
            const pEl = document.getElementById(`exp${i}-pos`);
            if (fEl) fEl.value = (rows[i - 1] && rows[i - 1].fio) || '';
            if (pEl) pEl.value = (rows[i - 1] && rows[i - 1].position) || '';
        }
        const memEl = document.getElementById('expert-members');
        if (memEl) {
            memEl.value = rows
                .filter(r => r.fio)
                .map(r => r.position ? `${r.fio} — ${r.position}` : r.fio)
                .join('\n');
        }
        syncCommissionSummary();
    }

    function renderCommissionExpertsList(list) {
        const container = document.getElementById('commission-experts-list');
        if (!container) return;
        const items = Array.isArray(list) ? list.filter(x => x && (x.fio || x.name || x.position || x.role)) : [];
        container.innerHTML = '';
        const toRender = items.length ? items : [{ fio: '', position: '' }];
        toRender.forEach((item, idx) => {
            const row = document.createElement('div');
            row.className = 'comm-member-row';
            row.innerHTML =
                `<input type="text" class="comm-exp-fio" placeholder="ФИО эксперта ${idx + 1}" value="${root.esc(item.fio || item.name || '')}">` +
                `<input type="text" class="comm-exp-pos" placeholder="Должность (например: зам. директора по НР)" value="${root.esc(item.position || item.role || '')}">` +
                `<button type="button" class="comm-member-del" data-action="remove-member" title="Удалить из комиссии">✕</button>`;
            container.appendChild(row);
        });
        syncCommissionToLegacyInputs();
    }

    function addCommissionMemberRow(fio = '', position = '') {
        const container = document.getElementById('commission-experts-list');
        if (!container) return;
        const idx = container.querySelectorAll('.comm-member-row').length + 1;
        const row = document.createElement('div');
        row.className = 'comm-member-row';
        row.innerHTML =
            `<input type="text" class="comm-exp-fio" placeholder="ФИО эксперта ${idx}" value="${root.esc(fio)}">` +
            `<input type="text" class="comm-exp-pos" placeholder="Должность (например: зав. кафедрой)" value="${root.esc(position)}">` +
            `<button type="button" class="comm-member-del" data-action="remove-member" title="Удалить из комиссии">✕</button>`;
        container.appendChild(row);
        syncCommissionToLegacyInputs();
        row.querySelector('.comm-exp-fio')?.focus();
    }

    function expertProfiles() {
        const srv = root.ECState.serverCommissionProfiles;
        if (srv && typeof srv === 'object' && Object.keys(srv).length) {
            return { ...srv };
        }
        let saved = {};
        try { saved = JSON.parse(localStorage.getItem(root.ECState.expertProfileKey) || '{}'); } catch (_) { saved = {}; }
        return { ...DEFAULT_MSTU_PROFILES, ...saved };
    }

    function syncInstituteSelectOptions() {
        const sel = document.getElementById('expert-institution');
        if (!sel) return;
        const prevVal = sel.value;
        const profiles = expertProfiles();
        Object.keys(profiles).forEach(inst => {
            if (![...sel.options].some(o => o.value === inst)) {
                sel.add(new Option(inst, inst), Math.max(0, sel.options.length - 1));
            }
        });
        if (prevVal && [...sel.options].some(o => o.value === prevVal)) {
            sel.value = prevVal;
        }
    }

    async function loadCommissionProfiles() {
        try {
            const res = await fetch('/api/commission_profiles');
            if (res.ok) {
                const data = await res.json();
                if (data && data.profiles && typeof data.profiles === 'object') {
                    root.ECState.serverCommissionProfiles = data.profiles;
                    syncInstituteSelectOptions();
                }
            }
        } catch (_) {}
    }

    function collectExpertFields() {
        const st = root.ECState;
        const sel = document.getElementById('expert-institution');
        const isCustom = sel.value === '__custom__';
        const institution = (isCustom ? document.getElementById('expert-institution-custom').value : sel.value) || sel.value;

        const resAuthEl = document.getElementById('result-authors');
        const resTitleEl = document.getElementById('result-title');
        const resAffEl = document.getElementById('result-affiliation');
        let authorsCollected = '';
        if (st.parsedAuthorCert && st.parsedAuthorCert.length > 0) {
            authorsCollected = st.parsedAuthorCertStr || st.parsedAuthorCert.join(', ');
        } else if (resAuthEl && resAuthEl.textContent.trim()) {
            authorsCollected = resAuthEl.textContent.trim();
        }
        const titleCollected = (resTitleEl && resTitleEl.textContent.trim()) || st.parsedTitle || '';
        const affiliationCollected = (resAffEl && resAffEl.textContent.trim()) || st.parsedAffiliation || '';

        const domRows = _readRowsFromDom();
        const expertsList = domRows.filter(e => e.fio || e.position);
        const commissionMembers = expertsList
            .filter(e => e.fio)
            .map(e => e.position ? `${e.fio} — ${e.position}` : e.fio);

        return {
            title: titleCollected,
            authors: authorsCollected,
            mgtu_authors: st.parsedMgtuAuthors || [],
            non_mgtu_authors: st.parsedNonMgtuAuthors || [],
            affiliation: affiliationCollected,
            institution: institution.trim(),
            director: (document.getElementById('expert-director').value || '').trim(),
            director_title: (document.getElementById('expert-director-title').value || '').trim(),
            commission_order: (document.getElementById('expert-order').value || '').trim(),
            expert_group_leader: (document.getElementById('expert-leader')?.value || '').trim(),
            izek_code: (document.getElementById('expert-izek-code')?.value || '').trim(),
            commission: (document.getElementById('expert-commission').value || '').trim(),
            experts: expertsList.filter(e => e.fio),
            commission_members: commissionMembers,
            publication_mode: document.getElementById('expert-publication').value,
            expert_recommendation: (document.getElementById('expert-recommendation').value || '').trim()
        };
    }

    function collectCommissionProfileOnly() {
        const f = collectExpertFields();
        return {
            institution: f.institution,
            director: f.director,
            director_title: f.director_title,
            commission_order: f.commission_order,
            expert_group_leader: f.expert_group_leader,
            izek_code: f.izek_code,
            commission: f.commission,
            experts: f.experts,
            commission_members: f.commission_members,
            publication_mode: f.publication_mode,
            expert_recommendation: f.expert_recommendation
        };
    }

    function restoreExpertFields(data) {
        if (!data) return;
        const sel = document.getElementById('expert-institution');
        const customInp = document.getElementById('expert-institution-custom');
        const targetInst = data.institution || sel.value;
        let found = false;
        for (let i = 0; i < sel.options.length; i++) {
            if (sel.options[i].value === targetInst) {
                sel.selectedIndex = i;
                found = true;
                break;
            }
        }
        if (!found && targetInst && targetInst !== '__custom__') {
            sel.add(new Option(targetInst, targetInst), sel.options.length - 1);
            sel.value = targetInst;
        }
        if (sel.value === '__custom__') {
            customInp.classList.remove('is-hidden');
            customInp.value = data.institution || '';
        } else {
            customInp.classList.add('is-hidden');
        }
        document.getElementById('expert-director').value = data.director || '';
        document.getElementById('expert-director-title').value = data.director_title || '';
        document.getElementById('expert-order').value = data.commission_order || '';
        if (document.getElementById('expert-izek-code')) document.getElementById('expert-izek-code').value = data.izek_code || '';
        if (document.getElementById('expert-leader')) document.getElementById('expert-leader').value = data.expert_group_leader || '';
        if (data.commission) document.getElementById('expert-commission').value = data.commission;

        let expList = Array.isArray(data.experts) ? data.experts.filter(e => e && (e.fio || e.name)) : [];
        if (!expList.length && data.commission_members) {
            const rawMembers = Array.isArray(data.commission_members)
                ? data.commission_members
                : String(data.commission_members).split('\n').map(s => s.trim()).filter(Boolean);
            expList = rawMembers.map(line => {
                const parts = String(line).split(/\s*[—–-]\s*/);
                return { fio: (parts[0] || '').trim(), position: (parts.slice(1).join(' - ') || '').trim() };
            });
        }
        renderCommissionExpertsList(expList);
        if (data.publication_mode) document.getElementById('expert-publication').value = data.publication_mode;
        if (data.expert_recommendation !== undefined) document.getElementById('expert-recommendation').value = data.expert_recommendation;
        syncCommissionSummary();
    }

    function onInstituteChange() {
        const sel = document.getElementById('expert-institution');
        const customInp = document.getElementById('expert-institution-custom');
        if (sel.value === '__custom__') {
            customInp.classList.remove('is-hidden');
            customInp.focus();
            syncCommissionSummary();
            return;
        }
        customInp.classList.add('is-hidden');
        const prof = expertProfiles()[sel.value];
        if (prof) {
            restoreExpertFields(prof);
            const st = document.getElementById('expert-profile-status');
            if (st) st.textContent = 'Шаблон: ' + sel.value;
        } else {
            syncCommissionSummary();
        }
        const activeProf = collectCommissionProfileOnly();
        try { localStorage.setItem(root.ECState.activeCommissionKey, JSON.stringify(activeProf)); } catch (_) {}
        if (root.ECState.currentResult) {
            Object.assign(root.ECState.currentResult, activeProf);
        }
    }

    async function persistProfileToServer(fields) {
        const res = await root.csrfFetch('/api/commission_profiles', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ institution: fields.institution, profile: fields })
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.error || 'Ошибка сохранения профиля на сервере');
        }
        const data = await res.json();
        if (data && data.profiles) {
            root.ECState.serverCommissionProfiles = data.profiles;
            syncInstituteSelectOptions();
        }
        return data;
    }

    async function openCommissionModal() {
        const modal = document.getElementById('commission-modal');
        if (!modal) return;
        const listEl = document.getElementById('commission-experts-list');
        if (listEl && !listEl.children.length) {
            renderCommissionExpertsList(collectExpertFields().experts);
        }
        syncCommissionSummary();
        modal.style.display = 'flex';
        await loadCommissionProfiles();
        const sel = document.getElementById('expert-institution');
        if (sel && sel.value && sel.value !== '__custom__') {
            const prof = expertProfiles()[sel.value];
            if (prof) restoreExpertFields(prof);
        }
    }

    function closeCommissionModal() {
        const modal = document.getElementById('commission-modal');
        if (modal) modal.style.display = 'none';
    }

    async function applyCommissionModal() {
        const prof = collectCommissionProfileOnly();
        if (!prof.institution) return alert('Введите наименование подразделения.');
        try { localStorage.setItem(root.ECState.activeCommissionKey, JSON.stringify(prof)); } catch (_) {}
        if (root.ECState.currentResult) {
            Object.assign(root.ECState.currentResult, prof);
        }
        try {
            await persistProfileToServer(prof);
        } catch (_) {}
        syncCommissionSummary();
        closeCommissionModal();
    }

    async function saveExpertProfile() {
        const fields = collectCommissionProfileOnly();
        if (!fields.institution) return alert('Введите наименование подразделения.');
        try {
            await persistProfileToServer(fields);
            try { localStorage.setItem(root.ECState.activeCommissionKey, JSON.stringify(fields)); } catch (_) {}
            if (root.ECState.currentResult) {
                Object.assign(root.ECState.currentResult, fields);
            }
            syncCommissionSummary();
            const st = document.getElementById('expert-profile-status');
            if (st) {
                st.textContent = '✓ Сохранено для всех сотрудников: ' + fields.institution;
                setTimeout(() => { st.textContent = ''; }, 4000);
            }
        } catch (e) {
            alert('Не удалось сохранить настройки комиссии: ' + e.message);
        }
    }

    function promptNewInstitute() {
        const name = prompt('Введите наименование нового института или подразделения:');
        if (!name || !name.trim()) return;
        const cleanName = name.trim();
        const sel = document.getElementById('expert-institution');
        sel.add(new Option(cleanName, cleanName), sel.options.length - 1);
        sel.value = cleanName;
        document.getElementById('expert-institution-custom').classList.add('is-hidden');
        document.getElementById('expert-director').value = '';
        document.getElementById('expert-director-title').value = 'директор ' + cleanName.toLowerCase();
        document.getElementById('expert-order').value = '';
        if (document.getElementById('expert-leader')) document.getElementById('expert-leader').value = '';
        renderCommissionExpertsList([{ fio: '', position: '' }]);
        const st = document.getElementById('expert-profile-status');
        if (st) st.textContent = 'Заполните поля и нажмите «Сохранить».';
        syncCommissionSummary();
    }

    async function deleteCurrentProfile() {
        const sel = document.getElementById('expert-institution');
        const val = sel.value;
        if (val === '__custom__') return;
        if (!confirm('Удалить сохранённые настройки для «' + val + '» для всех сотрудников?')) return;
        try {
            const res = await root.csrfFetch('/api/commission_profiles/delete', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ institution: val })
            });
            if (res.ok) {
                const data = await res.json();
                if (data && data.profiles) root.ECState.serverCommissionProfiles = data.profiles;
            }
        } catch (_) {}
        if (!DEFAULT_MSTU_PROFILES[val]) {
            for (let i = 0; i < sel.options.length; i++) {
                if (sel.options[i].value === val) {
                    sel.remove(i);
                    break;
                }
            }
        }
        sel.selectedIndex = 0;
        onInstituteChange();
        const st = document.getElementById('expert-profile-status');
        if (st) st.textContent = 'Профиль удалён.';
    }

    function bindCommissionEvents() {
        const listEl = document.getElementById('commission-experts-list');
        if (listEl) {
            listEl.addEventListener('input', () => syncCommissionToLegacyInputs());
            listEl.addEventListener('click', (ev) => {
                const btn = ev.target.closest('button[data-action="remove-member"]');
                if (!btn) return;
                const row = btn.closest('.comm-member-row');
                if (row) {
                    row.remove();
                    syncCommissionToLegacyInputs();
                }
            });
        }
        document.getElementById('expert-institution')?.addEventListener('change', onInstituteChange);
        document.getElementById('commission-config-btn')?.addEventListener('click', openCommissionModal);
        document.getElementById('result-commission-btn')?.addEventListener('click', openCommissionModal);
        document.getElementById('add-commission-member-btn')?.addEventListener('click', () => addCommissionMemberRow());
        document.getElementById('save-commission-btn')?.addEventListener('click', saveExpertProfile);
        document.getElementById('apply-commission-btn')?.addEventListener('click', applyCommissionModal);
        document.getElementById('commission-new-inst-btn')?.addEventListener('click', promptNewInstitute);
        document.getElementById('commission-del-inst-btn')?.addEventListener('click', deleteCurrentProfile);
        document.getElementById('commission-close-x')?.addEventListener('click', closeCommissionModal);
        document.getElementById('commission-close-btn')?.addEventListener('click', closeCommissionModal);
    }

    async function initCommission() {
        bindCommissionEvents();
        const sel = document.getElementById('expert-institution');
        if (!sel) return;
        await loadCommissionProfiles();
        let activeSaved = null;
        try { activeSaved = JSON.parse(localStorage.getItem(root.ECState.activeCommissionKey) || 'null'); } catch (_) {}
        const targetInst = (activeSaved && activeSaved.institution) ? activeSaved.institution : sel.value;
        const serverProf = targetInst ? expertProfiles()[targetInst] : null;
        if (serverProf) {
            restoreExpertFields(serverProf);
        } else if (activeSaved && activeSaved.institution) {
            restoreExpertFields(activeSaved);
        } else {
            onInstituteChange();
        }
    }

    root.ECCommission = {
        initCommission,
        collectExpertFields,
        restoreExpertFields,
        syncCommissionSummary,
        openCommissionModal,
        closeCommissionModal
    };
})(typeof window !== 'undefined' ? window : globalThis);

