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
  scope: "all",
  summary: null,
  requestId: 0,
};

const content = document.getElementById("content");
const fileName = document.getElementById("file-name");
const scopeButtons = Array.from(document.querySelectorAll(".scope-btn"));
const fightSelect = document.getElementById("fight-select");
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

function showError(error) {
  content.innerHTML = `<div class="state error">加载失败：${escapeHtml(error.message || error)}</div>`;
}

function showEmpty(message) {
  content.innerHTML = `<div class="state">${escapeHtml(message)}</div>`;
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

async function uploadLog(file) {
  uploading = true;
  state.requestId += 1;
  pickButton.disabled = true;
  setScopeControlsEnabled(false);
  const previousName = state.report && state.report.file ? state.report.file : "";
  fileName.textContent = file.name;
  content.innerHTML = '<div class="state">正在解析日志...</div>';
  try {
    const response = await fetch(
      `/api/upload?name=${encodeURIComponent(file.name)}`,
      { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file },
    );
    const text = await response.text();
    let report;
    try {
      report = JSON.parse(text);
    } catch (error) {
      throw new Error(`HTTP ${response.status}`);
    }
    if (!response.ok) {
      throw new Error((report && report.error) || `HTTP ${response.status}`);
    }
    if (
      !report ||
      typeof report !== "object" ||
      !Array.isArray(report.scopes) ||
      typeof report.fight_count !== "number"
    ) {
      throw new Error("服务器返回了无效的报告数据");
    }
    state.report = report;
    state.summary = null;
    state.scope = "all";
    populateFightScopes();
    updateScopeUi();
    fileName.textContent = report.file || file.name;
    setScopeControlsEnabled(true);
    if (report.fight_count === 0) {
      showEmpty("未找到副本战斗");
      return;
    }
    uploading = false;
    await selectScope("all");
  } catch (error) {
    fileName.textContent = previousName;
    if (state.summary) {
      renderSummary(state.summary, `上传失败：${error.message || error}`);
    } else {
      content.innerHTML = `<div class="state error">上传失败：${escapeHtml(error.message || error)}</div>`;
    }
  } finally {
    uploading = false;
    pickButton.disabled = false;
    setScopeControlsEnabled(Boolean(state.report && state.report.file));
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
  if (uploading || !state.report || !state.report.file) return;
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
  const maxTotal = summary.players.reduce(
    (maximum, player) => Math.max(maximum, player.total),
    1,
  );
  const rows = summary.players
    .map((player, index) => {
      const color = PALETTE[index % PALETTE.length];
      const width = Math.max(0, Math.min(100, (player.total / maxTotal) * 100));
      return `
        <tr class="player-row" data-guid="${escapeHtml(player.guid)}" tabindex="0">
          <td class="rank">${index + 1}</td>
          <td class="player-name" style="color:${color}">${escapeHtml(player.name)}</td>
          <td class="amount-cell">
            <div class="bar-track"><div class="bar" style="width:${width}%;background:${color}"></div></div>
            <span class="amount-text" title="${player.total}">${formatAmount(player.total)}</span>
          </td>
          <td class="num">${formatPct(player.share)}</td>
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
          <tr><th>#</th><th>玩家</th><th class="amount-cell">伤害</th><th class="num">占比</th><th class="num">DPS</th></tr>
        </thead>
        <tbody>
          ${rows || '<tr><td colspan="5" class="empty">该范围内没有伤害记录</td></tr>'}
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
  const player = detail.player;
  const rows = detail.spells
    .map(
      (spell) => `
        <tr>
          <td class="spell-name">${escapeHtml(spell.name)}</td>
          <td class="num" title="${spell.total}">${formatAmount(spell.total)}</td>
          <td class="num">${formatPct(spell.share)}</td>
          <td class="num">${spell.casts}</td>
          <td class="num">${formatAvg(spell.avg_cast)}</td>
          <td class="num">${spell.hits}</td>
          <td class="num">${formatAvg(spell.avg_hit)}</td>
          <td class="num">${formatCrit(spell.crit_pct)}</td>
          <td class="num">${formatDps(spell.dps)}</td>
        </tr>`,
    )
    .join("");

  content.innerHTML = `
    <button type="button" class="back-btn" id="back-btn">← 返回排名</button>
    <section class="detail-head">
      <h2>${escapeHtml(player.name)}</h2>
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
            <th>技能</th><th class="num">伤害</th><th class="num">占比</th>
            <th class="num">Casts</th><th class="num">Avg Cast</th>
            <th class="num">Hits</th><th class="num">Avg Hit</th>
            <th class="num">Crit %</th><th class="num">DPS</th>
          </tr>
        </thead>
        <tbody>
          ${rows || '<tr><td colspan="9" class="empty">没有技能伤害记录</td></tr>'}
        </tbody>
        <tfoot>
          <tr class="total-row">
            <td>合计</td>
            <td class="num" title="${player.total}">${formatAmount(player.total)}</td>
            <td class="num">${formatPct(player.total > 0 ? 1 : 0)}</td>
            <td class="num"></td><td class="num"></td><td class="num"></td>
            <td class="num"></td><td class="num"></td>
            <td class="num">${formatDps(player.dps)}</td>
          </tr>
        </tfoot>
      </table>
    </div>`;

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
  const requestId = state.requestId;
  try {
    const report = await getJson("/api/report");
    if (requestId !== state.requestId) return;
    state.report = report;
    fileName.textContent = state.report.file || "";
    if (!state.report.file) {
      setScopeControlsEnabled(false);
      showEmpty("请选择日志文件");
      return;
    }
    setScopeControlsEnabled(true);
    populateFightScopes();
    if (state.report.fight_count === 0) {
      updateScopeUi();
      showEmpty("未找到副本战斗");
      return;
    }
    if (state.scope === "all") await selectScope("all");
  } catch (error) {
    if (requestId !== state.requestId) return;
    setScopeControlsEnabled(false);
    showError(error);
  }
}

wireScopeControls();
init();
