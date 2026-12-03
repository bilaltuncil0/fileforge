"use strict";

const OCR_SOURCES = ["pdf", "png", "jpg", "jpeg", "webp", "tiff", "tif", "bmp"];
const OCR_TARGETS = ["txt", "md"];

const state = {
  files: [],
  targets: [],
  maxMb: 100,
  maxFiles: 25,
};

const el = {
  fileInput: document.getElementById("file-input"),
  dropzone: document.getElementById("dropzone"),
  panel: document.getElementById("panel"),
  fileName: document.getElementById("file-name"),
  fileMeta: document.getElementById("file-meta"),
  fileList: document.getElementById("file-list"),
  resetBtn: document.getElementById("reset-btn"),
  targetSelect: document.getElementById("target-select"),
  routeHint: document.getElementById("route-hint"),
  firstPageWrap: document.getElementById("first-page-wrap"),
  firstPageOnly: document.getElementById("first-page-only"),
  ocrWrap: document.getElementById("ocr-wrap"),
  ocrOnly: document.getElementById("ocr-only"),
  convertBtn: document.getElementById("convert-btn"),
  status: document.getElementById("status"),
  engineChips: document.getElementById("engine-chips"),
  versionBadge: document.getElementById("version-badge"),
  maxMb: document.getElementById("max-mb"),
  maxFiles: document.getElementById("max-files"),
};

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function totalBytes() {
  return state.files.reduce((sum, entry) => sum + entry.file.size, 0);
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
    chip.className = engine.available ? "chip" : "chip missing";
    const dot = document.createElement("span");
    dot.className = "dot";
    chip.appendChild(dot);
    chip.appendChild(document.createTextNode(engine.engine));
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
    state.maxFiles = data.max_upload_files || state.maxFiles;
    el.maxMb.textContent = data.max_upload_mb;
    el.maxFiles.textContent = state.maxFiles;
    el.versionBadge.textContent = `v${data.version}`;
    renderEngines(data.engines);
  } catch (error) {
    el.engineChips.innerHTML = '<span class="muted">Motor bilgisi alınamadı</span>';
    setStatus(String(error.message || error), "error");
  }
}

function renderSummary() {
  if (!state.files.length) return;
  if (state.files.length === 1) {
    el.fileName.textContent = state.files[0].file.name;
  } else {
    el.fileName.textContent = `${state.files.length} dosya seçildi`;
  }
  el.fileMeta.textContent =
    `${formatBytes(totalBytes())} · birden çok çıktı otomatik ZIP olarak iner`;
}

function renderFileList() {
  el.fileList.textContent = "";
  state.files.forEach((entry, index) => {
    const item = document.createElement("li");
    item.className = entry.error ? "file-item error" : "file-item";

    const name = document.createElement("span");
    name.className = "file-item-name";
    name.textContent = entry.file.name;

    const meta = document.createElement("span");
    meta.className = "file-item-meta";
    meta.textContent = entry.error
      ? entry.error
      : `${formatBytes(entry.file.size)} · ${entry.format ? entry.format.toUpperCase() : "inceleniyor…"}`;

    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "remove-btn";
    remove.textContent = "×";
    remove.setAttribute("aria-label", `${entry.file.name} dosyasını kaldır`);
    remove.addEventListener("click", () => removeFile(index));

    item.append(name, meta, remove);
    el.fileList.appendChild(item);
  });
  renderSummary();
}

function populateTargets(targets) {
  state.targets = targets;
  el.targetSelect.textContent = "";
  if (!targets.length) {
    const option = document.createElement("option");
    option.textContent = "Tüm dosyalar için ortak hedef yok";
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
    el.targetSelect.appendChild(option);
  }
  el.targetSelect.disabled = false;
  el.targetSelect.value = targets[0].format;
  el.convertBtn.disabled = false;
  updateRouteHint();
}

function updateRouteHint() {
  const selected = state.targets.find((target) => target.format === el.targetSelect.value);
  if (!selected) {
    el.routeHint.textContent = "";
    el.ocrWrap.hidden = true;
    el.ocrOnly.checked = false;
    return;
  }
  el.routeHint.textContent =
    `rota: ${selected.chain_label} · fidelity: ${selected.fidelity} · ` +
    `motor: ${selected.engines.join(", ")}`;
  const hasPdfToPng = state.targets.some((target) =>
    target.chain.some((fmt, index) => fmt === "pdf" && target.chain[index + 1] === "png")
  );
  el.firstPageWrap.hidden = !hasPdfToPng;
  if (!el.firstPageWrap.hidden && !state.files.some((entry) => (entry.format || "") === "pdf")) {
    el.firstPageWrap.hidden = true;
  }

  const ocrRelevant =
    OCR_TARGETS.includes(selected.format) &&
    state.files.some((entry) => OCR_SOURCES.includes((entry.format || "").toLowerCase()));
  el.ocrWrap.hidden = !ocrRelevant;
  if (!ocrRelevant) el.ocrOnly.checked = false;
}

function commonTargets(files) {
  const lists = files.map((entry) => entry.targets || []);
  if (!lists.length) return [];
  const [first, ...rest] = lists;
  return first.filter(
    (target) =>
      target.available &&
      rest.every((list) =>
        list.some((other) => other.format === target.format && other.available)
      )
  );
}

async function inspectEntry(entry) {
  const body = new FormData();
  body.append("file", entry.file, entry.file.name);
  try {
    const response = await fetch("/api/inspect", { method: "POST", body });
    if (!response.ok) throw new Error(await readError(response));
    const data = await response.json();
    entry.format = data.format;
    entry.mime = data.mime;
    entry.targets = data.targets || [];
    entry.error = "";
  } catch (error) {
    entry.format = null;
    entry.targets = [];
    entry.error = String(error.message || error);
  }
}

async function inspectAll() {
  if (!state.files.length) {
    reset();
    return;
  }
  el.panel.hidden = false;
  el.convertBtn.disabled = true;
  el.targetSelect.disabled = true;
  renderFileList();
  setStatus("Dosyaların gerçek formatı inceleniyor…");

  await Promise.all(state.files.map(inspectEntry));
  renderFileList();

  const failed = state.files.filter((entry) => entry.error);
  if (failed.length) {
    state.targets = [];
    el.targetSelect.textContent = "";
    const option = document.createElement("option");
    option.textContent = "Format algılanamadı";
    el.targetSelect.appendChild(option);
    el.targetSelect.disabled = true;
    setStatus(`${failed[0].file.name}: ${failed[0].error}`, "error");
    return;
  }

  const targets = commonTargets(state.files);
  populateTargets(targets);
  const scope = state.files.length > 1 ? `${state.files.length} dosya` : "Dosya";
  setStatus(`${scope} hazır · ${targets.length} ortak hedef`, "ok");
}

function addFiles(incoming) {
  const candidates = Array.from(incoming || []);
  if (!candidates.length) return;

  const known = new Set(state.files.map((entry) => `${entry.file.name}:${entry.file.size}`));
  let skippedSize = 0;
  let skippedDuplicate = 0;
  for (const file of candidates) {
    if (file.size > state.maxMb * 1024 * 1024) {
      skippedSize += 1;
      continue;
    }
    const key = `${file.name}:${file.size}`;
    if (known.has(key)) {
      skippedDuplicate += 1;
      continue;
    }
    known.add(key);
    state.files.push({ file, format: null, targets: [], error: "" });
  }

  let truncated = 0;
  if (state.files.length > state.maxFiles) {
    truncated = state.files.length - state.maxFiles;
    state.files.length = state.maxFiles;
  }

  const problems = [];
  if (skippedSize) problems.push(`${skippedSize} dosya ${state.maxMb} MB sınırını aştı`);
  if (skippedDuplicate) problems.push(`${skippedDuplicate} dosya zaten listede`);
  if (truncated) problems.push(`${truncated} dosya ${state.maxFiles} sınırını aştı`);
  if (problems.length) setStatus(problems.join(" · "), "error");

  if (!state.files.length) {
    el.panel.hidden = true;
    return;
  }
  inspectAll();
}

function removeFile(index) {
  state.files.splice(index, 1);
  if (!state.files.length) {
    reset();
    return;
  }
  inspectAll();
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

async function convertFiles() {
  if (!state.files.length) return;
  const target = el.targetSelect.value;
  if (!target) return;

  el.convertBtn.disabled = true;
  setStatus("Dönüştürülüyor…");

  const body = new FormData();
  for (const entry of state.files) {
    body.append("files", entry.file, entry.file.name);
  }
  body.append("to", target);
  body.append("first_page_only", el.firstPageOnly.checked ? "true" : "false");
  if (el.ocrOnly.checked) body.append("engines", "tesseract");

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
  state.files = [];
  state.targets = [];
  el.fileInput.value = "";
  el.fileList.textContent = "";
  el.fileName.textContent = "";
  el.fileMeta.textContent = "";
  el.panel.hidden = true;
  el.firstPageWrap.hidden = true;
  el.firstPageOnly.checked = false;
  el.ocrWrap.hidden = true;
  el.ocrOnly.checked = false;
  setStatus("");
}

el.fileInput.addEventListener("change", () => {
  addFiles(el.fileInput.files);
  el.fileInput.value = "";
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
  addFiles(event.dataTransfer.files);
});

el.targetSelect.addEventListener("change", updateRouteHint);
el.convertBtn.addEventListener("click", convertFiles);
el.resetBtn.addEventListener("click", reset);

loadDoctor();
