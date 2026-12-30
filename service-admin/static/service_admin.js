(function () {
    "use strict";

    function esc(value) {
        return String(value == null ? "" : value)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function getCsrfToken() {
        var meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") || "" : "";
    }

    var root = document.getElementById("dashboard-root");
    if (!root) {
        return;
    }

    var chartPayload = {};
    try {
        chartPayload = JSON.parse(root.getAttribute("data-charts") || "{}");
    } catch (_err) {
        chartPayload = {};
    }

    var chartsRendered = false;

    function renderHistogram() {
        var canvas = document.getElementById("activityHistogram");
        var box = document.getElementById("histChartRoot");
        if (!canvas || !box) {
            return;
        }
        var labels = chartPayload.histLabels || [];
        var login = chartPayload.histLogin || [];
        var ai = chartPayload.histAi || [];
        var other = chartPayload.histOther || [];
        if (!labels.length) {
            box.textContent = chartPayload.histEmptyHint || "Нет данных.";
            return;
        }
        var width = Math.max(box.clientWidth || 500, 320);
        var height = Math.max(box.clientHeight || 280, 220);
        var dpr = window.devicePixelRatio || 1;
        canvas.width = width * dpr;
        canvas.height = height * dpr;
        var ctx = canvas.getContext("2d");
        if (!ctx) {
            return;
        }
        ctx.scale(dpr, dpr);
        ctx.clearRect(0, 0, width, height);

        var padL = 36;
        var padR = 14;
        var padT = 18;
        var padB = 42;
        var plotW = width - padL - padR;
        var plotH = height - padT - padB;
        var totals = labels.map(function (_, idx) {
            return (login[idx] || 0) + (ai[idx] || 0) + (other[idx] || 0);
        });
        var maxVal = Math.max(1, Math.max.apply(null, totals));

        ctx.strokeStyle = "#cbd5e1";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(padL, padT);
        ctx.lineTo(padL, padT + plotH);
        ctx.lineTo(padL + plotW, padT + plotH);
        ctx.stroke();

        ctx.fillStyle = "#64748b";
        ctx.font = "11px sans-serif";
        ctx.textAlign = "right";
        ctx.fillText(String(maxVal), padL - 6, padT + 8);
        ctx.fillText("0", padL - 6, padT + plotH);

        var step = plotW / labels.length;
        var barW = Math.max(6, Math.min(26, step * 0.6));
        for (var i = 0; i < labels.length; i += 1) {
            var x = padL + i * step + (step - barW) / 2;
            var baseY = padT + plotH;
            var segments = [
                { val: login[i] || 0, color: "#4f46e5" },
                { val: ai[i] || 0, color: "#16a34a" },
                { val: other[i] || 0, color: "#94a3b8" }
            ];
            for (var s = 0; s < segments.length; s += 1) {
                var seg = segments[s];
                if (seg.val <= 0) {
                    continue;
                }
                var h = (seg.val / maxVal) * plotH;
                baseY -= h;
                ctx.fillStyle = seg.color;
                ctx.fillRect(x, baseY, barW, h);
            }
            if (i % 2 === 0 || labels.length <= 7) {
                ctx.fillStyle = "#475569";
                ctx.font = "10px sans-serif";
                ctx.textAlign = "center";
                ctx.fillText(labels[i].slice(0, 5), x + barW / 2, padT + plotH + 16);
            }
        }
    }

    function renderDoughnut() {
        var canvas = document.getElementById("statusChart");
        var box = document.getElementById("pieChartRoot");
        if (!canvas || !box) {
            return;
        }
        var labels = chartPayload.pieLabels || [];
        var data = chartPayload.pieData || [];
        var colors = chartPayload.pieBg || [];
        var sum = data.reduce(function (acc, n) {
            return acc + (Number(n) || 0);
        }, 0);
        if (!labels.length || sum <= 0) {
            box.textContent = "Нет пользователей для диаграммы.";
            return;
        }
        var width = Math.max(box.clientWidth || 280, 220);
        var height = Math.max(box.clientHeight || 280, 220);
        var dpr = window.devicePixelRatio || 1;
        canvas.width = width * dpr;
        canvas.height = height * dpr;
        var ctx = canvas.getContext("2d");
        if (!ctx) {
            return;
        }
        ctx.scale(dpr, dpr);
        ctx.clearRect(0, 0, width, height);

        var cx = width / 2;
        var cy = (height - 44) / 2;
        var r = Math.max(40, Math.min(cx, cy) - 16);
        var angle = -Math.PI / 2;
        for (var i = 0; i < data.length; i += 1) {
            var val = Number(data[i]) || 0;
            if (val <= 0) {
                continue;
            }
            var slice = (val / sum) * Math.PI * 2;
            ctx.beginPath();
            ctx.moveTo(cx, cy);
            ctx.arc(cx, cy, r, angle, angle + slice);
            ctx.closePath();
            ctx.fillStyle = colors[i] || "#64748b";
            ctx.fill();
            angle += slice;
        }
        ctx.beginPath();
        ctx.arc(cx, cy, r * 0.54, 0, Math.PI * 2);
        ctx.fillStyle = "#f8fafc";
        ctx.fill();

        ctx.fillStyle = "#0f172a";
        ctx.font = "bold 14px sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(String(sum), cx, cy + 5);

        ctx.font = "11px sans-serif";
        ctx.textAlign = "left";
        var lx = 10;
        var ly = height - 26;
        for (var j = 0; j < labels.length; j += 1) {
            ctx.fillStyle = colors[j] || "#64748b";
            ctx.fillRect(lx, ly - 8, 9, 9);
            ctx.fillStyle = "#334155";
            var text = labels[j] + " (" + data[j] + ")";
            ctx.fillText(text, lx + 13, ly);
            lx += ctx.measureText(text).width + 24;
            if (lx > width - 80) {
                lx = 10;
                ly += 14;
            }
        }
    }

    function renderCharts() {
        renderHistogram();
        renderDoughnut();
        chartsRendered = true;
    }

    var tabButtons = document.querySelectorAll(".tab-btn");
    var panels = {
        users: document.getElementById("panel-users"),
        pending: document.getElementById("panel-pending"),
        invites: document.getElementById("panel-invites"),
        analytics: document.getElementById("panel-analytics"),
        logs: document.getElementById("panel-logs")
    };

    var ssePaused = false;
    var sseSource = null;

    function activateTab(tabName) {
        tabButtons.forEach(function (btn) {
            btn.classList.toggle("is-active", btn.getAttribute("data-tab") === tabName);
        });
        Object.keys(panels).forEach(function (key) {
            if (panels[key]) {
                panels[key].classList.toggle("is-hidden", key !== tabName);
            }
        });
        if (tabName === "analytics") {
            window.requestAnimationFrame(renderCharts);
        }
        if (tabName === "logs" && !sseSource && !ssePaused) {
            connectSse();
        }
    }

    tabButtons.forEach(function (btn) {
        btn.addEventListener("click", function () {
            activateTab(btn.getAttribute("data-tab"));
        });
    });

    window.addEventListener("resize", function () {
        if (chartsRendered && panels.analytics && !panels.analytics.classList.contains("is-hidden")) {
            renderCharts();
        }
    });

    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
        form.addEventListener("submit", function (ev) {
            var msg = form.getAttribute("data-confirm") || "Подтвердите действие";
            if (!window.confirm(msg)) {
                ev.preventDefault();
            }
        });
    });

    document.querySelectorAll('select[data-auto-submit="true"]').forEach(function (sel) {
        sel.addEventListener("change", function () {
            if (sel.form) {
                sel.form.submit();
            }
        });
    });

    var chartSel = document.getElementById("chart_user");
    var chartFilter = document.getElementById("chartUserFilter");
    if (chartSel && chartFilter) {
        var backupOptions = Array.from(chartSel.options).map(function (o) {
            return { value: o.value, text: o.textContent, selected: o.selected };
        });
        chartFilter.addEventListener("input", function () {
            var q = chartFilter.value.toLowerCase().trim();
            chartSel.innerHTML = "";
            backupOptions.forEach(function (o) {
                if (o.value === "" || !q || o.text.toLowerCase().indexOf(q) !== -1) {
                    var opt = document.createElement("option");
                    opt.value = o.value;
                    opt.textContent = o.text;
                    if (o.selected) {
                        opt.selected = true;
                    }
                    chartSel.appendChild(opt);
                }
            });
        });
    }

    var inviteForm = document.getElementById("invite-create-form");
    var inviteResult = document.getElementById("invite-result");
    var inviteUrlOutput = document.getElementById("invite-url-output");
    var inviteError = document.getElementById("invite-error");
    var inviteCopyBtn = document.getElementById("invite-copy-btn");

    if (inviteForm) {
        inviteForm.addEventListener("submit", function (ev) {
            ev.preventDefault();
            if (inviteError) {
                inviteError.classList.add("is-hidden");
                inviteError.textContent = "";
            }
            var roleEl = document.getElementById("invite-role");
            var hoursEl = document.getElementById("invite-hours");
            var endpoint = root.getAttribute("data-invites-url") || "/admin/invites";
            fetch(endpoint, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": getCsrfToken(),
                    "X-Requested-With": "XMLHttpRequest"
                },
                body: JSON.stringify({
                    role: roleEl ? roleEl.value : "user",
                    expires_hours: hoursEl ? Number(hoursEl.value || 72) : 72
                })
            })
                .then(function (resp) {
                    return resp.json().then(function (data) {
                        return { ok: resp.ok, data: data };
                    });
                })
                .then(function (res) {
                    if (!res.ok || !res.data || !res.data.invite_url) {
                        throw new Error((res.data && res.data.error) || "Не удалось создать приглашение");
                    }
                    if (inviteUrlOutput) {
                        inviteUrlOutput.value = res.data.invite_url;
                    }
                    if (inviteResult) {
                        inviteResult.classList.remove("is-hidden");
                    }
                })
                .catch(function (err) {
                    if (inviteError) {
                        inviteError.textContent = err.message || "Ошибка запроса";
                        inviteError.classList.remove("is-hidden");
                    }
                });
        });
    }

    if (inviteCopyBtn && inviteUrlOutput) {
        inviteCopyBtn.addEventListener("click", function () {
            if (navigator.clipboard && inviteUrlOutput.value) {
                navigator.clipboard.writeText(inviteUrlOutput.value).catch(function () {});
            } else {
                inviteUrlOutput.select();
            }
        });
    }

    var svcSelect = document.getElementById("log-service");
    var lvlSelect = document.getElementById("log-level");
    var jobInput = document.getElementById("log-job-id");
    var reqInput = document.getElementById("log-request-id");
    var qInput = document.getElementById("log-query");
    var applyBtn = document.getElementById("log-apply-btn");
    var toggleBtn = document.getElementById("log-toggle-btn");
    var clearBtn = document.getElementById("log-clear-btn");
    var downloadLink = document.getElementById("log-download-btn");
    var sseStatusBadge = document.getElementById("log-sse-status");
    var logConsole = document.getElementById("log-stream-output");

    function updateDownloadLink() {
        if (!downloadLink || !svcSelect) {
            return;
        }
        var base = root.getAttribute("data-logs-download-url") || "/admin/logs/download";
        downloadLink.setAttribute("href", base + "?service=" + encodeURIComponent(svcSelect.value || "all"));
    }

    function setSseStatus(text, cls) {
        if (!sseStatusBadge) {
            return;
        }
        sseStatusBadge.textContent = text;
        sseStatusBadge.className = "badge " + cls;
    }

    function appendLogEntry(entry) {
        if (!logConsole) {
            return;
        }
        var row = document.createElement("div");
        var level = String(entry.level || "INFO").toUpperCase();
        row.className = "log-line log-level-" + esc(level).replace(/[^A-Z]/g, "");
        var svc = entry.service ? "[" + entry.service + "] " : "";
        row.textContent = svc + String(entry.raw || entry.message || "");
        logConsole.appendChild(row);
        while (logConsole.childNodes.length > 500) {
            logConsole.removeChild(logConsole.firstChild);
        }
        logConsole.scrollTop = logConsole.scrollHeight;
    }

    function disconnectSse() {
        if (sseSource) {
            sseSource.close();
            sseSource = null;
        }
    }

    function buildStreamUrl() {
        var base = root.getAttribute("data-logs-stream-url") || "/admin/logs/stream";
        var params = new URLSearchParams();
        params.set("service", svcSelect ? svcSelect.value || "all" : "all");
        if (lvlSelect && lvlSelect.value) {
            params.set("level", lvlSelect.value);
        }
        if (jobInput && jobInput.value.trim()) {
            params.set("job_id", jobInput.value.trim());
        }
        if (reqInput && reqInput.value.trim()) {
            params.set("request_id", reqInput.value.trim());
        }
        if (qInput && qInput.value.trim()) {
            params.set("q", qInput.value.trim());
        }
        return base + "?" + params.toString();
    }

    function connectSse() {
        disconnectSse();
        updateDownloadLink();
        if (ssePaused || typeof window.EventSource === "undefined") {
            return;
        }
        setSseStatus("Подключение...", "badge-amber");
        sseSource = new window.EventSource(buildStreamUrl());
        sseSource.addEventListener("open", function () {
            setSseStatus("Подключено", "badge-green");
        });
        sseSource.addEventListener("log", function (ev) {
            try {
                var parsed = JSON.parse(ev.data);
                appendLogEntry(parsed);
            } catch (_err) {
                appendLogEntry({ raw: ev.data, level: "INFO" });
            }
        });
        sseSource.addEventListener("heartbeat", function () {
            setSseStatus("Подключено", "badge-green");
        });
        sseSource.addEventListener("error", function () {
            if (!ssePaused) {
                setSseStatus("Переподключение...", "badge-amber");
            }
        });
    }

    if (svcSelect) {
        svcSelect.addEventListener("change", function () {
            updateDownloadLink();
            if (!ssePaused) {
                if (logConsole) {
                    logConsole.textContent = "";
                }
                connectSse();
            }
        });
    }

    if (applyBtn) {
        applyBtn.addEventListener("click", function () {
            if (logConsole) {
                logConsole.textContent = "";
            }
            ssePaused = false;
            if (toggleBtn) {
                toggleBtn.textContent = "Пауза";
            }
            connectSse();
        });
    }

    if (toggleBtn) {
        toggleBtn.addEventListener("click", function () {
            ssePaused = !ssePaused;
            if (ssePaused) {
                disconnectSse();
                toggleBtn.textContent = "Возобновить";
                setSseStatus("Пауза", "badge-slate");
            } else {
                toggleBtn.textContent = "Пауза";
                connectSse();
            }
        });
    }

    if (clearBtn && logConsole) {
        clearBtn.addEventListener("click", function () {
            logConsole.textContent = "";
        });
    }
})();
