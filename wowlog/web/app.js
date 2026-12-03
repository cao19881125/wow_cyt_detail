const PALETTE = [
  "#a970ff",
  "#7cc36b",
  "#f06292",
  "#4fc3f7",
  "#ffb74d",
  "#9ccc65",
  "#ba68c8",
  "#4db6ac",
  "#e57373",
  "#ffd54f",
  "#64b5f6",
  "#ff8a65",
];

const state = {
  report: null,
  pending: null,
  currentRecord: null,
  scope: "all",
  summary: null,
  requestId: 0,
};

const content = document.getElementById("content");
const fileName = document.getElementById("file-name");
const scopeButtons = Array.from(document.querySelectorAll(".scope-btn"));
const fightSelect = document.getElementById("fight-select");
const damageTooltip = document.getElementById("damage-tooltip");
const historySelect = document.getElementById("history-select");
const scopeRow = document.getElementById("scope-row");
const deleteButton = document.getElementById("delete-record");
const deleteConfirm = document.getElementById("delete-confirm");
const deleteConfirmText = document.getElementById("delete-confirm-text");
const deleteError = document.getElementById("delete-error");
const confirmDeleteButton = document.getElementById("confirm-delete");
const cancelDeleteButton = document.getElementById("cancel-delete");
const pickButton = document.getElementById("pick-file");
const fileInput = document.getElementById("log-file");
let scopeControlsWired = false;
let uploading = false;

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => {
    const replacements = {
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    };
    return replacements[char];
  });
}

async function getJson(url) {
  const response = await fetch(url, { cache: "no-store" });
  const text = await response.text();
  let data;
  try {
    data = JSON.parse(text);
  } catch (error) {
    throw new Error(`HTTP ${response.status}`);
  }
  if (!response.ok) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
}

function formatAmount(value) {
  const number = Number(value) || 0;
  const absolute = Math.abs(number);
  if (absolute >= 1e8) return `${(number / 1e8).toFixed(2)}亿`;
  if (absolute >= 1e6) return `${(number / 1e6).toFixed(2)}百万`;
  if (absolute >= 1e4) return `${(number / 1e4).toFixed(1)}万`;
  if (absolute >= 1e3) return `${(number / 1e3).toFixed(1)}千`;
  return Math.round(number).toLocaleString("zh-CN");
}

function formatDps(value) {
  return (Number(value) || 0).toFixed(1);
}

function formatPct(value) {
  return `${((Number(value) || 0) * 100).toFixed(2)}%`;
}

function formatCrit(value) {
  return value === null || value === undefined ? "-" : `${Number(value).toFixed(2)}%`;
}

function formatAvg(value) {
  return value === null || value === undefined ? "-" : formatAmount(value);
}

function formatDuration(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function amountCell(value, share, maxValue, color, title, critTotal = null) {
  const width = Math.max(0, Math.min(100, (value / Math.max(maxValue, 1)) * 100));
  let bar;
  if (critTotal === null) {
    bar = `<div class="bar" style="width:${width}%;background:${color}"></div>`;
  } else {
    const crit = Math.max(0, Math.min(value, critTotal));
    const normal = Math.max(value - crit, 0);
    const critWidth = value > 0 ? (crit / value) * 100 : 0;
    const normalWidth = value > 0 ? (normal / value) * 100 : 0;
    bar = `<div class="bar" style="width:${width}%">
      <div class="bar-normal" style="width:${normalWidth}%"></div>
      <div class="bar-crit" style="width:${critWidth}%"></div>
    </div>`;
  }
  return `
    <td class="amount-cell">
      <div class="amount-inner">
        <span class="amount-share">${formatPct(share)}</span>
        <div class="bar-track">${bar}</div>
        <span class="amount-text" title="${title}">${formatAmount(value)}</span>
      </div>
    </td>`;
}

function hideDamageTooltip() {
  if (damageTooltip) damageTooltip.hidden = true;
}

function damageTooltipRow(label, breakdown, swatchClass) {
  const data = breakdown || {};
  return `
    <tr>
      <td class="tooltip-type">
        <span class="damage-swatch ${swatchClass}"></span>${label}
      </td>
      <td class="num">${formatAmount(data.total || 0)}</td>
      <td class="num">${formatPct((data.pct || 0) / 100)}</td>
      <td class="num">${formatAvg(data.min_hit)}</td>
      <td class="num">${formatAvg(data.max_hit)}</td>
      <td class="num">${formatAvg(data.avg_hit)}</td>
    </tr>`;
}

function renderDamageTooltip(spell) {
  damageTooltip.innerHTML = `
    <table class="damage-tooltip-table">
      <thead>
        <tr>
          <th>类型</th><th class="num">伤害量</th><th class="num">百分比</th>
          <th class="num">最小</th><th class="num">最大</th><th class="num">平均</th>
        </tr>
      </thead>
      <tbody>
        ${damageTooltipRow("普通伤害", spell.normal, "damage-swatch-normal")}
        ${damageTooltipRow("暴击伤害", spell.crit, "damage-swatch-crit")}
      </tbody>
    </table>`;
}

function positionDamageTooltip(event) {
  if (!damageTooltip) return;
  const gap = 14;
  damageTooltip.hidden = false;
  const rect = damageTooltip.getBoundingClientRect();
  let left = event.clientX + gap;
  let top = event.clientY + gap;
  if (left + rect.width > window.innerWidth - 8) {
    left = event.clientX - rect.width - gap;
  }
  if (top + rect.height > window.innerHeight - 8) {
    top = event.clientY - rect.height - gap;
  }
  damageTooltip.style.left = `${Math.max(8, left)}px`;
  damageTooltip.style.top = `${Math.max(8, top)}px`;
}

function showDamageTooltip(event, spell) {
  if (!damageTooltip) return;
  renderDamageTooltip(spell);
  positionDamageTooltip(event);
}

function wireSpellTooltips(spells) {
  const rows = content.querySelectorAll(".spell-table tbody tr");
  rows.forEach((row, index) => {
    const bar = row.querySelector(".bar-track");
    if (!bar || !spells[index]) return;
    const spell = spells[index];
    bar.addEventListener("mouseenter", (event) => showDamageTooltip(event, spell));
    bar.addEventListener("mousemove", positionDamageTooltip);
    bar.addEventListener("mouseleave", hideDamageTooltip);
  });
}

function showError(error) {
  hideDamageTooltip();
  content.innerHTML = `<div class="state error">加载失败：${escapeHtml(error.message || error)}</div>`;
  setScopeRowVisible(Boolean(state.report && state.report.file));
}

function showEmpty(message) {
  hideDamageTooltip();
  content.innerHTML = `<div class="state">${escapeHtml(message)}</div>`;
  setScopeRowVisible(Boolean(state.report && state.report.file));
}

function updateScopeUi() {
  for (const button of scopeButtons) {
    button.classList.toggle("active", button.dataset.scope === state.scope);
  }
  fightSelect.value = state.scope.startsWith("fight:") ? state.scope : "";
}

function wireScopeControls() {
  if (scopeControlsWired) return;
  scopeControlsWired = true;
  for (const button of scopeButtons) {
    button.addEventListener("click", () => selectScope(button.dataset.scope));
  }
  fightSelect.addEventListener("change", () => {
    if (fightSelect.value) {
      selectScope(fightSelect.value);
    } else {
      updateScopeUi();
    }
  });
}

function setScopeControlsEnabled(enabled) {
  for (const button of scopeButtons) button.disabled = !enabled;
  fightSelect.disabled = !enabled;
}

function setScopeRowVisible(visible) {
  scopeRow.hidden = !visible;
  updateRecordControls();
}

function updateRecordControls() {
  deleteButton.hidden = !state.currentRecord;
  if (state.currentRecord) {
    const id = state.currentRecord.id;
    const exists = Array.from(historySelect.options).some(
      (option) => option.value === id,
    );
    if (exists) historySelect.value = id;
  }
}

async function loadHistoryList(selectedId) {
  try {
    const data = await getJson("/api/history");
    while (historySelect.options.length > 1) historySelect.remove(1);
    for (const record of data.records || []) {
      const option = document.createElement("option");
      option.value = record.id;
      option.textContent = record.name;
      historySelect.appendChild(option);
    }
    if (selectedId) {
      historySelect.value = selectedId;
    } else if (state.currentRecord) {
      historySelect.value = state.currentRecord.id;
    }
  } catch (error) {
    // 历史记录不可用时不影响当前查看。
  }
}

function applyReport(report, fallbackName = "") {
  state.pending = null;
  state.report = report;
  state.currentRecord = report.record || null;
  state.summary = null;
  state.scope = "all";
  const name = state.currentRecord
    ? state.currentRecord.name
    : report.file || fallbackName;
  fileName.textContent = name || "";
  populateFightScopes();
  updateScopeUi();
  setScopeControlsEnabled(true);
  setScopeRowVisible(true);
}

async function loadHistoryRecord(recordId) {
  if (!recordId || uploading) return;
  hideDamageTooltip();
  const requestId = ++state.requestId;
  content.innerHTML = '<div class="state">加载历史战斗...</div>';
  try {
    const report = await postJson("/api/history/load", { id: recordId });
    if (requestId !== state.requestId) return;
    if (!isReportPayload(report) || !report.record) {
      throw new Error("服务器返回了无效的历史战斗");
    }
    applyReport(report, report.file);
    if (report.fight_count === 0) {
      showEmpty("未找到副本战斗");
      return;
    }
    await selectScope("all");
  } catch (error) {
    if (requestId !== state.requestId) return;
    historySelect.value = state.currentRecord ? state.currentRecord.id : "";
    showError(error);
  }
}

function openDeleteConfirm() {
  if (!state.currentRecord) return;
  deleteConfirmText.textContent = `确定删除战斗记录「${state.currentRecord.name}」吗？删除后无法恢复。`;
  deleteError.hidden = true;
  deleteConfirm.hidden = false;
  confirmDeleteButton.disabled = false;
  confirmDeleteButton.textContent = "确认删除";
}

function closeDeleteConfirm() {
  deleteConfirm.hidden = true;
}

async function deleteCurrentRecord() {
  const record = state.currentRecord;
  if (!record) return;
  confirmDeleteButton.disabled = true;
  confirmDeleteButton.textContent = "删除中...";
  try {
    await postJson("/api/history/delete", { id: record.id });
    closeDeleteConfirm();
    state.report = null;
    state.pending = null;
    state.summary = null;
    state.currentRecord = null;
    fileName.textContent = "";
    setScopeControlsEnabled(false);
    setScopeRowVisible(false);
    historySelect.value = "";
    await loadHistoryList();
    showEmpty("请选择日志文件或历史战斗");
  } catch (error) {
    deleteError.hidden = false;
    deleteError.textContent = `删除失败：${error.message || error}`;
  } finally {
    confirmDeleteButton.disabled = false;
    confirmDeleteButton.textContent = "确认删除";
  }
}

function wireHistoryControls() {
  historySelect.addEventListener("change", () =>
    loadHistoryRecord(historySelect.value),
  );
  deleteButton.addEventListener("click", openDeleteConfirm);
  cancelDeleteButton.addEventListener("click", closeDeleteConfirm);
  confirmDeleteButton.addEventListener("click", deleteCurrentRecord);
  deleteConfirm.addEventListener("click", (event) => {
    if (event.target === deleteConfirm) closeDeleteConfirm();
  });
}

function wireFilePicker() {
  pickButton.addEventListener("click", () => {
    if (!uploading) fileInput.click();
  });
  fileInput.addEventListener("change", () => {
    const file = fileInput.files && fileInput.files[0];
    fileInput.value = "";
    if (file && !uploading) uploadLog(file);
  });
}

function formatBytes(value) {
  const bytes = Math.max(0, Number(value) || 0);
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${Math.round(bytes)} B`;
}

function renderUploadProgress(file) {
  content.innerHTML = `
    <div class="upload-progress">
      <div class="upload-progress-row">
        <span>正在上传：${escapeHtml(file.name)}</span>
        <span id="upload-progress-text">0.0%（0 B / ${formatBytes(file.size)}）</span>
      </div>
      <div class="upload-progress-track" id="upload-progress-track"
           role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
        <div class="upload-progress-bar" id="upload-progress-bar"></div>
      </div>
    </div>`;
}

function updateUploadProgress(loaded, total) {
  const bar = document.getElementById("upload-progress-bar");
  const label = document.getElementById("upload-progress-text");
  const track = document.getElementById("upload-progress-track");
  if (!bar || !label) return;
  const percentage = total > 0 ? Math.min(100, (loaded / total) * 100) : 0;
  bar.style.width = `${percentage}%`;
  label.textContent = `${percentage.toFixed(1)}%（${formatBytes(loaded)} / ${formatBytes(total)}）`;
  if (track) track.setAttribute("aria-valuenow", percentage.toFixed(1));
}

function markUploadParsing(file) {
  const bar = document.getElementById("upload-progress-bar");
  const label = document.getElementById("upload-progress-text");
  const track = document.getElementById("upload-progress-track");
  if (bar) bar.style.width = "100%";
  if (track) track.setAttribute("aria-valuenow", "100");
  if (label) {
    label.textContent = `上传完成（${formatBytes(file.size)}），正在解析日志...`;
  }
}

function isReportPayload(report) {
  return Boolean(
    report &&
      typeof report === "object" &&
      Array.isArray(report.scopes) &&
      typeof report.fight_count === "number",
  );
}

function isSelectionPayload(selection) {
  return Boolean(
    selection &&
      typeof selection === "object" &&
      typeof selection.file === "string" &&
      Array.isArray(selection.bosses) &&
      selection.trash &&
      typeof selection.trash === "object",
  );
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const text = await response.text();
  let data;
  try {
    data = JSON.parse(text);
  } catch (error) {
    throw new Error(`HTTP ${response.status}`);
  }
  if (!response.ok) {
    throw new Error((data && data.error) || `HTTP ${response.status}`);
  }
  return data;
}

function renderFightSelection(selection) {
  hideDamageTooltip();
  state.pending = selection;
  state.summary = null;
  fileName.textContent = selection.file || "";
  setScopeControlsEnabled(false);
  setScopeRowVisible(false);

  const bossRows = selection.bosses
    .map(
      (boss) => `
        <tr>
          <td class="check-col">
            <input type="checkbox" class="fight-checkbox" value="${boss.fight_id}"
                   checked aria-label="选择 ${escapeHtml(boss.name)}">
          </td>
          <td class="fight-name">${escapeHtml(boss.name)}</td>
          <td class="fight-time">${escapeHtml(boss.start_text)}</td>
          <td class="num">${formatDuration(boss.duration)}</td>
        </tr>`,
    )
    .join("");

  content.innerHTML = `
    <section class="fight-select">
      <div class="record-name-row">
        <label for="record-name">战斗记录名称</label>
        <input type="text" id="record-name" maxlength="200"
               value="${escapeHtml(selection.suggested_name || selection.file || "")}">
      </div>
      <div class="fight-select-head">
        <h2>选择要导入的战斗</h2>
        <p>${escapeHtml(selection.file)} · 共 ${selection.bosses.length} 个首领 / ${selection.trash.fight_count} 场小怪</p>
      </div>
      <div class="table-wrap">
        <table class="data-table fight-select-table">
          <thead>
            <tr>
              <th class="check-col"><input type="checkbox" id="select-all-fights" checked aria-label="全选首领战"></th>
              <th>首领</th>
              <th>战斗时间（北京时间）</th>
              <th class="num">时长</th>
            </tr>
          </thead>
          <tbody>
            ${bossRows}
            <tr class="trash-row">
              <td class="check-col">
                <input type="checkbox" checked disabled title="小怪战斗始终导入" aria-label="小怪战斗始终导入">
              </td>
              <td class="fight-name">小怪战斗（${selection.trash.fight_count} 场）</td>
              <td class="fight-time">—</td>
              <td class="num">${formatDuration(selection.trash.duration)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div id="import-error" class="inline-error" hidden></div>
      <div class="fight-select-actions">
        <span id="fight-select-count"></span>
        <button type="button" id="import-fights" class="import-btn">导入</button>
      </div>
    </section>`;

  wireFightSelection(selection);
}

function wireFightSelection(selection) {
  const selectAll = document.getElementById("select-all-fights");
  const boxes = Array.from(document.querySelectorAll(".fight-checkbox"));
  const count = document.getElementById("fight-select-count");
  const importButton = document.getElementById("import-fights");

  const update = () => {
    const checked = boxes.filter((box) => box.checked).length;
    selectAll.checked = boxes.length > 0 && checked === boxes.length;
    selectAll.indeterminate = checked > 0 && checked < boxes.length;
    selectAll.disabled = boxes.length === 0;
    count.textContent = boxes.length
      ? `已选择 ${checked} / ${boxes.length} 个首领 + 小怪战斗`
      : "仅导入小怪战斗";
  };

  selectAll.addEventListener("change", () => {
    for (const box of boxes) box.checked = selectAll.checked;
    update();
  });
  for (const box of boxes) box.addEventListener("change", update);
  importButton.addEventListener("click", () =>
    importSelectedFights(selection, boxes, importButton),
  );
  update();
}

async function importSelectedFights(selection, boxes, button) {
  hideDamageTooltip();
  state.requestId += 1;
  const errorBox = document.getElementById("import-error");
  const nameInput = document.getElementById("record-name");
  if (errorBox) errorBox.hidden = true;
  button.disabled = true;
  button.textContent = "导入中...";
  historySelect.disabled = true;
  try {
    const report = await postJson("/api/import", {
      bosses: boxes
        .filter((box) => box.checked)
        .map((box) => Number(box.value)),
      include_trash: true,
      name: nameInput ? nameInput.value.trim() : "",
    });
    if (!isReportPayload(report) || !report.record) {
      throw new Error("服务器返回了无效的报告数据");
    }
    applyReport(report, selection.file);
    await loadHistoryList(report.record.id);
    historySelect.disabled = false;
    if (report.fight_count === 0) {
      showEmpty("未找到副本战斗");
      return;
    }
    await selectScope("all");
  } catch (error) {
    historySelect.disabled = false;
    if (errorBox) {
      errorBox.hidden = false;
      errorBox.textContent = `导入失败：${error.message || error}`;
    }
    button.disabled = false;
    button.textContent = "导入";
  }
}

function postUpload(file, onProgress, onParsing) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/upload?name=${encodeURIComponent(file.name)}`);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.addEventListener("progress", (event) => {
      const total = event.lengthComputable ? event.total : file.size;
      onProgress(event.loaded, total);
    });
    xhr.upload.addEventListener("load", () => onParsing());
    xhr.addEventListener("load", () => {
      let payload;
      try {
        payload = JSON.parse(xhr.responseText);
      } catch (error) {
        reject(new Error(`HTTP ${xhr.status}`));
        return;
      }
      if (xhr.status < 200 || xhr.status >= 300) {
        reject(new Error((payload && payload.error) || `HTTP ${xhr.status}`));
        return;
      }
      resolve(payload);
    });
    xhr.addEventListener("error", () => reject(new Error("网络错误")));
    xhr.addEventListener("abort", () => reject(new Error("上传已取消")));
    xhr.send(file);
  });
}

async function uploadLog(file) {
  hideDamageTooltip();
  uploading = true;
  state.requestId += 1;
  pickButton.disabled = true;
  historySelect.disabled = true;
  setScopeControlsEnabled(false);
  setScopeRowVisible(false);
  const previousName = state.report && state.report.file ? state.report.file : "";
  fileName.textContent = file.name;
  renderUploadProgress(file);
  try {
    const selection = await postUpload(
      file,
      (loaded, total) => updateUploadProgress(loaded, total),
      () => markUploadParsing(file),
    );
    if (!isSelectionPayload(selection)) {
      throw new Error("服务器返回了无效的战斗列表");
    }
    renderFightSelection(selection);
  } catch (error) {
    fileName.textContent = previousName;
    if (state.pending) {
      renderFightSelection(state.pending);
    } else if (state.summary) {
      renderSummary(state.summary, `上传失败：${error.message || error}`);
    } else {
      content.innerHTML = `<div class="state error">上传失败：${escapeHtml(error.message || error)}</div>`;
    }
  } finally {
    uploading = false;
    pickButton.disabled = false;
    historySelect.disabled = false;
    setScopeControlsEnabled(
      !state.pending && Boolean(state.report && state.report.file),
    );
    setScopeRowVisible(
      !state.pending && Boolean(state.report && state.report.file),
    );
  }
}

function populateFightScopes() {
  while (fightSelect.options.length > 1) fightSelect.remove(1);
  const fightScopes = state.report.scopes.filter((scope) => scope.kind === "fight");
  for (const scope of fightScopes) {
    const option = document.createElement("option");
    option.value = scope.id;
    option.textContent = scope.label;
    fightSelect.appendChild(option);
  }
}

async function selectScope(scope) {
  if (uploading || state.pending || !state.report || !state.report.file) return;
  hideDamageTooltip();
  state.scope = scope;
  state.summary = null;
  updateScopeUi();
  const requestId = ++state.requestId;
  content.innerHTML = '<div class="state">加载中...</div>';
  try {
    const summary = await getJson(`/api/summary?scope=${encodeURIComponent(scope)}`);
    if (requestId !== state.requestId) return;
    state.summary = summary;
    renderSummary(summary);
  } catch (error) {
    if (requestId !== state.requestId) return;
    showError(error);
  }
}

function renderSummary(summary, errorMessage) {
  hideDamageTooltip();
  setScopeRowVisible(true);
  const maxTotal = summary.players.reduce(
    (maximum, player) => Math.max(maximum, player.total),
    1,
  );
  const rows = summary.players
    .map((player, index) => {
      const color = player.color || PALETTE[index % PALETTE.length];
      return `
        <tr class="player-row" data-guid="${escapeHtml(player.guid)}" tabindex="0">
          <td class="rank">${index + 1}</td>
          <td class="player-name" style="color:${color}">${escapeHtml(player.name)}</td>
          ${amountCell(player.total, player.share, maxTotal, color, player.total)}
          <td class="num">${formatDps(player.dps)}</td>
        </tr>`;
    })
    .join("");

  const errorBanner = errorMessage
    ? `<div class="inline-error">${escapeHtml(errorMessage)}</div>`
    : "";

  content.innerHTML = `
    ${errorBanner}
    <section class="summary-cards">
      <div class="card"><span>总伤害</span><strong title="${summary.total}">${formatAmount(summary.total)}</strong></div>
      <div class="card"><span>总时长</span><strong>${formatDuration(summary.duration)}</strong></div>
      <div class="card"><span>参战人数</span><strong>${summary.players.length}</strong></div>
    </section>
    <div class="table-wrap">
      <table class="data-table ranking-table">
        <thead>
          <tr><th>#</th><th>玩家</th><th class="amount-cell">伤害</th><th class="num">DPS</th></tr>
        </thead>
        <tbody>
          ${rows || '<tr><td colspan="4" class="empty">该范围内没有伤害记录</td></tr>'}
        </tbody>
      </table>
    </div>`;

  for (const row of content.querySelectorAll(".player-row")) {
    row.addEventListener("click", () => openPlayer(row.dataset.guid));
    row.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        if (event.key === " ") event.preventDefault();
        openPlayer(row.dataset.guid);
      }
    });
  }
}

async function openPlayer(guid) {
  hideDamageTooltip();
  const requestId = ++state.requestId;
  content.innerHTML = '<div class="state">加载中...</div>';
  try {
    const detail = await getJson(
      `/api/detail?scope=${encodeURIComponent(state.scope)}&player=${encodeURIComponent(guid)}`,
    );
    if (requestId !== state.requestId) return;
    renderDetail(detail);
  } catch (error) {
    if (requestId !== state.requestId) return;
    if (state.summary) {
      renderSummary(state.summary, `加载失败：${error.message || String(error)}`);
    } else {
      showError(error);
    }
  }
}

function renderDetail(detail) {
  hideDamageTooltip();
  setScopeRowVisible(true);
  const player = detail.player;
  const totalMisses = detail.spells.reduce(
    (sum, spell) => sum + (spell.misses || 0),
    0,
  );
  const maxSpellTotal = detail.spells.reduce(
    (maximum, spell) => Math.max(maximum, spell.total),
    1,
  );
  const totalCrit = detail.spells.reduce(
    (sum, spell) => sum + (spell.crit_total || 0),
    0,
  );
  const rows = detail.spells
    .map((spell) => {
      const missTitle = (spell.miss_breakdown || [])
        .map((item) => `${item.label} ${item.count}`)
        .join("，");
      const missText = spell.misses
        ? `${spell.misses}（${formatPct((spell.miss_pct || 0) / 100)}）`
        : "-";
      return `
        <tr>
          <td class="spell-name">${escapeHtml(spell.name)}</td>
          ${amountCell(spell.total, spell.share, maxSpellTotal, "var(--accent)", spell.total, spell.crit_total)}
          <td class="num">${spell.casts}</td>
          <td class="num">${formatAvg(spell.avg_cast)}</td>
          <td class="num">${spell.hits}</td>
          <td class="num">${formatAvg(spell.avg_hit)}</td>
          <td class="num">${formatCrit(spell.crit_pct)}</td>
          <td class="num" title="${escapeHtml(missTitle)}">${missText}</td>
          <td class="num">${formatDps(spell.dps)}</td>
        </tr>`;
    })
    .join("");

  content.innerHTML = `
    <button type="button" class="back-btn" id="back-btn">← 返回排名</button>
    <section class="detail-head">
      <h2 style="color:${player.color || "var(--text)"}">${escapeHtml(player.name)}</h2>
      <div class="summary-cards">
        <div class="card"><span>总伤害</span><strong title="${player.total}">${formatAmount(player.total)}</strong></div>
        <div class="card"><span>占比</span><strong>${formatPct(player.share)}</strong></div>
        <div class="card"><span>DPS</span><strong>${formatDps(player.dps)}</strong></div>
      </div>
    </section>
    <div class="table-wrap">
      <table class="data-table spell-table">
        <thead>
          <tr>
            <th>技能</th><th class="amount-cell">伤害</th>
            <th class="num">Casts</th><th class="num">Avg Cast</th>
            <th class="num">Hits</th><th class="num">Avg Hit</th>
            <th class="num">Crit %</th><th class="num">Miss</th><th class="num">DPS</th>
          </tr>
        </thead>
        <tbody>
          ${rows || '<tr><td colspan="9" class="empty">没有技能伤害记录</td></tr>'}
        </tbody>
        <tfoot>
          <tr class="total-row">
            <td>合计</td>
            ${amountCell(player.total, player.total > 0 ? 1 : 0, player.total || 1, "var(--accent)", player.total, totalCrit)}
            <td class="num"></td><td class="num"></td><td class="num"></td>
            <td class="num"></td><td class="num"></td>
            <td class="num">${totalMisses || "-"}</td>
            <td class="num">${formatDps(player.dps)}</td>
          </tr>
        </tfoot>
      </table>
    </div>`;

  wireSpellTooltips(detail.spells);

  document.getElementById("back-btn").addEventListener("click", () => {
    if (state.summary) {
      renderSummary(state.summary);
    } else {
      selectScope(state.scope);
    }
  });
}

async function init() {
  wireFilePicker();
  wireHistoryControls();
  loadHistoryList();
  const requestId = state.requestId;
  try {
    const pendingPayload = await getJson("/api/pending");
    if (requestId !== state.requestId) return;
    if (pendingPayload.pending) {
      renderFightSelection(pendingPayload.pending);
      return;
    }
    const report = await getJson("/api/report");
    if (requestId !== state.requestId) return;
    if (!report.file) {
      setScopeControlsEnabled(false);
      setScopeRowVisible(false);
      showEmpty("请选择日志文件或历史战斗");
      return;
    }
    applyReport(report, report.file);
    if (report.fight_count === 0) {
      showEmpty("未找到副本战斗");
      return;
    }
    await selectScope("all");
  } catch (error) {
    if (requestId !== state.requestId) return;
    setScopeControlsEnabled(false);
    showError(error);
  }
}

wireScopeControls();
init();
