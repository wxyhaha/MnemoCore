const DEFAULT_API_BASE = "http://127.0.0.1:8765";

const statusBar = document.getElementById("status-bar");
const clientBadge = document.getElementById("client-badge");
const searchResultsEl = document.getElementById("search-results");

function setStatus(message) {
  statusBar.textContent = message;
}

async function getConfig() {
  const stored = await chrome.storage.local.get([
    "apiBase",
    "token",
    "defaultSpace",
    "autoInject",
    "autoExtract",
    "minScore",
  ]);
  return {
    apiBase: (stored.apiBase || DEFAULT_API_BASE).replace(/\/+$/, ""),
    token: (stored.token || "").trim(),
    defaultSpace: stored.defaultSpace === "personal" ? "personal" : "dev",
    autoInject: Boolean(stored.autoInject),
    autoExtract: stored.autoExtract !== undefined ? Boolean(stored.autoExtract) : true,
    minScore: typeof stored.minScore === "number" ? stored.minScore : 0.45,
  };
}

async function apiFetch(path, options = {}) {
  const { apiBase, token } = await getConfig();
  if (!token) {
    throw new Error("请先在「设置」标签页填写 Bearer Token");
  }
  const headers = new Headers(options.headers || {});
  headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${apiBase}${path}`, { ...options, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const errData = await res.json();
      if (errData?.detail) detail = String(errData.detail);
    } catch {
      // ignore parse errors
    }
    throw new Error(`HTTP ${res.status}: ${detail}`);
  }
  return await res.json();
}

function switchTab(tabName) {
  for (const btn of document.querySelectorAll(".tab-btn")) {
    const active = btn.dataset.tab === tabName;
    btn.setAttribute("aria-selected", active ? "true" : "false");
  }
  for (const panel of document.querySelectorAll(".panel")) {
    panel.hidden = panel.id !== `panel-${tabName}`;
  }
}

for (const btn of document.querySelectorAll(".tab-btn")) {
  btn.addEventListener("click", () => {
    switchTab(btn.dataset.tab);
  });
}

function insertTextIntoComposer(text) {
  const selectors = [
    "#prompt-textarea",
    "div.ProseMirror[contenteditable='true']",
    "rich-textarea div[contenteditable='true']",
    "textarea",
    "div[contenteditable='true']",
  ];

  let target = document.activeElement;
  const isEditable = (el) =>
    el &&
    (el.tagName === "TEXTAREA" ||
      (el.tagName === "INPUT" && el.type === "text") ||
      el.isContentEditable);

  if (!isEditable(target)) {
    target = null;
    for (const sel of selectors) {
      const candidates = Array.from(document.querySelectorAll(sel));
      const visible = candidates.find((el) => el.offsetParent !== null);
      if (visible) {
        target = visible;
        break;
      }
    }
  }

  if (!target) {
    return { ok: false, reason: "当前页面未找到可输入文本框，请先点击输入框或改用复制" };
  }

  target.focus();
  if (target.tagName === "TEXTAREA" || target.tagName === "INPUT") {
    const start = target.selectionStart ?? target.value.length;
    const end = target.selectionEnd ?? target.value.length;
    const prefix = start > 0 && target.value[start - 1] !== "\n" ? "\n" : "";
    const insertion = `${prefix}${text}\n`;
    target.value = target.value.slice(0, start) + insertion + target.value.slice(end);
    target.selectionStart = target.selectionEnd = start + insertion.length;
    target.dispatchEvent(new Event("input", { bubbles: true }));
  } else {
    const existing = target.textContent || "";
    const insertion = existing.trim() ? `\n${text}` : text;
    document.execCommand("insertText", false, insertion);
    target.dispatchEvent(new InputEvent("input", { bubbles: true }));
  }
  return { ok: true };
}

async function injectIntoActiveTab(text) {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) {
      setStatus("未找到当前活动标签页");
      return;
    }
    const [execRes] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: insertTextIntoComposer,
      args: [text],
    });
    if (execRes?.result?.ok) {
      setStatus("已将记忆注入当前网页输入框");
    } else {
      setStatus(execRes?.result?.reason || "注入失败，可改用复制按钮");
    }
  } catch (err) {
    setStatus(`无法注入当前页面（已改复制到剪贴板）：${err instanceof Error ? err.message : String(err)}`);
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      // ignore
    }
  }
}

function renderSearchResults(results) {
  searchResultsEl.innerHTML = "";
  if (!results.length) {
    const empty = document.createElement("div");
    empty.className = "card";
    empty.textContent = "未检索到匹配的记忆。";
    searchResultsEl.appendChild(empty);
    return;
  }

  for (const item of results) {
    const mem = item.memory;
    const card = document.createElement("article");
    card.className = "card";

    const header = document.createElement("div");
    header.className = "row";

    const spaceBadge = document.createElement("span");
    spaceBadge.className = `badge ${mem.space === "dev" ? "badge-dev" : "badge-personal"}`;
    spaceBadge.textContent = mem.space;

    const catBadge = document.createElement("span");
    catBadge.className = "badge badge-muted";
    catBadge.textContent = mem.category;

    const scoreBadge = document.createElement("span");
    scoreBadge.className = "badge badge-ok";
    scoreBadge.textContent = `score ${item.score.toFixed(2)}`;

    header.append(spaceBadge, catBadge);
    if (mem.source_client) {
      const srcBadge = document.createElement("span");
      srcBadge.className = "badge badge-muted";
      srcBadge.textContent = mem.source_client;
      header.append(srcBadge);
    }
    header.append(scoreBadge);

    const content = document.createElement("p");
    content.className = "card-content";
    content.textContent = mem.content;

    const actions = document.createElement("div");
    actions.className = "row";

    const formatted = `[个人记忆参考]\n- [${mem.space}] ${mem.content}`;

    const injectBtn = document.createElement("button");
    injectBtn.type = "button";
    injectBtn.className = "btn btn-sm btn-primary";
    injectBtn.textContent = "插入对话框";
    injectBtn.addEventListener("click", () => {
      void injectIntoActiveTab(formatted);
    });

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn btn-sm";
    copyBtn.textContent = "复制";
    copyBtn.addEventListener("click", async () => {
      await navigator.clipboard.writeText(formatted);
      setStatus("已复制到剪贴板");
    });

    actions.append(injectBtn, copyBtn);
    card.append(header, content, actions);
    searchResultsEl.appendChild(card);
  }
}

document.getElementById("search-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const query = document.getElementById("search-query").value.trim();
  if (!query) return;
  const space = document.getElementById("search-space").value;
  setStatus("检索中...");
  try {
    const results = await apiFetch("/api/v1/memories/search", {
      method: "POST",
      body: JSON.stringify({
        query,
        spaces: space ? [space] : null,
        top_k: 8,
      }),
    });
    renderSearchResults(results);
    setStatus(`找到 ${results.length} 条记忆`);
  } catch (err) {
    setStatus(err instanceof Error ? err.message : "检索失败");
  }
});

document.getElementById("extract-page-btn").addEventListener("click", async () => {
  setStatus("正在读取当前网页历史对话...");
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) {
      setStatus("未找到当前活动标签页");
      return;
    }
    const scraped = await new Promise((resolve) => {
      chrome.tabs.sendMessage(tab.id, { type: "MNEMO_SCRAPE_CONVERSATION" }, (resp) => {
        if (chrome.runtime.lastError) {
          resolve({ ok: false, error: "当前页面不是支持的 AI 聊天页或尚未刷新" });
          return;
        }
        resolve(resp || { ok: false, error: "读取失败" });
      });
    });

    if (!scraped.ok || !scraped.messages?.length) {
      setStatus(scraped.error || "未在页面找到历史对话");
      return;
    }

    const space = document.getElementById("save-space").value;
    const res = await apiFetch("/api/v1/memories/ingest/conversation", {
      method: "POST",
      body: JSON.stringify({
        messages: scraped.messages,
        space,
        async_mode: true,
      }),
    });
    setStatus(`已提交 ${res.chunks_submitted} 段对话到后台提炼 (${space})`);
  } catch (err) {
    setStatus(err instanceof Error ? err.message : "提取失败");
  }
});

document.getElementById("save-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const content = document.getElementById("save-content").value.trim();
  if (!content) return;

  const space = document.getElementById("save-space").value;
  const category = document.getElementById("save-category").value;
  const project = document.getElementById("save-project").value.trim() || null;
  const smart = document.getElementById("save-smart").checked;

  setStatus("保存中...");
  try {
    if (smart) {
      const res = await apiFetch("/api/v1/memories/ingest", {
        method: "POST",
        body: JSON.stringify({ raw_text: content, space, project, async_mode: false }),
      });
      setStatus(`智能入库结果：${res.status} (${res.action || "-"})`);
    } else {
      const created = await apiFetch("/api/v1/memories", {
        method: "POST",
        body: JSON.stringify({ content, space, category, project, tags: ["browser"], importance: 3 }),
      });
      setStatus(
        created.status === "pending_review"
          ? "已提交到 personal 收件箱待审核"
          : "已保存到记忆库"
      );
    }
    document.getElementById("save-content").value = "";
  } catch (err) {
    setStatus(err instanceof Error ? err.message : "保存失败");
  }
});

async function refreshConnection() {
  const cfg = await getConfig();
  document.getElementById("cfg-api-base").value = cfg.apiBase;
  document.getElementById("cfg-token").value = cfg.token;
  document.getElementById("cfg-default-space").value = cfg.defaultSpace;
  document.getElementById("cfg-min-score").value = String(cfg.minScore);
  document.getElementById("cfg-auto-inject").checked = cfg.autoInject;
  document.getElementById("cfg-auto-extract").checked = cfg.autoExtract;

  if (!cfg.token) {
    clientBadge.className = "badge badge-muted";
    clientBadge.textContent = "未配置 Token";
    switchTab("settings");
    setStatus("请填写 MnemoCore Token 以启用检索和保存");
    return;
  }

  try {
    const me = await apiFetch("/api/v1/clients/me");
    clientBadge.className = "badge badge-ok";
    clientBadge.textContent = me.name;
    setStatus(`已连接 (${me.name})`);
  } catch (err) {
    clientBadge.className = "badge badge-muted";
    clientBadge.textContent = "连接失败";
    setStatus(err instanceof Error ? err.message : "连接失败");
  }
}

document.getElementById("settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const apiBase = document.getElementById("cfg-api-base").value.trim().replace(/\/+$/, "");
  const token = document.getElementById("cfg-token").value.trim();
  const defaultSpace = document.getElementById("cfg-default-space").value;
  const minScore = parseFloat(document.getElementById("cfg-min-score").value) || 0.45;
  const autoInject = document.getElementById("cfg-auto-inject").checked;
  const autoExtract = document.getElementById("cfg-auto-extract").checked;
  await chrome.storage.local.set({
    apiBase,
    token,
    defaultSpace,
    minScore,
    autoInject,
    autoExtract,
  });
  await refreshConnection();
});

void refreshConnection();
