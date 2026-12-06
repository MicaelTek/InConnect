(function () {
  "use strict";

  const CADENCE_STEPS = [0, 15, 30, 60, 90, 120, 180, 240];
  const CADENCE_LABELS = [
    "Contínuo (~45s)",
    "A cada 15 min",
    "A cada 30 min",
    "A cada 1h",
    "A cada 1h 30m",
    "A cada 2h",
    "A cada 3h",
    "A cada 4h",
  ];

  const STATUS_LABELS = {
    idle: "Pronto",
    running: "Enviando",
    generating_ai: "IA gerando",
    waiting_cadence: "Em cadência",
    waiting_login: "Aguardando login",
    stopping: "Parando",
  };

  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") || "" : "";

  const els = {
    themeToggle: document.getElementById("theme-toggle"),
    globalLoader: document.getElementById("global-loader"),
    statusPill: document.getElementById("status-pill"),
    statusPillText: document.getElementById("status-pill-text"),
    sentToday: document.getElementById("sent-today"),
    dailyLimitDisplay: document.getElementById("daily-limit-display"),
    statusMessage: document.getElementById("status-message"),
    countdownLabel: document.getElementById("countdown-label"),
    progressFill: document.getElementById("progress-fill"),
    btnStart: document.getElementById("btn-start"),
    btnStartLabel: document.getElementById("btn-start-label"),
    startSpinner: document.getElementById("start-spinner"),
    btnStop: document.getElementById("btn-stop"),
    tabSheet: document.getElementById("tab-sheet"),
    tabCsv: document.getElementById("tab-csv"),
    panelSheet: document.getElementById("panel-sheet"),
    panelCsv: document.getElementById("panel-csv"),
    sheetUrlInput: document.getElementById("sheet-url-input"),
    btnSyncSheet: document.getElementById("btn-sync-sheet"),
    syncSpinner: document.getElementById("sync-spinner"),
    csvNameLabel: document.getElementById("csv-name-label"),
    btnPickCsv: document.getElementById("btn-pick-csv"),
    queueError: document.getElementById("queue-error"),
    statPending: document.getElementById("stat-pending"),
    statProcessed: document.getElementById("stat-processed"),
    statInvalid: document.getElementById("stat-invalid"),
    sliderLimit: document.getElementById("slider-limit"),
    sliderLimitValue: document.getElementById("slider-limit-value"),
    sliderCadence: document.getElementById("slider-cadence"),
    sliderCadenceValue: document.getElementById("slider-cadence-value"),
    toggleNote: document.getElementById("toggle-note"),
    noteControls: document.getElementById("note-controls"),
    aiProviderSelect: document.getElementById("ai-provider-select"),
    aiContextInput: document.getElementById("ai-context-input"),
    togglePersonalize: document.getElementById("toggle-personalize"),
    toggleFallbackNoNote: document.getElementById("toggle-fallback-no-note"),
    btnGenerateAi: document.getElementById("btn-generate-ai"),
    aiSpinner: document.getElementById("ai-spinner"),
    templateTextarea: document.getElementById("template-textarea"),
    charCount: document.getElementById("char-count"),
    tabQueue: document.getElementById("tab-queue"),
    tabLogs: document.getElementById("tab-logs"),
    queueList: document.getElementById("queue-list"),
    logList: document.getElementById("log-list"),
    toastRegion: document.getElementById("toast-region"),
  };

  let lastState = null;
  let nextDispatchEpoch = null;
  let busyOps = 0;
  let saveTimer = null;

  function setBusy(delta) {
    busyOps = Math.max(0, busyOps + delta);
    const active =
      busyOps > 0 ||
      (lastState && (lastState.status === "running" || lastState.status === "generating_ai"));
    els.globalLoader.classList.toggle("active", Boolean(active));
  }

  function showToast(message, isError) {
    const item = document.createElement("div");
    item.className = isError ? "toast error" : "toast";
    item.textContent = message;
    els.toastRegion.appendChild(item);
    window.setTimeout(function () {
      item.remove();
    }, 3400);
  }

  async function apiGet(path) {
    const res = await fetch(path, {
      method: "GET",
      credentials: "same-origin",
      cache: "no-store",
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || "Falha ao consultar estado.");
    }
    return data;
  }

  async function apiPost(path, payload) {
    const res = await fetch(path, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify(payload || {}),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || "Erro na operação.");
    }
    return data;
  }

  function updateSliderVisual(slider) {
    const min = Number(slider.min);
    const max = Number(slider.max);
    const val = Number(slider.value);
    const pct = max > min ? ((val - min) / (max - min)) * 100 : 0;
    slider.style.background =
      "linear-gradient(to right, var(--accent) 0%, var(--accent) " +
      pct +
      "%, var(--track-bg) " +
      pct +
      "%, var(--track-bg) 100%)";
  }

  function applyTheme(theme) {
    const normalized = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", normalized);
  }

  function setSourceMode(mode) {
    const isSheet = mode !== "csv";
    els.tabSheet.classList.toggle("active", isSheet);
    els.tabCsv.classList.toggle("active", !isSheet);
    els.panelSheet.classList.toggle("hidden", !isSheet);
    els.panelCsv.classList.toggle("hidden", isSheet);
  }

  function updateCharCounter() {
    const len = els.templateTextarea.value.length;
    els.charCount.textContent =
      len > 200 ? len + " / 300 (acima do limite 200 Free)" : len + " / 200 (Free)";
    els.charCount.classList.toggle("log-warning", len > 200);
  }

  function renderProviders(providers, selectedId) {
    if (document.activeElement === els.aiProviderSelect) {
      return;
    }
    els.aiProviderSelect.replaceChildren();
    providers.forEach(function (prov) {
      const opt = document.createElement("option");
      opt.value = prov.id;
      opt.textContent = prov.installed
        ? prov.label
        : prov.label + " (não instalada)";
      opt.disabled = !prov.installed;
      if (prov.id === selectedId) {
        opt.selected = true;
      }
      els.aiProviderSelect.appendChild(opt);
    });
  }

  function renderQueue(preview) {
    els.queueList.replaceChildren();
    if (!preview || preview.length === 0) {
      const empty = document.createElement("li");
      empty.className = "list-empty";
      empty.textContent = "Nenhum perfil pendente na fila.";
      els.queueList.appendChild(empty);
      return;
    }

    preview.forEach(function (item, idx) {
      const li = document.createElement("li");
      const nameSpan = document.createElement("span");
      nameSpan.className = "list-primary";
      nameSpan.textContent = String(idx + 1) + ". " + (item.nome || "(sem nome)");

      const slugSpan = document.createElement("span");
      slugSpan.className = "list-secondary";
      const parts = String(item.url || "").split("/in/");
      slugSpan.textContent = parts.length > 1 ? "/in/" + parts[1].replace(/\/$/, "") : "";

      li.appendChild(nameSpan);
      li.appendChild(slugSpan);
      els.queueList.appendChild(li);
    });
  }

  function renderLogs(logs) {
    els.logList.replaceChildren();
    if (!logs || logs.length === 0) {
      const empty = document.createElement("li");
      empty.className = "list-empty";
      empty.textContent = "Nenhuma atividade registrada nesta sessão.";
      els.logList.appendChild(empty);
      return;
    }

    logs.forEach(function (entry) {
      const li = document.createElement("li");
      const msg = document.createElement("span");
      msg.className = "list-primary";
      if (entry.level === "error") {
        msg.classList.add("log-error");
      } else if (entry.level === "warning") {
        msg.classList.add("log-warning");
      }
      msg.textContent = entry.message || "";

      const ts = document.createElement("span");
      ts.className = "list-secondary";
      ts.textContent = entry.time || "";

      li.appendChild(msg);
      li.appendChild(ts);
      els.logList.appendChild(li);
    });
  }

  function renderState(state) {
    lastState = state;
    const cfg = state.settings || {};
    const queue = state.queue || {};

    applyTheme(cfg.theme || "dark");
    setSourceMode(cfg.source_mode || "sheet");

    const status = state.status || "idle";
    els.statusPill.setAttribute("data-state", status);
    els.statusPillText.textContent = STATUS_LABELS[status] || status;
    els.statusMessage.textContent = state.status_message || "Pronto";

    const sentToday = Number(queue.sent_today || 0);
    const limit = Number(cfg.daily_limit || 10);
    els.sentToday.textContent = String(sentToday);
    els.dailyLimitDisplay.textContent = String(limit);
    const pct = Math.min(100, Math.round((sentToday / Math.max(1, limit)) * 100));
    els.progressFill.style.width = pct + "%";

    const isRunning = Boolean(state.running);
    els.btnStart.disabled = isRunning;
    els.btnStop.disabled = !isRunning;
    els.startSpinner.classList.toggle("hidden", !isRunning);
    els.btnStartLabel.textContent = isRunning ? "Em execução..." : "Iniciar envios";

    nextDispatchEpoch = state.next_dispatch_epoch || null;
    updateCountdown();

    if (document.activeElement !== els.sheetUrlInput) {
      els.sheetUrlInput.value = cfg.sheet_url || "";
    }
    els.csvNameLabel.textContent = queue.csv_name || cfg.csv_path || "Nenhuma planilha";

    if (queue.error) {
      els.queueError.textContent = queue.error;
      els.queueError.classList.remove("hidden");
    } else {
      els.queueError.classList.add("hidden");
    }

    els.statPending.textContent = String(queue.pendentes || 0);
    els.statProcessed.textContent = String(queue.ja_processados || 0);
    els.statInvalid.textContent = String(
      Number(queue.invalidos || 0) + Number(queue.duplicados_planilha || 0)
    );

    if (document.activeElement !== els.sliderLimit) {
      els.sliderLimit.value = String(limit);
      els.sliderLimitValue.textContent =
        limit === 1 ? "1 convite" : limit + " convites";
      updateSliderVisual(els.sliderLimit);
    }

    const cadIdx = Math.max(0, CADENCE_STEPS.indexOf(Number(cfg.cadence_minutes || 0)));
    if (document.activeElement !== els.sliderCadence) {
      els.sliderCadence.value = String(cadIdx);
      els.sliderCadenceValue.textContent = CADENCE_LABELS[cadIdx] || "A cada 1h";
      updateSliderVisual(els.sliderCadence);
    }

    els.toggleNote.checked = Boolean(cfg.enviar_nota);
    els.noteControls.classList.toggle("dimmed", !cfg.enviar_nota);

    renderProviders(state.providers || [], cfg.ai_provider || "none");
    els.togglePersonalize.checked = Boolean(cfg.ai_personalize_each);
    els.toggleFallbackNoNote.checked = Boolean(cfg.fallback_sem_nota);
    els.btnGenerateAi.disabled = (cfg.ai_provider || "none") === "none";

    if (document.activeElement !== els.aiContextInput) {
      els.aiContextInput.value = cfg.ai_context || "";
    }
    if (document.activeElement !== els.templateTextarea) {
      els.templateTextarea.value = cfg.mensagem_template || "";
      updateCharCounter();
    }

    renderQueue(queue.preview || []);
    renderLogs(state.logs || []);
    setBusy(0);
  }

  function updateCountdown() {
    if (!nextDispatchEpoch) {
      els.countdownLabel.classList.add("hidden");
      return;
    }
    const remaining = Math.max(0, Math.floor(nextDispatchEpoch - Date.now() / 1000));
    if (remaining <= 0) {
      els.countdownLabel.classList.add("hidden");
      return;
    }
    const hrs = Math.floor(remaining / 3600);
    const mins = Math.floor((remaining % 3600) / 60);
    const secs = remaining % 60;
    const pad = function (n) {
      return String(n).padStart(2, "0");
    };
    const formatted =
      hrs > 0
        ? pad(hrs) + "h " + pad(mins) + "m " + pad(secs) + "s"
        : pad(mins) + "m " + pad(secs) + "s";
    els.countdownLabel.textContent = "Próximo disparo em " + formatted;
    els.countdownLabel.classList.remove("hidden");
  }

  function scheduleSave(patch) {
    if (saveTimer) {
      window.clearTimeout(saveTimer);
    }
    saveTimer = window.setTimeout(async function () {
      try {
        const res = await apiPost("/api/settings", patch);
        if (res.state) {
          renderState(res.state);
        }
      } catch (err) {
        showToast(err.message, true);
      }
    }, 260);
  }

  function bindEvents() {
    els.themeToggle.addEventListener("click", function () {
      const current = document.documentElement.getAttribute("data-theme");
      const next = current === "light" ? "dark" : "light";
      applyTheme(next);
      scheduleSave({ theme: next });
    });

    els.tabSheet.addEventListener("click", function () {
      setSourceMode("sheet");
      scheduleSave({ source_mode: "sheet" });
    });

    els.tabCsv.addEventListener("click", function () {
      setSourceMode("csv");
      scheduleSave({ source_mode: "csv" });
    });

    els.btnSyncSheet.addEventListener("click", async function () {
      setBusy(1);
      els.btnSyncSheet.disabled = true;
      els.syncSpinner.classList.remove("hidden");
      try {
        const res = await apiPost("/api/sync-sheet", {
          sheet_url: els.sheetUrlInput.value.trim(),
        });
        renderState(res.state);
        showToast("Planilha sincronizada com sucesso.", false);
      } catch (err) {
        showToast(err.message, true);
      } finally {
        els.btnSyncSheet.disabled = false;
        els.syncSpinner.classList.add("hidden");
        setBusy(-1);
      }
    });

    els.btnPickCsv.addEventListener("click", async function () {
      setBusy(1);
      try {
        const res = await apiPost("/api/pick-csv", {});
        renderState(res.state);
        if (!res.cancelled) {
          showToast("CSV carregado com sucesso.", false);
        }
      } catch (err) {
        showToast(err.message, true);
      } finally {
        setBusy(-1);
      }
    });

    els.sliderLimit.addEventListener("input", function () {
      const val = Number(els.sliderLimit.value);
      els.sliderLimitValue.textContent =
        val === 1 ? "1 convite" : val + " convites";
      els.dailyLimitDisplay.textContent = String(val);
      updateSliderVisual(els.sliderLimit);
    });

    els.sliderLimit.addEventListener("change", function () {
      scheduleSave({ daily_limit: Number(els.sliderLimit.value) });
    });

    els.sliderCadence.addEventListener("input", function () {
      const idx = Number(els.sliderCadence.value);
      els.sliderCadenceValue.textContent = CADENCE_LABELS[idx] || "A cada 1h";
      updateSliderVisual(els.sliderCadence);
    });

    els.sliderCadence.addEventListener("change", function () {
      const idx = Number(els.sliderCadence.value);
      scheduleSave({ cadence_minutes: CADENCE_STEPS[idx] || 0 });
    });

    els.toggleNote.addEventListener("change", function () {
      const checked = els.toggleNote.checked;
      els.noteControls.classList.toggle("dimmed", !checked);
      scheduleSave({ enviar_nota: checked });
    });

    els.aiProviderSelect.addEventListener("change", function () {
      const pid = els.aiProviderSelect.value;
      els.btnGenerateAi.disabled = pid === "none";
      scheduleSave({ ai_provider: pid });
    });

    els.togglePersonalize.addEventListener("change", function () {
      scheduleSave({ ai_personalize_each: els.togglePersonalize.checked });
    });

    els.toggleFallbackNoNote.addEventListener("change", function () {
      scheduleSave({ fallback_sem_nota: els.toggleFallbackNoNote.checked });
    });

    els.aiContextInput.addEventListener("change", function () {
      scheduleSave({ ai_context: els.aiContextInput.value.trim() });
    });

    els.templateTextarea.addEventListener("input", updateCharCounter);
    els.templateTextarea.addEventListener("change", function () {
      scheduleSave({ mensagem_template: els.templateTextarea.value.trim() });
    });

    els.btnGenerateAi.addEventListener("click", async function () {
      const pid = els.aiProviderSelect.value;
      if (!pid || pid === "none") {
        showToast("Selecione uma CLI de IA instalada.", true);
        return;
      }
      setBusy(1);
      els.btnGenerateAi.disabled = true;
      els.aiSpinner.classList.remove("hidden");
      try {
        const res = await apiPost("/api/generate-template", {
          ai_provider: pid,
          ai_context: els.aiContextInput.value.trim(),
        });
        if (res.template) {
          els.templateTextarea.value = res.template;
          updateCharCounter();
        }
        if (res.state) {
          renderState(res.state);
        }
        showToast("Frase gerada com " + pid + ".", false);
      } catch (err) {
        showToast(err.message, true);
      } finally {
        els.btnGenerateAi.disabled = els.aiProviderSelect.value === "none";
        els.aiSpinner.classList.add("hidden");
        setBusy(-1);
      }
    });

    els.btnStart.addEventListener("click", async function () {
      setBusy(1);
      try {
        const res = await apiPost("/api/start", {});
        renderState(res.state);
      } catch (err) {
        showToast(err.message, true);
      } finally {
        setBusy(-1);
      }
    });

    els.btnStop.addEventListener("click", async function () {
      try {
        const res = await apiPost("/api/stop", {});
        renderState(res.state);
        showToast("Parando fila com segurança...", false);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    els.tabQueue.addEventListener("click", function () {
      els.tabQueue.classList.add("active");
      els.tabLogs.classList.remove("active");
      els.queueList.classList.remove("hidden");
      els.logList.classList.add("hidden");
    });

    els.tabLogs.addEventListener("click", function () {
      els.tabLogs.classList.add("active");
      els.tabQueue.classList.remove("active");
      els.logList.classList.remove("hidden");
      els.queueList.classList.add("hidden");
    });
  }

  async function pollLoop() {
    try {
      const state = await apiGet("/api/state");
      renderState(state);
    } catch (_err) {
      // Silencioso durante reconexão local
    }
    const interval = lastState && lastState.running ? 2000 : 4000;
    window.setTimeout(pollLoop, interval);
  }

  bindEvents();
  window.setInterval(updateCountdown, 1000);
  pollLoop();
})();
