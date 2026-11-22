(() => {
  if (document.getElementById("mnemocore-pill")) return;

  const MEMORY_MARKER = "[个人记忆参考]";
  let autoInjectEnabled = false;
  let autoExtractEnabled = true;
  let bypassNextIntercept = false;
  let toastTimer = null;

  const COMPOSER_SELECTORS = [
    "#prompt-textarea",
    "div.ProseMirror[contenteditable='true']",
    "rich-textarea div[contenteditable='true']",
    "div[contenteditable='true'][role='textbox']",
    "textarea",
  ];

  const SEND_BTN_SELECTORS = [
    "button[data-testid='send-button']",
    "button[aria-label*='Send']",
    "button[aria-label*='发送']",
    "button.send-button",
  ];

  function sendBg(type, payload = {}) {
    return new Promise((resolve) => {
      chrome.runtime.sendMessage({ type, payload }, (resp) => {
        if (chrome.runtime.lastError) {
          resolve({ ok: false, error: chrome.runtime.lastError.message });
          return;
        }
        resolve(resp || { ok: false, error: "No response" });
      });
    });
  }

  function findComposer() {
    const active = document.activeElement;
    if (
      active &&
      (active.tagName === "TEXTAREA" || active.isContentEditable) &&
      active.offsetParent !== null
    ) {
      return active;
    }
    for (const sel of COMPOSER_SELECTORS) {
      const nodes = Array.from(document.querySelectorAll(sel));
      const visible = nodes.find((el) => el.offsetParent !== null);
      if (visible) return visible;
    }
    return null;
  }

  function readComposerText(el) {
    if (!el) return "";
    if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") {
      return (el.value || "").trim();
    }
    return (el.innerText || el.textContent || "").trim();
  }

  function stripMemoryBlock(text) {
    return text.replace(/\n?\[个人记忆参考\][\s\S]*$/m, "").trim();
  }

  function appendToComposer(el, block) {
    if (!el) return;
    el.focus();
    if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") {
      const current = el.value || "";
      const nextVal = current.trimEnd() + "\n\n" + block;
      const proto = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, "value");
      if (proto?.set) {
        proto.set.call(el, nextVal);
      } else {
        el.value = nextVal;
      }
      el.dispatchEvent(new Event("input", { bubbles: true }));
    } else {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(el);
      range.collapse(false);
      selection?.removeAllRanges();
      selection?.addRange(range);
      document.execCommand("insertText", false, "\n\n" + block);
      el.dispatchEvent(new InputEvent("input", { bubbles: true }));
    }
  }

  function showToast(msg) {
    const toast = document.getElementById("mnemocore-toast");
    if (!toast) return;
    toast.textContent = msg;
    toast.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toast.hidden = true;
    }, 3200);
  }

  async function injectMemoryIntoComposer() {
    const composer = findComposer();
    if (!composer) {
      showToast("未检测到网页输入框");
      return { injected: false, count: 0 };
    }
    const raw = readComposerText(composer);
    if (!raw) {
      showToast("请先在输入框输入几句话再注入记忆");
      return { injected: false, count: 0 };
    }
    if (raw.includes(MEMORY_MARKER)) {
      showToast("输入框已包含个人记忆参考");
      return { injected: false, count: 0 };
    }

    const query = stripMemoryBlock(raw).slice(0, 400);
    const resp = await sendBg("MNEMO_SEARCH", { query, topK: 3 });
    if (!resp.ok) {
      showToast(resp.error || "检索失败");
      return { injected: false, count: 0 };
    }

    const hits = resp.data || [];
    if (!hits.length) {
      showToast("未命中高相关记忆，保持原样");
      return { injected: false, count: 0 };
    }

    const lines = hits.map((h) => `- [${h.memory.space}] ${h.memory.content}`);
    const block = `${MEMORY_MARKER}\n${lines.join("\n")}`;
    appendToComposer(composer, block);
    showToast(`已注入 ${hits.length} 条记忆到输入框`);
    return { injected: true, count: hits.length };
  }

  function cleanTurnText(raw) {
    return (raw || "")
      .replace(/^(?:你说|You said|ChatGPT 说|ChatGPT said|Gemini said|Claude)\s*[：:]?\s*\n?/i, "")
      .trim();
  }

  function isExcludedChrome(el) {
    return Boolean(el.closest("#mnemocore-pill, nav, aside, header, footer, form"));
  }

  async function fetchFullChatGPTConversation() {
    const match = window.location.pathname.match(/\/c\/([0-9a-f-]+)/i);
    if (!match) return null;
    const convId = match[1];

    try {
      const sessionRes = await fetch("/api/auth/session", { credentials: "include" });
      if (!sessionRes.ok) return null;
      const session = await sessionRes.json();
      const accessToken = session?.accessToken;
      if (!accessToken) return null;

      const convRes = await fetch(`/backend-api/conversation/${convId}`, {
        credentials: "include",
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (!convRes.ok) return null;
      const data = await convRes.json();
      const mapping = data?.mapping;
      let nodeId = data?.current_node;
      if (!mapping || !nodeId) return null;

      const chain = [];
      const visited = new Set();
      while (nodeId && mapping[nodeId] && !visited.has(nodeId)) {
        visited.add(nodeId);
        const node = mapping[nodeId];
        const msg = node.message;
        const role = msg?.author?.role;
        if (role === "user" || role === "assistant") {
          const parts = msg?.content?.parts;
          let text = "";
          if (Array.isArray(parts)) {
            text = parts
              .filter((p) => typeof p === "string")
              .join("\n")
              .trim();
          } else if (typeof msg?.content?.text === "string") {
            text = msg.content.text.trim();
          }
          if (text) {
            chain.push({ role, content: text });
          }
        }
        nodeId = node.parent;
      }
      chain.reverse();
      return chain.length ? chain : null;
    } catch {
      return null;
    }
  }

  async function autoScrollToLoadHistory() {
    const main = document.querySelector("main") || document.body;
    if (!main) return;
    const candidates = [main, ...Array.from(main.querySelectorAll("div"))];
    const scroller = candidates.find((el) => {
      const style = window.getComputedStyle(el);
      return (
        (style.overflowY === "auto" || style.overflowY === "scroll") &&
        el.scrollHeight > el.clientHeight + 60
      );
    });
    if (!scroller) return;

    let prevHeight = scroller.scrollHeight;
    for (let i = 0; i < 25; i++) {
      if (scroller.scrollTop <= 5) break;
      scroller.scrollTop = 0;
      await new Promise((r) => setTimeout(r, 850));
      if (scroller.scrollHeight <= prevHeight) break;
      prevHeight = scroller.scrollHeight;
    }
  }

  async function extractConversationMessages() {
    const host = window.location.hostname;

    if (host.includes("chatgpt.com") || host.includes("chat.openai.com")) {
      const fullMessages = await fetchFullChatGPTConversation();
      if (fullMessages?.length) {
        return fullMessages;
      }
    }

    await autoScrollToLoadHistory();
    const messages = [];

    if (host.includes("chatgpt.com") || host.includes("chat.openai.com")) {
      // Strategy 1: [data-message-author-role]
      const roleNodes = document.querySelectorAll("[data-message-author-role]");
      for (const node of roleNodes) {
        if (isExcludedChrome(node)) continue;
        const role = node.getAttribute("data-message-author-role");
        if (role !== "user" && role !== "assistant") continue;
        const text = cleanTurnText(node.innerText);
        if (text) messages.push({ role, content: text });
      }
      if (messages.length) return messages;

      // Strategy 2: [data-turn] or [data-testid^="conversation-turn-"] or article
      const turnNodes = document.querySelectorAll(
        "[data-turn], [data-testid^='conversation-turn-'], article"
      );
      for (const turn of turnNodes) {
        if (isExcludedChrome(turn)) continue;
        const text = cleanTurnText(turn.innerText);
        if (!text || text.length < 2) continue;
        const attrTurn = turn.getAttribute("data-turn");
        let role = attrTurn === "user" || attrTurn === "assistant" ? attrTurn : null;
        if (!role) {
          const rawPrefix = (turn.innerText || "").trim().slice(0, 24);
          if (/^(?:你说|You said)/i.test(rawPrefix) || turn.querySelector(".user-message-bubble-color, [data-multiline]")) {
            role = "user";
          } else {
            role = "assistant";
          }
        }
        messages.push({ role, content: text });
      }
      if (messages.length) return messages;
    }

    if (host.includes("gemini.google.com")) {
      const turns = document.querySelectorAll(
        "user-query, model-response, .user-query-container, .model-response-container"
      );
      for (const turn of turns) {
        if (isExcludedChrome(turn)) continue;
        const tag = turn.tagName.toLowerCase();
        const isUser = tag === "user-query" || turn.classList.contains("user-query-container");
        const text = cleanTurnText(turn.innerText);
        if (text) messages.push({ role: isUser ? "user" : "assistant", content: text });
      }
      if (messages.length) return messages;
    }

    if (host.includes("claude.ai")) {
      const turns = document.querySelectorAll(
        "[data-testid='user-message'], [data-testid='assistant-message'], [data-is-streaming], .font-claude-response, .font-claude-message"
      );
      for (const turn of turns) {
        if (isExcludedChrome(turn)) continue;
        const isUser = turn.getAttribute("data-testid") === "user-message";
        const text = cleanTurnText(turn.innerText);
        if (text) messages.push({ role: isUser ? "user" : "assistant", content: text });
      }
      if (messages.length) return messages;
    }

    // Universal fallback: look for turn-like blocks anywhere outside nav/aside/form
    const generic = document.querySelectorAll(
      "article, [data-testid*='turn'], [data-testid*='message'], [role='listitem']"
    );
    generic.forEach((node, idx) => {
      if (isExcludedChrome(node)) return;
      const text = cleanTurnText(node.innerText);
      if (text && text.length >= 4) {
        messages.push({ role: idx % 2 === 0 ? "user" : "assistant", content: text });
      }
    });
    if (messages.length) return messages;

    // Last-resort: parse explicit "你说：" / "ChatGPT 说：" turn markers out of main.innerText,
    // dropping header chrome ("升级订阅", "正在加载更早的消息...") and footer disclaimers.
    const mainEl = document.querySelector("main") || document.body;
    const rawBody = (mainEl?.innerText || "").trim();
    const markerRe = /(?:^|\n)(你说|You said|ChatGPT 说|ChatGPT said|Gemini said|Claude said)\s*[：:]?\s*\n/gi;
    const matches = Array.from(rawBody.matchAll(markerRe));
    if (matches.length > 0) {
      for (let i = 0; i < matches.length; i++) {
        const m = matches[i];
        const label = m[1].toLowerCase();
        const role = label.includes("你") || label.includes("you") ? "user" : "assistant";
        const start = (m.index ?? 0) + m[0].length;
        const end = i + 1 < matches.length ? (matches[i + 1].index ?? rawBody.length) : rawBody.length;
        let content = rawBody.slice(start, end).trim();
        // Strip trailing ChatGPT footer disclaimer if present on last turn
        if (i === matches.length - 1) {
          content = content.replace(/\nChatGPT\s*(?:可能会出错|can make mistakes)[\s\S]*$/i, "").trim();
        }
        if (content) {
          messages.push({ role, content });
        }
      }
    }
    return messages;
  }

  async function ingestCurrentConversation() {
    showToast("正在读取完整对话历史...");
    const messages = await extractConversationMessages();
    if (!messages.length) {
      showToast("未在当前页面识别到对话记录");
      return;
    }
    showToast(`已读取 ${messages.length} 条消息，正在提炼...`);
    const resp = await sendBg("MNEMO_INGEST_CONVERSATION", {
      messages,
      asyncMode: true,
    });
    if (!resp.ok) {
      showToast(resp.error || "提取失败");
      return;
    }
    const submitted = resp.data?.chunks_submitted ?? 0;
    const engineLabel = resp.data?.engine_used === "cloud" ? "云端引擎" : "本地后台";
    showToast(`已读取 ${messages.length} 条消息 → ${engineLabel}提炼出 ${submitted} 条记忆`);
  }

  function triggerBackgroundExtract(rawText) {
    if (!autoExtractEnabled) return;
    const cleaned = stripMemoryBlock(rawText);
    if (cleaned.length < 6) return;
    void sendBg("MNEMO_INGEST", { rawText: cleaned, asyncMode: true });
  }

  function triggerPageSend(composer) {
    bypassNextIntercept = true;
    for (const sel of SEND_BTN_SELECTORS) {
      const btn = document.querySelector(sel);
      if (btn && !btn.disabled && btn.offsetParent !== null) {
        btn.click();
        setTimeout(() => {
          bypassNextIntercept = false;
        }, 120);
        return;
      }
    }
    composer.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Enter",
        code: "Enter",
        keyCode: 13,
        which: 13,
        bubbles: true,
        cancelable: true,
      })
    );
    setTimeout(() => {
      bypassNextIntercept = false;
    }, 120);
  }

  // Listen for Enter key & Send button clicks in capture phase
  document.addEventListener(
    "keydown",
    async (e) => {
      if (e.altKey && (e.key === "m" || e.key === "M")) {
        e.preventDefault();
        await injectMemoryIntoComposer();
        return;
      }

      if (e.key !== "Enter" || e.shiftKey || e.isComposing || bypassNextIntercept) return;
      const composer = findComposer();
      if (!composer || !composer.contains(e.target)) return;

      const text = readComposerText(composer);
      if (!text) return;

      if (autoInjectEnabled && !text.includes(MEMORY_MARKER)) {
        e.preventDefault();
        e.stopImmediatePropagation();
        triggerBackgroundExtract(text);
        await injectMemoryIntoComposer();
        triggerPageSend(composer);
      } else {
        triggerBackgroundExtract(text);
      }
    },
    true
  );

  document.addEventListener(
    "click",
    async (e) => {
      if (bypassNextIntercept) return;
      const target = e.target instanceof Element ? e.target.closest("button") : null;
      if (!target) return;

      const isSendBtn = SEND_BTN_SELECTORS.some((sel) => target.matches(sel));
      if (!isSendBtn) return;

      const composer = findComposer();
      const text = readComposerText(composer);
      if (!text) return;

      if (autoInjectEnabled && !text.includes(MEMORY_MARKER)) {
        e.preventDefault();
        e.stopImmediatePropagation();
        triggerBackgroundExtract(text);
        await injectMemoryIntoComposer();
        triggerPageSend(composer);
      } else {
        triggerBackgroundExtract(text);
      }
    },
    true
  );

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg?.type === "MNEMO_SCRAPE_CONVERSATION") {
      (async () => {
        const messages = await extractConversationMessages();
        sendResponse({ ok: true, messages });
      })();
      return true;
    }
    return false;
  });

  function mountPill() {
    const root = document.createElement("div");
    root.id = "mnemocore-pill";

    const toast = document.createElement("div");
    toast.id = "mnemocore-toast";
    toast.className = "mc-toast";
    toast.hidden = true;

    const bar = document.createElement("div");
    bar.className = "mc-bar";

    const injectBtn = document.createElement("button");
    injectBtn.type = "button";
    injectBtn.className = "mc-btn mc-btn-primary";
    injectBtn.textContent = "🧠 注入";
    injectBtn.title = "将相关记忆插入输入框预览 (Alt+M)";
    injectBtn.addEventListener("click", () => {
      void injectMemoryIntoComposer();
    });

    const autoBtn = document.createElement("button");
    autoBtn.type = "button";
    autoBtn.className = "mc-btn";
    const syncAutoBtn = () => {
      autoBtn.textContent = autoInjectEnabled ? "自动: 开" : "自动: 关";
      autoBtn.className = autoInjectEnabled ? "mc-btn mc-btn-on" : "mc-btn";
    };
    syncAutoBtn();
    autoBtn.addEventListener("click", async () => {
      autoInjectEnabled = !autoInjectEnabled;
      syncAutoBtn();
      await chrome.storage.local.set({ autoInject: autoInjectEnabled });
      showToast(autoInjectEnabled ? "已开启发送前自动附带记忆" : "已切回手动预览注入 (Alt+M)");
    });

    const historyBtn = document.createElement("button");
    historyBtn.type = "button";
    historyBtn.className = "mc-btn";
    historyBtn.textContent = "📜 提取对话";
    historyBtn.title = "读取当前网页历史对话并提炼记忆";
    historyBtn.addEventListener("click", () => {
      void ingestCurrentConversation();
    });

    bar.append(injectBtn, autoBtn, historyBtn);
    root.append(toast, bar);
    document.body.appendChild(root);

    void sendBg("MNEMO_GET_SETTINGS").then((resp) => {
      if (resp?.ok && resp.data) {
        autoInjectEnabled = Boolean(resp.data.autoInject);
        autoExtractEnabled = Boolean(resp.data.autoExtract);
        syncAutoBtn();
      }
    });
  }

  mountPill();
})();
