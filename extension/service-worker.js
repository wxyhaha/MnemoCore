const DEFAULT_API_BASE = "http://127.0.0.1:8765";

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

async function callMnemoCore(path, method = "GET", body = null) {
  const { apiBase, token } = await getConfig();
  if (!token) {
    throw new Error("请先点击扩展图标在「设置」中填写 Token");
  }
  const headers = { Authorization: `Bearer ${token}` };
  if (body !== null) {
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(`${apiBase}${path}`, {
    method,
    headers,
    body: body !== null ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const errData = await res.json();
      if (errData?.detail) detail = String(errData.detail);
    } catch {
      // ignore non-JSON
    }
    throw new Error(`HTTP ${res.status}: ${detail}`);
  }
  return await res.json();
}

async function setupBehaviorAndMenus() {
  try {
    await chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });
  } catch (err) {
    console.warn("setPanelBehavior failed:", err);
  }

  try {
    await new Promise((resolve) => chrome.contextMenus.removeAll(resolve));
    chrome.contextMenus.create({
      id: "mnemocore-save-dev",
      title: "保存到 MnemoCore（dev 工作开发）",
      contexts: ["selection"],
    });
    chrome.contextMenus.create({
      id: "mnemocore-save-personal",
      title: "保存到 MnemoCore（personal 私人·进收件箱）",
      contexts: ["selection"],
    });
  } catch (err) {
    console.warn("contextMenus setup failed:", err);
  }
}

chrome.runtime.onInstalled.addListener(() => {
  void setupBehaviorAndMenus();
});

chrome.runtime.onStartup.addListener(() => {
  void setupBehaviorAndMenus();
});

async function notify(title, message) {
  try {
    await chrome.notifications.create({
      type: "basic",
      iconUrl: "icons/icon-128.png",
      title,
      message,
    });
  } catch (err) {
    console.warn("notification failed:", err);
  }
}

chrome.contextMenus.onClicked.addListener(async (info) => {
  if (info.menuItemId !== "mnemocore-save-dev" && info.menuItemId !== "mnemocore-save-personal") {
    return;
  }
  const text = (info.selectionText || "").trim();
  if (!text) return;

  const space = info.menuItemId === "mnemocore-save-personal" ? "personal" : "dev";
  try {
    const created = await callMnemoCore("/api/v1/memories", "POST", {
      content: text,
      space,
      category: "episodic",
      tags: ["web-clip"],
      importance: 3,
    });
    const stateMsg =
      created.status === "pending_review"
        ? "已进入 personal 待审核收件箱。"
        : "已保存到 dev 记忆库并建立索引。";
    await notify("MnemoCore 已记录", stateMsg);
  } catch (err) {
    await notify("MnemoCore 保存失败", err instanceof Error ? err.message : String(err));
  }
});

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  (async () => {
    try {
      if (message?.type === "MNEMO_GET_SETTINGS") {
        const cfg = await getConfig();
        sendResponse({ ok: true, data: { ...cfg, tokenConfigured: Boolean(cfg.token) } });
        return;
      }

      if (message?.type === "MNEMO_SEARCH") {
        const { query, topK = 3, minScore } = message.payload || {};
        const cfg = await getConfig();
        const threshold = typeof minScore === "number" ? minScore : cfg.minScore;
        const results = await callMnemoCore("/api/v1/memories/search", "POST", {
          query,
          top_k: topK,
        });
        const filtered = Array.isArray(results)
          ? results.filter((r) => typeof r.score === "number" && r.score >= threshold)
          : [];
        sendResponse({ ok: true, data: filtered });
        return;
      }

      if (message?.type === "MNEMO_INGEST") {
        const cfg = await getConfig();
        const { rawText, space, asyncMode = true } = message.payload || {};
        const data = await callMnemoCore("/api/v1/memories/ingest", "POST", {
          raw_text: rawText,
          space: space || cfg.defaultSpace,
          async_mode: asyncMode,
        });
        sendResponse({ ok: true, data });
        return;
      }

      if (message?.type === "MNEMO_INGEST_CONVERSATION") {
        const cfg = await getConfig();
        const { messages, space, asyncMode = true } = message.payload || {};
        const data = await callMnemoCore("/api/v1/memories/ingest/conversation", "POST", {
          messages,
          space: space || cfg.defaultSpace,
          async_mode: asyncMode,
        });
        sendResponse({ ok: true, data });
        return;
      }

      sendResponse({ ok: false, error: "Unknown message type" });
    } catch (err) {
      sendResponse({
        ok: false,
        error: err instanceof Error ? err.message : String(err),
      });
    }
  })();
  return true;
});
