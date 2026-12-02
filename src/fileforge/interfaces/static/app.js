"use strict";

const state = {
  file: null,
  targets: [],
  maxMb: 100,
};

const el = {
  fileInput: document.getElementById("file-input"),
  dropzone: document.getElementById("dropzone"),
  panel: document.getElementById("panel"),
  fileName: document.getElementById("file-name"),
  fileMeta: document.getElementById("file-meta"),
  resetBtn: document.getElementById("reset-btn"),
  targetSelect: document.getElementById("target-select"),
  routeHint: document.getElementById("route-hint"),
  firstPageWrap: document.getElementById("first-page-wrap"),
  firstPageOnly: document.getElementById("first-page-only"),
  convertBtn: document.getElementById("convert-btn"),
  status: document.getElementById("status"),
  engineChips: document.getElementById("engine-chips"),
  versionBadge: document.getElementById("version-badge"),
  maxMb: document.getElementById("max-mb"),
};

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function setStatus(message, kind) {
  el.status.textContent = message || "";
  el.status.className = `status ${kind || ""}`.trim();
}

async function readError(response) {
  try {
    const data = await response.json();
    return data.detail || `HTTP ${response.status}`;
  } catch {
    return `HTTP ${response.status}`;
  }
}

function renderEngines(engines) {
  el.engineChips.textContent = "";
  for (const engine of engines) {
    const chip = document.createElement("span");
    chip.className = `chip${engine.available ? "" : " missing"}`;
    const dot = document.createElement("span");
    dot.className = "dot";
    chip.append(dot, document.createTextNode(engine.adapter));
    chip.title = engine.available
      ? `${engine.engine} kurulu`
      : `${engine.engine} eksik — ${engine.install_hint}`;
    el.engineChips.appendChild(chip);
  }
}

async function loadDoctor() {
  try {
    const response = await fetch("/api/doctor");
    if (!response.ok) throw new Error(await readError(response));
    const data = await response.json();
    state.maxMb = data.max_upload_mb;
    el.maxMb.textContent = data.max_upload_mb;
    el.versionBadge.textContent = `v${data.version}`;
    renderEngines(data.engines);
  } catch (error) {
    el.engineChips.innerHTML = '<span class="muted">Motor bilgisi alınamadı</span>';
    setStatus(String(error.message || error), "error");
  }
}

function populateTargets(targets) {
  state.targets = targets;
  el.targetSelect.textContent = "";
  if (!targets.length) {
    const option = document.createElement("option");
    option.textContent = "Ulaşılabilir hedef yok";
    el.targetSelect.appendChild(option);
    el.targetSelect.disabled = true;
    el.convertBtn.disabled = true;
    return;
  }
  for (const target of targets) {
    const option = document.createElement("option");
    option.value = target.format;
    const suffix = target.steps > 1 ? ` · ${target.chain_label}` : "";
    option.textContent = `${target.format.toUpperCase()} · ${target.fidelity}${suffix}`;
    option.disabled = !target.available;
    if (!target.available) {
      option.textContent += ` (motor yok: ${target.missing_engines.join(", ")})`;
    }
    el.targetSelect.appendChild(option);
  }
  const firstAvailable = targets.find((target) => target.available);
  el.targetSelect.disabled = false;
  el.targetSelect.value = firstAvailable ? firstAvailable.format : targets[0].format;
  el.convertBtn.disabled = !firstAvailable;
  updateRouteHint();
}

function updateRouteHint() {
  const selected = state.targets.find((target) => target.format === el.targetSelect.value);
  if (!selected) {
    el.routeHint.textContent = "";
    return;
  }
  el.routeHint.textContent =
    `rota: ${selected.chain_label} · fidelity: ${selected.fidelity} · ` +
    `motor: ${selected.engines.join(", ")}`;
  const hasPdfToPng = selected.chain.some(
    (fmt, index) => fmt === "pdf" && selected.chain[index + 1] === "png"
  );
  el.firstPageWrap.hidden = !hasPdfToPng;
}

function parseDispositionFilename(disposition, fallback) {
  if (!disposition) return fallback;
  const utf8Match = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(disposition);
  if (utf8Match) {
    try {
      return decodeURIComponent(utf8Match[1].trim().replace(/^"|"$/g, ""));
    } catch {
      // Bozuk yüzde kodlaması varsa klasik filename alanına düş.
    }
  }
  const plainMatch = /filename\s*=\s*"([^"]+)"|filename\s*=\s*([^;\s]+)/i.exec(disposition);
  if (plainMatch) {
    return (plainMatch[1] || plainMatch[2]).trim();
  }
  return fallback;
}

async function inspectFile(file) {
  state.file = file;
  el.panel.hidden = false;
  el.fileName.textContent = file.name;
  el.fileMeta.textContent = `${formatBytes(file.size)} · algılanıyor…`;
  el.targetSelect.disabled = true;
  el.convertBtn.disabled = true;
  setStatus("Dosya gerçek formatı inceleniyor…");

  const body = new FormData();
  body.append("file", file, file.name);

  try {
    const response = await fetch("/api/inspect", { method: "POST", body });
    if (!response.ok) throw new Error(await readError(response));
    const data = await response.json();
    el.fileMeta.textContent =
      `${formatBytes(file.size)} · algılanan: ${data.format.toUpperCase()} ` +
      `(${data.mime}, ${data.method})`;
    populateTargets(data.targets);
    setStatus(`${data.targets.length} hedef format bulundu.`, "ok");
  } catch (error) {
    el.targetSelect.textContent = "";
    const option = document.createElement("option");
    option.textContent = "Format algılanamadı";
    el.targetSelect.appendChild(option);
    setStatus(String(error.message || error), "error");
  }
}

async function convertFile() {
  if (!state.file) return;
  const target = el.targetSelect.value;
  if (!target) return;

  el.convertBtn.disabled = true;
  setStatus("Dönüştürülüyor…");

  const body = new FormData();
  body.append("file", state.file, state.file.name);
  body.append("to", target);
  body.append("first_page_only", el.firstPageOnly.checked ? "true" : "false");

  try {
    const response = await fetch("/api/convert", { method: "POST", body });
    if (!response.ok) throw new Error(await readError(response));
    const blob = await response.blob();
    const disposition = response.headers.get("content-disposition") || "";
    const filename = parseDispositionFilename(disposition, `cikti.${target}`);

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setStatus(`Hazır: ${filename} (${formatBytes(blob.size)})`, "ok");
  } catch (error) {
    setStatus(String(error.message || error), "error");
  } finally {
    el.convertBtn.disabled = false;
  }
}

function reset() {
  state.file = null;
  state.targets = [];
  el.fileInput.value = "";
  el.panel.hidden = true;
  el.firstPageWrap.hidden = true;
  el.firstPageOnly.checked = false;
  setStatus("");
}

el.fileInput.addEventListener("change", () => {
  const [file] = el.fileInput.files;
  if (!file) return;
  if (file.size > state.maxMb * 1024 * 1024) {
    setStatus(`Dosya ${state.maxMb} MB sınırını aşıyor`, "error");
    return;
  }
  inspectFile(file);
});

for (const eventName of ["dragenter", "dragover"]) {
  el.dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    el.dropzone.classList.add("dragging");
  });
}

for (const eventName of ["dragleave", "drop"]) {
  el.dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    el.dropzone.classList.remove("dragging");
  });
}

el.dropzone.addEventListener("drop", (event) => {
  const [file] = event.dataTransfer.files;
  if (!file) return;
  if (file.size > state.maxMb * 1024 * 1024) {
    setStatus(`Dosya ${state.maxMb} MB sınırını aşıyor`, "error");
    return;
  }
  inspectFile(file);
});

el.targetSelect.addEventListener("change", updateRouteHint);
el.convertBtn.addEventListener("click", convertFile);
el.resetBtn.addEventListener("click", reset);

loadDoctor();
