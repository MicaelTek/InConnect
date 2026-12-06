(function () {
  "use strict";

  const CADENCE_MINS = [0, 15, 30, 60, 90, 120, 180, 240];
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

  const SAMPLES = [
    {
      name: "Ana Beatriz Souza",
      role: "Senior Data Engineer · Distributed Systems · Python & Cloud",
      note: "Olá, Ana! Vi sua atuação em Engenharia de Dados e sistemas distribuídos. Também trabalho com Python e cloud — vamos nos conectar para trocar experiências!",
    },
    {
      name: "Lucas Mendes",
      role: "Staff Backend Engineer · Go, Python & Kubernetes",
      note: "Fala, Lucas! Curti sua trajetória com backend distribuído e Kubernetes. Peguei seu perfil na nossa rede de tecnologia — seria ótimo nos conectarmos por aqui!",
    },
    {
      name: "Marina Costa",
      role: "Machine Learning Engineer · LLMs & MLOps",
      note: "Olá, Marina! Muito legal seu trabalho com LLMs e MLOps. Tenho explorado automação com agentes locais em Python — vamos nos conectar para acompanhar seus projetos!",
    },
  ];

  let idx = 0;

  const els = {
    themeBtn: document.getElementById("demo-theme-btn"),
    limit: document.getElementById("sim-limit"),
    limitOut: document.getElementById("sim-limit-readout"),
    cadence: document.getElementById("sim-cadence"),
    cadenceOut: document.getElementById("sim-cadence-readout"),
    cli: document.getElementById("sim-cli"),
    genBtn: document.getElementById("sim-generate"),
    name: document.getElementById("sim-profile-name"),
    role: document.getElementById("sim-profile-role"),
    est: document.getElementById("sim-window-est"),
    note: document.getElementById("sim-note-text"),
    badge: document.getElementById("sim-cli-badge"),
    chars: document.getElementById("sim-char-count"),
  };

  function updateEstimate() {
    const limit = Number(els.limit.value);
    const cadIdx = Number(els.cadence.value);
    const mins = CADENCE_MINS[cadIdx] || 0;
    els.limitOut.textContent =
      limit === 1 ? "1 convite/dia" : limit + " convites/dia";
    els.cadenceOut.textContent = CADENCE_LABELS[cadIdx] || "A cada 1h";

    if (mins === 0) {
      els.est.textContent = "Janela estimada: ~" + Math.max(1, limit) + " min (contínuo)";
    } else {
      const totalHours = ((limit - 1) * mins) / 60;
      els.est.textContent =
        "Janela estimada: ~" + totalHours.toFixed(1).replace(".0", "") + "h ao longo do dia";
    }
  }

  function renderSample() {
    const item = SAMPLES[idx % SAMPLES.length];
    els.name.textContent = item.name;
    els.role.textContent = item.role;
    els.note.textContent = item.note;
    els.badge.textContent = "CLI: " + els.cli.value;
    els.chars.textContent =
      item.note.length + " / 200 (compatível Free & Premium)";
  }

  els.themeBtn.addEventListener("click", function () {
    const cur = document.documentElement.getAttribute("data-theme");
    document.documentElement.setAttribute("data-theme", cur === "light" ? "dark" : "light");
  });

  els.limit.addEventListener("input", updateEstimate);
  els.cadence.addEventListener("input", updateEstimate);
  els.cli.addEventListener("change", renderSample);
  els.genBtn.addEventListener("click", function () {
    idx += 1;
    renderSample();
  });

  updateEstimate();
  renderSample();
})();
