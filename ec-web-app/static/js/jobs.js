(function (root) {
    'use strict';

    let _timerInterval = null;

    function startTimer() {
        const t0 = Date.now();
        const box = document.getElementById('timer-box');
        const txt = document.getElementById('timer-text');
        if (box) box.style.display = 'block';
        if (txt) txt.textContent = '0:00';
        if (_timerInterval) clearInterval(_timerInterval);
        _timerInterval = setInterval(() => {
            const s = Math.floor((Date.now() - t0) / 1000);
            if (txt) txt.textContent = `${Math.floor(s / 60)}:${(s % 60).toString().padStart(2, '0')}`;
        }, 500);
    }

    function stopTimer() {
        if (_timerInterval) {
            clearInterval(_timerInterval);
            _timerInterval = null;
        }
    }

    function showRecalculating(msg) {
        const ov = document.getElementById('recalculating-overlay');
        if (ov) {
            if (msg) {
                const desc = document.getElementById('recalc-desc');
                if (desc) desc.textContent = msg;
            }
            ov.style.display = 'flex';
        }
        const resSec = document.getElementById('result-section');
        if (resSec) {
            resSec.style.opacity = '0.2';
            resSec.style.filter = 'blur(3px)';
            resSec.style.pointerEvents = 'none';
            resSec.style.transition = 'all 0.25s ease';
        }
    }

    function hideRecalculating() {
        const ov = document.getElementById('recalculating-overlay');
        if (ov) ov.style.display = 'none';
        const resSec = document.getElementById('result-section');
        if (resSec) {
            resSec.style.opacity = '1';
            resSec.style.filter = 'none';
            resSec.style.pointerEvents = 'auto';
        }
    }

    function renderTnvedTable() {
        const tb = document.getElementById('tn-ved-tbody');
        const currentResult = root.ECState.currentResult;
        if (!tb || !currentResult) return;
        tb.innerHTML = '';
        const codes = currentResult.tn_ved_codes || [];
        if (codes.length === 0) {
            tb.innerHTML = '<tr><td colspan="5" style="text-align:center;color:#94a3b8;padding:14px;font-style:italic;">Коды ТН ВЭД не определены</td></tr>';
            return;
        }
        codes.forEach((item, index) => {
            const row = tb.insertRow();
            const cleanCode = root.esc((item.code || '').replace(/[\s.]/g, ''));
            const count = Number(item.mentions_count || 0);
            let badgeHtml = '<span style="background:#e0f2fe;color:#0369a1;font-weight:600;border:1px solid #bae6fd;padding:2px 6px;border-radius:10px;font-size:0.78em;" title="Товары и технологии двойного назначения">ДН</span>';
            if (item.control_tag === 'ЯО') {
                badgeHtml = '<span style="background:#fee2e2;color:#b91c1c;font-weight:700;border:1px solid #fca5a5;padding:2px 6px;border-radius:10px;font-size:0.78em;" title="Ядерное оружие и ядерные материалы">ЯО</span>';
            } else if (item.control_tag === 'ХО') {
                badgeHtml = '<span style="background:#fef3c7;color:#b45309;font-weight:700;border:1px solid #fcd34d;padding:2px 6px;border-radius:10px;font-size:0.78em;" title="Химическое оружие и прекурсоры">ХО</span>';
            } else if (item.control_tag === 'РО') {
                badgeHtml = '<span style="background:#ffedd5;color:#c2410c;font-weight:700;border:1px solid #fdba74;padding:2px 6px;border-radius:10px;font-size:0.78em;" title="Ракетное оружие и БПЛА">РО</span>';
            }
            row.innerHTML = `
                <td style="text-align:center; padding:8px 6px;"><input type="checkbox" ${item.selected !== false ? 'checked' : ''} aria-label="Включить код ${cleanCode}"></td>
                <td style="font-family:monospace;font-weight:bold; padding:8px 6px;">
                    <a href="https://www.alta.ru/tnved/code/${cleanCode}/" target="_blank" style="text-decoration:none;color:#1976D2;">${cleanCode}</a>
                </td>
                <td style="padding:8px 6px;">${badgeHtml}</td>
                <td style="padding:8px 6px;"><span style="background:#f1f5f9;color:#334155;font-weight:600;padding:2px 8px;border-radius:10px;font-size:0.84em;">${count} раз(а)</span></td>
                <td style="padding:8px 6px;">${root.esc(item.description || '')}<div style="font-size:.78em;color:#607d8b;">${root.esc(item.precision || '')}</div></td>`;
            row.querySelector('input').addEventListener('change', (event) => {
                currentResult.tn_ved_codes[index].selected = event.target.checked;
            });
        });
    }

    function selectAllTnved() {
        const currentResult = root.ECState.currentResult;
        if (!currentResult || !currentResult.tn_ved_codes) return;
        currentResult.tn_ved_codes.forEach(item => { item.selected = true; });
        renderTnvedTable();
    }

    function deselectAllTnved() {
        const currentResult = root.ECState.currentResult;
        if (!currentResult || !currentResult.tn_ved_codes) return;
        currentResult.tn_ved_codes.forEach(item => { item.selected = false; });
        renderTnvedTable();
    }

    function renderAiKeywords() {
        const kwDiv = document.getElementById('result-keywords');
        const currentResult = root.ECState.currentResult;
        if (!kwDiv) return;
        kwDiv.innerHTML = '';
        const kws = (currentResult && currentResult.keywords) || [];
        kws.forEach((kw, idx) => {
            const chip = document.createElement('span');
            chip.className = 'kw-chip';
            const txt = document.createElement('span');
            txt.textContent = kw;
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'kw-remove';
            btn.title = 'Удалить ключевое слово';
            btn.innerHTML = '&#x2715;';
            btn.addEventListener('click', async () => {
                const removed = currentResult.keywords[idx];
                currentResult.keywords.splice(idx, 1);
                if (Array.isArray(currentResult.manual_keywords)) {
                    currentResult.manual_keywords = currentResult.manual_keywords.filter(k => k !== removed);
                }
                showRecalculating('Удаление ключевого слова «' + removed + '» и актуализация данных...');
                try {
                    const resp = await root.csrfFetch('/recalculate_keywords', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            keywords: currentResult.keywords,
                            manual_keywords: currentResult.manual_keywords || [],
                            full_text_original: currentResult.full_text_original || '',
                            export_control: currentResult.export_control || [],
                            tn_ved_codes: currentResult.tn_ved_codes || []
                        })
                    });
                    if (resp.ok) {
                        const data = await resp.json();
                        currentResult.keywords = data.keywords || currentResult.keywords;
                        if (data.tn_ved_codes) currentResult.tn_ved_codes = data.tn_ved_codes;
                        if (data.export_control) currentResult.export_control = data.export_control;
                        renderTnvedTable();
                    }
                } catch (_) {
                } finally {
                    hideRecalculating();
                    renderAiKeywords();
                }
            });
            chip.appendChild(txt);
            chip.appendChild(btn);
            kwDiv.appendChild(chip);
        });

        const addBtn = document.createElement('button');
        addBtn.type = 'button';
        addBtn.className = 'kw-add-btn';
        addBtn.id = 'kw-add-btn';
        addBtn.textContent = '+ добавить слово';
        addBtn.addEventListener('click', showAddKeywordInput);
        kwDiv.appendChild(addBtn);
    }

    function showAddKeywordInput() {
        const kwDiv = document.getElementById('result-keywords');
        const addBtn = document.getElementById('kw-add-btn');
        if (addBtn) addBtn.style.display = 'none';
        const wrap = document.createElement('span');
        wrap.className = 'kw-inline-input';
        wrap.id = 'kw-input-wrap';
        const inp = document.createElement('input');
        inp.type = 'text';
        inp.placeholder = 'Новое ключевое слово…';
        inp.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') confirmAddKeyword();
            if (e.key === 'Escape') renderAiKeywords();
        });
        const ok = document.createElement('button');
        ok.type = 'button';
        ok.textContent = '✓';
        ok.title = 'Добавить и пересчитать';
        ok.addEventListener('click', confirmAddKeyword);
        const cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.textContent = '✕';
        cancel.title = 'Отмена';
        cancel.addEventListener('click', renderAiKeywords);
        wrap.appendChild(inp);
        wrap.appendChild(ok);
        wrap.appendChild(cancel);
        kwDiv.appendChild(wrap);
        inp.focus();
    }

    async function confirmAddKeyword() {
        const inp = document.querySelector('#kw-input-wrap input');
        const currentResult = root.ECState.currentResult;
        if (!inp) return;
        const val = inp.value.trim();
        if (!val || !currentResult) {
            renderAiKeywords();
            return;
        }
        showRecalculating('Добавление ключевого слова «' + val + '» и автоматический пересчет заключения...');
        try {
            const curKws = Array.isArray(currentResult.keywords) ? currentResult.keywords : [];
            const curManual = Array.isArray(currentResult.manual_keywords) ? currentResult.manual_keywords : [];
            const newKws = [...new Set([...curKws, val])];
            const newManual = [...new Set([...curManual, val])];
            const resp = await root.csrfFetch('/recalculate_keywords', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    keywords: newKws,
                    manual_keywords: newManual,
                    full_text_original: currentResult.full_text_original || '',
                    export_control: currentResult.export_control || [],
                    tn_ved_codes: currentResult.tn_ved_codes || []
                })
            });
            if (!resp.ok) {
                const err = await resp.json().catch(() => ({ error: 'Ошибка при пересчете' }));
                throw new Error(err.error || 'Сервер отклонил пересчет');
            }
            const data = await resp.json();
            currentResult.keywords = data.keywords || newKws;
            currentResult.manual_keywords = data.manual_keywords || newManual;
            if (data.export_control && data.export_control.length) currentResult.export_control = data.export_control;
            if (data.tn_ved_codes && data.tn_ved_codes.length) currentResult.tn_ved_codes = data.tn_ved_codes;
            if (data.overall_status) currentResult.status = data.overall_status;
            renderAiKeywords();
            renderTnvedTable();
        } catch (e) {
            alert('Ошибка при обновлении ключевых слов: ' + e.message);
            renderAiKeywords();
        } finally {
            hideRecalculating();
        }
    }

    function toggleEcRejected() {
        const container = document.getElementById('ec-rejected-container');
        const icon = document.getElementById('ec-rejected-icon');
        const hint = document.getElementById('ec-rejected-hint');
        if (!container) return;
        const isHidden = container.style.display === 'none' || !container.style.display;
        if (isHidden) {
            container.style.display = 'block';
            if (icon) icon.textContent = '▾';
            if (hint) hint.textContent = 'Нажмите, чтобы свернуть';
        } else {
            container.style.display = 'none';
            if (icon) icon.textContent = '▸';
            if (hint) hint.textContent = 'Нажмите, чтобы развернуть полный протокол';
        }
    }

    function renderEcRow(targetTbody, item, isRejected) {
        const row = targetTbody.insertRow();
        const st = (item.status || '').toLowerCase();
        let bg = isRejected ? '#f8fafc' : '#e8f5e9';
        if (st.includes('контрол') && !st.includes('не контрол') && !st.includes('вероятно')) bg = '#ffebee';
        else if (st.includes('вероятно')) bg = '#fff3e0';
        else if (st.includes('уточн')) bg = '#fffde7';
        row.style.backgroundColor = bg;

        const stColor = st.includes('не контрол') ? '#2e7d32'
            : st.includes('контрол') && !st.includes('вероятно') ? '#b71c1c'
            : st.includes('уточн') ? '#f57f17'
            : '#e65100';

        const tnvedHtml = item.tnved_hint
            ? `<a href="https://www.alta.ru/tnved/code/${root.esc(item.tnved_hint)}/" target="_blank" style="color:#1565c0;font-size:0.9em;">${root.esc(item.tnved_hint)}</a>`
            : '<span style="color:#999;">—</span>';

        const clauseLines = (item.clause || '').split(/[;,]\s*/).filter(Boolean);
        const clauseHtml = clauseLines.length
            ? clauseLines.map(c => `<div style="line-height:1.5;margin-bottom:2px;">${root.esc(c)}</div>`).join('')
            : '<span style="color:#999;">—</span>';

        const paramMatch = item.parameter_match
            ? `<p style="font-size:0.85em;color:#555;margin:4px 0 0;"><em>Параметры: ${root.esc(item.parameter_match)}</em></p>`
            : '';

        row.innerHTML = `
            <td style="font-weight:600;word-break:break-word;vertical-align:top;padding:6px;">${root.esc(item.term || '')}</td>
            <td style="font-weight:600;color:${stColor};word-break:break-word;vertical-align:top;padding:6px;">${root.esc(item.status || '')}</td>
            <td style="word-break:break-word;vertical-align:top;padding:6px;">${clauseHtml}</td>
            <td style="font-size:0.9em;word-break:break-word;vertical-align:top;padding:6px;">${root.esc(item.recommendation || '—')}${paramMatch}</td>
            <td style="vertical-align:top;padding:6px;">${tnvedHtml}</td>`;
    }

    function renderExportControl(data) {
        const ecSection = document.getElementById('ec-section');
        const ecTbody = document.getElementById('ec-tbody');
        const ecRejectedTbody = document.getElementById('ec-rejected-tbody');
        const ecRejectedWrapper = document.getElementById('ec-rejected-wrapper');
        const ecRejectedCount = document.getElementById('ec-rejected-count');
        const ecRejectedContainer = document.getElementById('ec-rejected-container');
        const ecRejectedIcon = document.getElementById('ec-rejected-icon');
        const ecRejectedHint = document.getElementById('ec-rejected-hint');
        const ecSummary = document.getElementById('ec-summary-banner');
        const ecBanner = document.getElementById('export-cats-banner');

        if (ecRejectedTbody) ecRejectedTbody.innerHTML = '';
        if (ecRejectedContainer) ecRejectedContainer.style.display = 'none';
        if (ecRejectedIcon) ecRejectedIcon.textContent = '▸';
        if (ecRejectedHint) ecRejectedHint.textContent = 'Нажмите, чтобы развернуть полный протокол';
        ecTbody.innerHTML = '';

        const ecItems = data.export_control || [];
        const ecCands = data.export_control_candidates || [];
        const hasCandidates = ecCands.length > 0;
        const hasResults = ecItems.length > 0;
        ecSection.style.display = (hasCandidates || hasResults) ? 'block' : 'none';
        if (!hasCandidates && !hasResults) {
            if (ecBanner) ecBanner.style.display = 'none';
            return;
        }

        const ecCats = data.export_categories || [];
        if (ecBanner && ecCats.length) {
            const ecTerms = [];
            const seen = new Set();
            (hasResults ? ecItems : ecCands).forEach(item => {
                const status = (item.status || '').toLowerCase();
                const term = (item.term || '').trim();
                if (!term || seen.has(term.toLowerCase())) return;
                if (!hasResults || (status.includes('контрол') && !status.includes('не контрол'))) {
                    seen.add(term.toLowerCase());
                    ecTerms.push(term);
                }
            });
            const termsHtml = ecTerms.length
                ? ` Найдено: <strong>${ecTerms.slice(0, 12).map(root.esc).join(', ')}</strong>${ecTerms.length > 12 ? ` и ещё ${ecTerms.length - 12}` : ''}.`
                : '';
            ecBanner.innerHTML = '<strong>Обнаружены термины контрольных списков:</strong> '
                + ecCats.map(c => `<span style="display:inline-block;background:#b71c1c;color:#fff;font-size:0.8em;padding:2px 7px;border-radius:4px;margin:0 3px;font-weight:700;">${root.esc(c)}</span>`).join('')
                + `.${termsHtml}`;
            ecBanner.style.display = '';
        } else if (ecBanner) {
            ecBanner.style.display = 'none';
        }

        if (hasResults) {
            const controlled = ecItems.filter(i => (i.status || '').toLowerCase().includes('контрол') && !(i.status || '').toLowerCase().includes('не контрол') && !(i.status || '').toLowerCase().includes('вероятно'));
            const likely = ecItems.filter(i => (i.status || '').toLowerCase().includes('вероятно'));
            const clarify = ecItems.filter(i => (i.status || '').toLowerCase().includes('уточн'));
            const rejected = ecItems.filter(i => (i.status || '').toLowerCase().includes('не контрол'));
            let msg = `Обнаружено ${ecCands.length || ecItems.length} потенциально контролируемых объектов. `;
            if (controlled.length) msg += `<b style="color:#b71c1c;">${controlled.length} — «Контролируется».</b> `;
            if (likely.length) msg += `<span style="color:#e65100;">${likely.length} — «Вероятно контролируется».</span> `;
            if (clarify.length) msg += `<span style="color:#f57f17;">${clarify.length} — «Требует уточнения».</span> `;
            if (rejected.length) msg += `<span style="color:#2e7d32;">${rejected.length} — «Не контролируется» (вынесены в отдельный список ниже).</span>`;
            if (!controlled.length && !likely.length && !clarify.length) msg += 'По результатам анализа — признаков экспортного контроля не выявлено.';
            ecSummary.innerHTML = msg;
        } else if (hasCandidates) {
            ecSummary.innerHTML = `Найдено ${ecCands.length} потенциально контролируемых объектов.`;
        }

        const fundBanner = document.getElementById('ec-fundamental-banner');
        if (fundBanner) {
            if (data.is_fundamental_science) {
                fundBanner.style.display = 'block';
                fundBanner.innerHTML = '<b>Предварительная оценка фундаментального характера:</b> возможны признаки теоретической работы. '
                    + root.esc(data.fundamental_reason || '')
                    + (data.fundamental_evidence_excerpt ? '<blockquote>' + root.esc(data.fundamental_evidence_excerpt) + '</blockquote>' : '')
                    + ' Это не является автоматическим освобождением от экспортного контроля; требуется оценка предмета и применимых норм специалистом.';
            } else if (data.fundamental_status && data.fundamental_status !== 'complete' && data.fundamental_status !== 'unknown') {
                fundBanner.style.display = 'block';
                fundBanner.innerHTML = '<b>Оценка фундаментального характера не подтверждена.</b> Статус: ' + root.esc(data.fundamental_status) + '.';
            } else {
                fundBanner.style.display = 'none';
            }
        }

        if (hasResults) {
            const activeItems = [];
            const rejectedItems = [];
            ecItems.forEach(item => {
                if ((item.status || '').toLowerCase().includes('не контрол')) rejectedItems.push(item);
                else activeItems.push(item);
            });
            if (activeItems.length > 0) {
                activeItems.forEach(item => renderEcRow(ecTbody, item, false));
            } else {
                const emptyRow = ecTbody.insertRow();
                emptyRow.innerHTML = '<td colspan="5" style="text-align:center; padding:16px; background:#f0fdf4; color:#166534; font-weight:600; border-radius:4px;">✓ Все проверенные позиции отклонены — совпадений с критериями экспортного контроля не выявлено.</td>';
            }
            if (rejectedItems.length > 0 && ecRejectedTbody && ecRejectedWrapper) {
                ecRejectedWrapper.style.display = 'block';
                if (ecRejectedCount) ecRejectedCount.textContent = String(rejectedItems.length);
                rejectedItems.forEach(item => renderEcRow(ecRejectedTbody, item, true));
            } else if (ecRejectedWrapper) {
                ecRejectedWrapper.style.display = 'none';
            }
        } else if (hasCandidates) {
            ecCands.forEach(cand => {
                const row = ecTbody.insertRow();
                row.style.backgroundColor = '#fff8e1';
                const trigList = Array.isArray(cand.triggers_found) && cand.triggers_found.length
                    ? cand.triggers_found.map(t => {
                        const ctx = typeof t === 'object' && t ? (t.context || '') : '';
                        const trg = typeof t === 'object' && t ? (t.trigger || '') : String(t);
                        return `<span title="${root.esc(ctx)}" style="background:#e3f2fd;color:#0d47a1;font-size:0.82em;padding:1px 6px;border-radius:3px;margin:1px;display:inline-block;">${root.esc(trg)}</span>`;
                    }).join(' ')
                    : `<span title="${root.esc(cand.article_context || '')}" style="background:#e3f2fd;color:#0d47a1;font-size:0.82em;padding:1px 6px;border-radius:3px;margin:1px;display:inline-block;">${root.esc(cand.term || 'Триггер')}</span>`;
                const hints = Array.isArray(cand.tnved_hints) ? cand.tnved_hints : (cand.tnved_hint ? [cand.tnved_hint] : []);
                const tnvedHint = hints.slice(0, 2).map(c =>
                    `<a href="https://www.alta.ru/tnved/code/${root.esc(c)}/" target="_blank" style="color:#1565c0;font-size:0.9em;">${root.esc(c)}</a>`).join(', ');
                const itemName = cand.item_name || cand.term || 'Объект';
                const itemId = cand.item_id || cand.id || '';
                const decree = cand.decree || '';
                const note = cand.note || cand.threshold || cand.section || cand.category || '';
                row.innerHTML = `
                    <td style="font-weight:600;word-break:break-word;vertical-align:top;padding:6px;" colspan="2">${root.esc(itemName)} ${itemId ? `<span style="font-size:0.8em;color:#888;">(пп.${root.esc(itemId)})</span>` : ''}</td>
                    <td style="word-break:break-word;vertical-align:top;padding:6px;">${decree ? `Постановление №${root.esc(decree)}` : ''}${note ? (decree ? ', ' : '') + root.esc(note) : ''}</td>
                    <td style="font-size:0.88em;word-break:break-word;vertical-align:top;padding:6px;">${trigList}</td>
                    <td style="vertical-align:top;padding:6px;">${tnvedHint || '—'}</td>`;
            });
        }
    }

    function renderStateSecrets(data) {
        const section = document.getElementById('secrets-section');
        const body = document.getElementById('secrets-body');
        if (!section || !body) return;
        const hits = data.state_secret_hits || [];
        body.innerHTML = '';
        if (!hits.length) {
            section.style.display = 'none';
            return;
        }
        section.style.display = 'block';
        hits.forEach(hit => {
            const isHigh = (hit.risk || '').includes('КРИТИЧ');
            const bgColor = isHigh ? '#ffebee' : '#fff3e0';
            const bdColor = isHigh ? '#c62828' : '#e65100';
            const txtColor = isHigh ? '#b71c1c' : '#e65100';
            const triggersHtml = (hit.triggers || [])
                .map(t => `<span style="background:#fce4ec;color:#880e4f;font-size:0.82em;padding:1px 7px;border-radius:3px;margin:1px;display:inline-block;">${root.esc(t)}</span>`)
                .join(' ');
            const div = document.createElement('div');
            div.style.cssText = `margin:8px 0;padding:10px 14px;border-radius:6px;border-left:4px solid ${bdColor};background:${bgColor};`;
            div.innerHTML = `
                <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px;">
                    <b style="color:${txtColor};">${root.esc(hit.article)}</b>
                    <span style="font-size:0.82em;color:#666;background:#eee;padding:1px 7px;border-radius:3px;">РИСК: ${root.esc(hit.risk)}</span>
                </div>
                <div style="margin-bottom:4px;">${triggersHtml}</div>
                <div style="font-size:0.85em;color:#555;border-left:2px solid #ccc;padding-left:8px;margin-top:4px;">
                    <em>&laquo;${root.esc((hit.context || '').substring(0, 250))}&raquo;</em>
                </div>`;
            body.appendChild(div);
        });
    }

    function displayResult(data) {
        const resultSection = document.getElementById('result-section');
        const statusText = document.getElementById('status-text');
        const errorMsg = document.getElementById('error-msg');
        const st = root.ECState;
        st.currentResult = data;
        resultSection.style.display = 'block';
        statusText.textContent = 'Готово!';
        try {
            if (st.parsedTitle) data.title = st.parsedTitle;
            if (st.parsedPageCount) data.page_count = st.parsedPageCount;
            if (st.parsedPubDetails) data.publication_details = st.parsedPubDetails;
            if (st.parsedMgtuAuthors) data.mgtu_authors = st.parsedMgtuAuthors;
            if (st.parsedNonMgtuAuthors) data.non_mgtu_authors = st.parsedNonMgtuAuthors;

            document.getElementById('result-title').textContent = data.title || 'Без названия';
            const authSec = document.getElementById('result-authors-section');
            const authDiv = document.getElementById('result-authors');
            if (st.parsedAuthorCert && st.parsedAuthorCert.length > 0) {
                const certAuthStr = st.parsedAuthorCertStr || st.parsedAuthorCert.join(', ');
                data.authors = certAuthStr;
                authDiv.textContent = certAuthStr;
                authSec.style.display = '';
                data.authors_list = st.parsedAuthorCert;
            } else if (data.authors && data.authors.trim()) {
                authDiv.textContent = data.authors;
                authSec.style.display = '';
            } else {
                authSec.style.display = 'none';
            }

            const affSec = document.getElementById('result-affiliation-section');
            const affDiv = document.getElementById('result-affiliation');
            if (data.affiliation && data.affiliation.trim()) {
                affDiv.textContent = data.affiliation;
                affSec.style.display = '';
            } else {
                affSec.style.display = 'none';
            }

            const extractionWarning = document.getElementById('metadata-extraction-warning');
            const extractionIssues = [];
            if (['failed', 'partial_failure'].includes(data.keyword_extraction_status)) {
                extractionIssues.push('Часть ключевых слов не удалось получить от локальной модели.');
            }
            if (data.title_extraction_status === 'failed') {
                extractionIssues.push('Заголовок взят из текста/имени файла: локальная модель не ответила.');
            }
            extractionWarning.textContent = extractionIssues.join(' ');
            extractionWarning.style.display = extractionIssues.length ? '' : 'none';

            const akSec = document.getElementById('article-kw-section');
            const akDiv = document.getElementById('result-article-keywords');
            const artKws = data.article_keywords || [];
            if (artKws.length > 0) {
                akDiv.innerHTML = '';
                artKws.forEach(kw => {
                    const s = document.createElement('span');
                    s.style.cssText = 'display:inline-flex;align-items:center;background:#e3f2fd;color:#1565C0;border:1px solid #90caf9;padding:4px 12px;border-radius:14px;font-size:0.88em;white-space:nowrap;';
                    s.textContent = kw;
                    akDiv.appendChild(s);
                });
                akSec.style.display = '';
            } else {
                akSec.style.display = 'none';
            }

            const artKwsLower = artKws.map(k => k.toLowerCase().trim());
            data.keywords = [...(data.keywords || [])].filter(kw => !artKwsLower.includes(kw.toLowerCase().trim()));
            renderAiKeywords();

            data.tn_ved_codes = (data.tn_ved_codes || []).map(item => ({ ...item, selected: item.selected !== false }));
            if (data.institution && root.ECCommission) {
                root.ECCommission.restoreExpertFields(data);
            } else if (root.ECCommission) {
                root.ECCommission.syncCommissionSummary();
            }
            renderTnvedTable();

            const vtSec = document.getElementById('verified-topics-section');
            const vtBody = document.getElementById('verified-topics-tbody');
            const topics = data.verified_topics || [];
            if (topics.length > 0) {
                vtBody.innerHTML = '';
                topics.forEach(t => {
                    const row = vtBody.insertRow();
                    row.innerHTML = `
                        <td style="font-weight:600;">${root.esc(t.topic)}</td>
                        <td>${Number(t.count || 0)}</td>
                        <td style="font-size:0.85em; color:#666;">${(t.mentions || []).map(m => `«${root.esc(m)}»`).join(', ')}</td>`;
                });
                vtSec.style.display = '';
            } else {
                vtSec.style.display = 'none';
            }

            const locSec = document.getElementById('locations-section');
            const locList = document.getElementById('locations-list');
            const locs = data.locations || [];
            if (locs.length > 0) {
                locList.innerHTML = '';
                locs.forEach(l => {
                    const span = document.createElement('span');
                    span.style.cssText = 'background:#ffebee; color:#c62828; border:1px solid #ffcdd2; padding:4px 12px; border-radius:4px; font-size:0.88em; font-weight:500;';
                    span.textContent = l.name;
                    locList.appendChild(span);
                });
                locSec.style.display = '';
            } else {
                locSec.style.display = 'none';
            }

            const uoSec = document.getElementById('undesirable-orgs-section');
            const uoList = document.getElementById('undesirable-orgs-list');
            const uos = data.undesirable_orgs || [];
            if (uos.length > 0) {
                uoList.innerHTML = '';
                uos.forEach(uo => {
                    const div = document.createElement('div');
                    div.style.cssText = 'background:#b71c1c; color:white; padding:8px 15px; border-radius:6px; margin-bottom:5px; font-weight:bold; display:inline-block; margin-right:10px;';
                    div.textContent = uo.name;
                    uoList.appendChild(div);
                });
                uoSec.style.display = '';
            } else {
                uoSec.style.display = 'none';
            }

            const faSec = document.getElementById('foreign-agents-section');
            const faList = document.getElementById('foreign-agents-list');
            const fas = data.foreign_agents || [];
            if (fas.length > 0) {
                faList.innerHTML = '';
                fas.forEach(fa => {
                    const div = document.createElement('div');
                    div.style.cssText = 'background:#f3e5f5;color:#4a148c;border:1px solid #ce93d8;padding:8px 12px;border-radius:6px;margin-bottom:5px;';
                    div.textContent = `${fa.name}${fa.source ? ' — ' + fa.source : ''}`;
                    faList.appendChild(div);
                });
                faSec.style.display = '';
            } else {
                faSec.style.display = 'none';
            }

            const ob = document.getElementById('fstec-order-badge');
            if (data.applied_order) {
                ob.textContent = `Применён: ${data.applied_order}`;
                ob.style.display = '';
            } else {
                ob.style.display = 'none';
            }

            const fb = document.getElementById('fstec-tbody');
            fb.innerHTML = '';
            const rb = document.getElementById('fstec-risk-badge');
            const fstecItems = Array.isArray(data.fstec_analysis) ? data.fstec_analysis : [];
            const hasFstecItems = fstecItems.length > 0;
            const fstecRisk = root.getFstecRiskBadge(data.risk_level, hasFstecItems);
            rb.innerHTML = `<span style="background-color:${fstecRisk.color};color:white;padding:5px 10px;border-radius:4px;">${root.esc(fstecRisk.label)}</span>`;

            const fstecEmptyNote = document.getElementById('fstec-empty-note');
            const fstecTable = fb.closest('table');
            if (!hasFstecItems) {
                fstecEmptyNote.innerHTML = '<strong>Кибер-ФСТЭК не применён:</strong> в статье не обнаружены признаки ИБ/КИИ/АСУ ТП/SCADA/ПЛК. <br><span style="font-size:0.88em; color:#15803d;"><strong>Модель нарушителя:</strong> Н1 (базовый потенциал). Угрозы несанкционированной передачи информации нейтрализованы. Проверка ниже относится к экспортному контролю (Федеральный закон № 183-ФЗ).</span>';
                fstecEmptyNote.style.display = '';
                if (fstecTable) fstecTable.style.display = 'none';
            } else {
                fstecEmptyNote.style.display = 'none';
                if (fstecTable) fstecTable.style.display = '';
            }

            fstecItems.forEach(item => {
                const row = fb.insertRow();
                const stLow = (item.status || '').toLowerCase();
                let bg = '#e8f5e9';
                if (stLow.includes('контрол') && !stLow.includes('не')) bg = '#ffebee';
                else if (stLow.includes('уточн')) bg = '#fffde7';
                row.style.backgroundColor = bg;

                const vc = Array.isArray(item.violator_categories) ? item.violator_categories : [];
                const vcHtml = vc.length
                    ? vc.map(v => `<span style="display:inline-block;background:#e3f2fd;color:#1565c0;font-size:0.78em;padding:2px 6px;border-radius:4px;margin:1px;">${root.esc(v)}</span>`).join(' ')
                    : '<span style="color:#999;font-size:0.8em;">−</span>';

                const reasonLines = (item.reason || '').split('\n').map(l => l.trim()).filter(Boolean);
                const reasonHtml = reasonLines.map(l => `<p style="margin:0 0 4px;">${root.esc(l)}</p>`).join('');
                const clauses = (item.clause || '').split(/;\s*/g).filter(Boolean);
                const clauseHtml = clauses.length
                    ? clauses.map(c => `<div style="font-size:0.97em;line-height:1.5;margin-bottom:3px;">${root.esc(c)}</div>`).join('')
                    : '<span style="color:#999;">—</span>';
                const stColor = stLow.includes('не контрол') ? '#2e7d32'
                    : stLow.includes('контрол') ? '#b71c1c'
                    : stLow.includes('уточн') ? '#f57f17'
                    : '#e65100';

                row.innerHTML = `
                    <td style="font-weight:600;word-break:break-word;vertical-align:top;">${root.esc(item.term)}</td>
                    <td style="vertical-align:top;font-weight:600;color:${stColor};word-break:break-word;">${root.esc(item.status)}</td>
                    <td style="font-size:0.9em;line-height:1.6;word-break:break-word;vertical-align:top;">${reasonHtml}</td>
                    <td style="vertical-align:top;word-break:break-word;">${clauseHtml}</td>
                    <td style="vertical-align:top;word-break:break-word;font-size:0.88em;">${vcHtml}</td>`;
            });

            renderExportControl(data);
            renderStateSecrets(data);
            setTimeout(() => resultSection.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80);
        } catch (err) {
            if (errorMsg) errorMsg.textContent = 'Предупреждение при отображении части результатов: ' + err.message;
        } finally {
            resultSection.style.display = 'block';
            statusText.textContent = 'Готово!';
        }
    }

    function _applyResultOverrides(result) {
        const st = root.ECState;
        if (st.parsedAuthorCert && st.parsedAuthorCert.length > 0) {
            result.authors = st.parsedAuthorCertStr || st.parsedAuthorCert.join(', ');
            result.authors_list = st.parsedAuthorCert;
        }
        if (st.parsedMgtuAuthors) result.mgtu_authors = st.parsedMgtuAuthors;
        if (st.parsedNonMgtuAuthors) result.non_mgtu_authors = st.parsedNonMgtuAuthors;
        if (st.parsedTitle) result.title = st.parsedTitle;
        if (st.parsedAffiliation) result.affiliation = st.parsedAffiliation;
        if (st.parsedPageCount) result.page_count = st.parsedPageCount;
        if (st.parsedPubDetails) result.publication_details = st.parsedPubDetails;
        return result;
    }

    async function _pollJobUntilDone(jobId) {
        const progressBar = document.getElementById('progress-bar');
        const statusText = document.getElementById('status-text');
        const errorMsg = document.getElementById('error-msg');
        for (let i = 0; i < 600; i++) {
            await new Promise(r => setTimeout(r, 1200));
            const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`);
            if (!res.ok) throw new Error('HTTP ' + res.status);
            const data = await res.json();
            if (data.progress && progressBar) {
                progressBar.style.width = data.progress + '%';
                progressBar.textContent = data.progress + '%';
            }
            if (data.status === 'queued' && data.queue_position && statusText) {
                statusText.textContent = `Задача поставлена в очередь (позиция ${data.queue_position})`;
            } else if (data.message && statusText) {
                statusText.textContent = data.message;
            }
            if (data.status === 'completed' && data.result) {
                const finalRes = _applyResultOverrides(data.result);
                displayResult(finalRes);
                root.ECJournal?.histLoad();
                return;
            }
            if (data.status === 'failed') {
                if (errorMsg) errorMsg.textContent = 'Ошибка: ' + (data.error || 'неизвестная ошибка');
                if (progressBar) progressBar.style.backgroundColor = '#EF4444';
                if (statusText) statusText.textContent = '';
                return;
            }
        }
        throw new Error('Превышено время ожидания анализа');
    }

    function _subscribeJobEvents(jobId) {
        const progressBar = document.getElementById('progress-bar');
        const statusText = document.getElementById('status-text');
        const errorMsg = document.getElementById('error-msg');

        return new Promise((resolve, reject) => {
            if (typeof EventSource === 'undefined') {
                _pollJobUntilDone(jobId).then(resolve).catch(reject);
                return;
            }
            const es = new EventSource(`/api/jobs/${encodeURIComponent(jobId)}/events`);
            let settled = false;

            es.onmessage = (ev) => {
                try {
                    const d = JSON.parse(ev.data);
                    if (d.progress && progressBar) {
                        progressBar.style.width = d.progress + '%';
                        progressBar.textContent = d.progress + '%';
                    }
                    if (d.status === 'queued' && d.queue_position && statusText) {
                        statusText.textContent = `Задача поставлена в очередь (позиция ${d.queue_position})`;
                    } else if (d.message && statusText) {
                        statusText.textContent = d.message;
                    }
                    if (d.type === 'result' && d.result) {
                        settled = true;
                        es.close();
                        const finalRes = _applyResultOverrides(d.result);
                        displayResult(finalRes);
                        root.ECJournal?.histLoad();
                        resolve();
                    } else if (d.type === 'error' || d.status === 'failed') {
                        settled = true;
                        es.close();
                        if (errorMsg) errorMsg.textContent = 'Ошибка: ' + (d.error || 'неизвестная ошибка');
                        if (progressBar) progressBar.style.backgroundColor = '#EF4444';
                        if (statusText) statusText.textContent = '';
                        resolve();
                    }
                } catch (_) {}
            };

            es.onerror = () => {
                es.close();
                if (!settled) {
                    _pollJobUntilDone(jobId).then(resolve).catch(reject);
                }
            };
        });
    }

    async function runAnalysisJob() {
        const fileInput = document.getElementById('file-upload');
        const analyzeBtn = document.getElementById('analyze-btn');
        const progressBar = document.getElementById('progress-bar');
        const progressContainer = document.getElementById('progress-container');
        const statusText = document.getElementById('status-text');
        const errorMsg = document.getElementById('error-msg');
        const resultSection = document.getElementById('result-section');
        const st = root.ECState;

        if (!fileInput?.files?.[0]) return alert('Выберите файл');
        if (!st.currentSettings.active_model) return alert('Выберите модель в настройках');

        const fd = new FormData();
        fd.append('file', fileInput.files[0]);
        fd.append('prompt_key', st.currentSettings.active_prompt_key || 'default');
        fd.append('model', st.currentSettings.active_model);
        (st.preManualKeywords || []).forEach(word => fd.append('manual_keywords', word));
        const swTechMode = document.getElementById('software-tech-mode');
        if (swTechMode && swTechMode.checked) fd.append('software_tech_mode', 'true');
        if (st.currentUserFio) fd.append('operator_fio', st.currentUserFio);
        if (st.parsedAuthorCert && st.parsedAuthorCert.length > 0) {
            fd.append('author_cert_authors', JSON.stringify(st.parsedAuthorCert));
        }
        if (st.parsedTitle) fd.append('author_cert_title', st.parsedTitle);
        if (st.parsedAffiliation) fd.append('author_cert_affiliation', st.parsedAffiliation);

        analyzeBtn.disabled = true;
        progressContainer.style.display = 'block';
        resultSection.style.display = 'none';
        errorMsg.textContent = '';
        statusText.textContent = 'Постановка задачи в очередь...';
        progressBar.style.width = '0%';
        progressBar.textContent = '0%';
        progressBar.style.backgroundColor = '#2563EB';
        startTimer();

        try {
            const resp = await root.csrfFetch('/api/jobs', { method: 'POST', body: fd });
            const payload = await resp.json().catch(() => ({}));
            if (!resp.ok || !payload.job_id) {
                throw new Error(payload.error || ('HTTP ' + resp.status));
            }
            if (payload.queue_position && statusText) {
                statusText.textContent = `Задача поставлена в очередь (позиция ${payload.queue_position})`;
            }
            await _subscribeJobEvents(payload.job_id);
        } catch (e) {
            errorMsg.textContent = 'Ошибка: ' + e.message;
            progressBar.style.backgroundColor = '#EF4444';
            statusText.textContent = '';
        } finally {
            analyzeBtn.disabled = false;
            stopTimer();
        }
    }

    async function checkFstecUpdates() {
        const toast = document.getElementById('fstec-check-toast');
        const modalStatus = document.getElementById('fstec-update-status');
        const modalList = document.getElementById('fstec-decrees-list');
        if (toast) { toast.style.display = 'block'; toast.textContent = 'Проверка актуальности нормативной базы ФСТЭК России...'; }
        if (modalStatus) modalStatus.innerText = 'Проверка...';
        try {
            const res = await root.csrfFetch('/api/fstec/check_updates');
            const data = await res.json();
            if (data.status === 'ok') {
                if (toast) toast.innerHTML = `<strong>${root.esc(data.message)}</strong> (Ревизия нормативной базы: ${root.esc(data.version)})`;
                if (modalStatus) modalStatus.innerText = `База актуальна (${data.timestamp})`;
                if (modalList && Array.isArray(data.decrees)) {
                    modalList.style.display = 'block';
                    modalList.innerHTML = data.decrees.map(d => `<div style="padding:2px 0;"><strong>${root.esc(d.code)}:</strong> ${root.esc(d.title)} — <span style="color:#16a34a; font-weight:600;">${root.esc(d.status)}</span></div>`).join('');
                }
            } else if (toast) {
                toast.textContent = 'Ответ сервера: ' + (data.message || 'Ошибка');
            }
        } catch (e) {
            if (toast) toast.textContent = 'Ошибка при проверке базы ФСТЭК: ' + e.message;
            if (modalStatus) modalStatus.innerText = 'Ошибка соединения.';
        }
    }

    function _bindDownloadButton(btnId, endpoint, defaultName, busyLabel) {
        const btn = document.getElementById(btnId);
        if (!btn) return;
        btn.addEventListener('click', async () => {
            const currentResult = root.ECState.currentResult;
            if (!currentResult) return;
            if (root.ECCommission) Object.assign(currentResult, root.ECCommission.collectExpertFields());
            const origText = btn.textContent;
            btn.disabled = true;
            btn.textContent = busyLabel;
            try {
                const r = await root.csrfFetch(endpoint, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(currentResult)
                });
                if (!r.ok) {
                    const e = await r.json().catch(() => ({ error: 'Ошибка сервера' }));
                    alert('Ошибка: ' + (e.error || 'неизвестно'));
                    return;
                }
                const b = await r.blob();
                const cd = r.headers.get('Content-Disposition') || '';
                const mStar = cd.match(/filename\*\s*=\s*UTF-8''([^;]+)/i);
                const mPlain = cd.match(/filename="?([^";]+)"?/i);
                const fname = mStar
                    ? decodeURIComponent(mStar[1])
                    : (mPlain ? mPlain[1] : defaultName);
                root.dl(b, fname);
            } catch (err) {
                alert('Ошибка: ' + err.message);
            } finally {
                btn.disabled = false;
                btn.textContent = origText;
            }
        });
    }

    function initJobs() {
        document.getElementById('analyze-btn')?.addEventListener('click', runAnalysisJob);
        document.getElementById('tnved-select-all')?.addEventListener('click', selectAllTnved);
        document.getElementById('tnved-deselect-all')?.addEventListener('click', deselectAllTnved);
        document.getElementById('ec-rejected-toggle-btn')?.addEventListener('click', toggleEcRejected);
        document.getElementById('fstec-check-btn')?.addEventListener('click', checkFstecUpdates);
        document.getElementById('fstec-modal-check-btn')?.addEventListener('click', checkFstecUpdates);

        _bindDownloadButton('download-btn', '/download_docx', 'report.docx', 'Генерация...');
        _bindDownloadButton('download-voo-btn', '/download_voo_docx', 'Акт_ВОО_открытое_опубликование.docx', 'Формирование...');
        _bindDownloadButton('download-hl-btn', '/download_highlighted', 'highlighted.docx', 'Подготовка...');
        _bindDownloadButton('download-excel-btn', '/download_excel', 'Заключение.xlsx', 'Генерация...');
    }

    root.ECJobs = {
        initJobs,
        displayResult,
        renderTnvedTable,
        renderAiKeywords,
        renderExportControl,
        renderStateSecrets
    };
})(typeof window !== 'undefined' ? window : globalThis);

