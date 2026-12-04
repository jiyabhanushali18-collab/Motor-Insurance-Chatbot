(function () {
  "use strict";

  const STORAGE_KEY = "motorcare_conversations_v1";

  function resolveApiBase() {
    const params = new URLSearchParams(window.location.search);
    const override = params.get("api");
    if (override) {
      return override.replace(/\/+$/, "");
    }
    if (window.MOTORCARE_API_BASE) {
      return String(window.MOTORCARE_API_BASE).replace(/\/+$/, "");
    }
    // When served directly by FastAPI (default port 8000), use relative paths.
    // When served from a separate static dev server (e.g. port 3000 or 5173), point to backend.
    const port = window.location.port;
    if (window.location.protocol === "file:" || (port && port !== "8000")) {
      return "http://127.0.0.1:8000";
    }
    return "";
  }

  const API_BASE = resolveApiBase();

  // DOM elements
  const sidebar = document.getElementById("sidebar");
  const sidebarBackdrop = document.getElementById("sidebarBackdrop");
  const openSidebarBtn = document.getElementById("openSidebarBtn");
  const closeSidebarBtn = document.getElementById("closeSidebarBtn");
  const newChatBtn = document.getElementById("newChatBtn");
  const clearChatBtn = document.getElementById("clearChatBtn");
  const clearAllHistoryBtn = document.getElementById("clearAllHistoryBtn");
  const chatHistoryList = document.getElementById("chatHistoryList");
  const currentChatTitle = document.getElementById("currentChatTitle");
  const statusBadge = document.getElementById("statusBadge");
  const statusText = document.getElementById("statusText");
  const kbMetaText = document.getElementById("kbMetaText");
  const modelSelect = document.getElementById("modelSelect");
  const tokensSelect = document.getElementById("tokensSelect");

  const chatContainer = document.getElementById("chatContainer");
  const welcomeScreen = document.getElementById("welcomeScreen");
  const messagesList = document.getElementById("messagesList");
  const suggestionsGrid = document.getElementById("suggestionsGrid");

  const chatForm = document.getElementById("chatForm");
  const questionInput = document.getElementById("questionInput");
  const sendBtn = document.getElementById("sendBtn");

  // State
  let conversations = loadConversations();
let activeChatId = null;
let isGenerating = false;

  function generateId() {
    return "chat_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 7);
  }

  function formatTime(isoString) {
    try {
      return new Date(isoString).toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch (_e) {
      return "";
    }
  }

  function loadConversations() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch (_e) {
      return [];
    }
  }

  function saveConversations() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(conversations));
    } catch (_e) {
      // Ignore storage quota errors
    }
  }

  function getActiveChat() {
    let chat = conversations.find((c) => c.id === activeChatId);
    if (!chat) {
      chat = createConversation();
    }
    return chat;
  }

  
function createConversation() {
  const newChat = {
    id: generateId(),
    title: "New Conversation",
    createdAt: new Date().toISOString(),
    messages: [],
  };

  conversations.unshift(newChat);
  activeChatId = newChat.id;
  saveConversations();

  return newChat;
}

// Initialize active chat AFTER the function declaration
if (conversations.length > 0) {
  activeChatId = conversations[0].id;
} else {
  activeChatId = createConversation().id;
}


  function openMobileSidebar() {
    sidebar.classList.add("open");
    sidebarBackdrop.classList.add("visible");
  }

  function closeMobileSidebar() {
    sidebar.classList.remove("open");
    sidebarBackdrop.classList.remove("visible");
  }

  function autoResizeInput() {
    questionInput.style.height = "auto";
    questionInput.style.height = Math.min(questionInput.scrollHeight, 160) + "px";
    sendBtn.disabled = isGenerating || !questionInput.value.trim();
  }

  function scrollToBottom() {
    chatContainer.scrollTop = chatContainer.scrollHeight;
  }

  function renderHistorySidebar() {
    chatHistoryList.innerHTML = "";
    const nonEmpty = conversations.filter((c) => c.messages.length > 0 || c.id === activeChatId);

    if (nonEmpty.length === 0) {
      const empty = document.createElement("div");
      empty.className = "history-empty";
      empty.textContent = "No conversations yet.";
      chatHistoryList.appendChild(empty);
      return;
    }

    nonEmpty.forEach((chat) => {
      const row = document.createElement("div");
      row.className = "history-item" + (chat.id === activeChatId ? " active" : "");
      row.setAttribute("role", "button");
      row.setAttribute("tabindex", "0");

      const textWrap = document.createElement("div");
      textWrap.className = "history-item-text";

      const titleEl = document.createElement("span");
      titleEl.className = "history-item-title";
      titleEl.textContent = chat.title || "New Conversation";

      const metaEl = document.createElement("span");
      metaEl.className = "history-item-meta";
      const count = chat.messages.length;
      metaEl.textContent =
        count === 0
          ? "Empty chat"
          : `${Math.ceil(count / 2)} turn${Math.ceil(count / 2) > 1 ? "s" : ""} · ${formatTime(chat.createdAt)}`;

      textWrap.appendChild(titleEl);
      textWrap.appendChild(metaEl);

      const delBtn = document.createElement("button");
      delBtn.className = "history-delete-btn";
      delBtn.type = "button";
      delBtn.title = "Delete conversation";
      delBtn.setAttribute("aria-label", "Delete conversation");
      delBtn.innerHTML =
        '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>';

      delBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        deleteConversation(chat.id);
      });

      row.addEventListener("click", () => {
        if (isGenerating) return;
        activeChatId = chat.id;
        renderAll();
        closeMobileSidebar();
      });

      row.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          row.click();
        }
      });

      row.appendChild(textWrap);
      row.appendChild(delBtn);
      chatHistoryList.appendChild(row);
    });
  }

  function deleteConversation(chatId) {
    conversations = conversations.filter((c) => c.id !== chatId);
    if (conversations.length === 0) {
      createConversation();
    } else if (activeChatId === chatId) {
      activeChatId = conversations[0].id;
    }
    saveConversations();
    renderAll();
  }

  function buildSourcesElement(sources) {
    const box = document.createElement("div");
    box.className = "sources-box";

    const toggle = document.createElement("button");
    toggle.className = "sources-toggle";
    toggle.type = "button";
    toggle.innerHTML = `<span>📚 Policy Sources (${sources.length})</span><span>Show</span>`;

    const list = document.createElement("div");
    list.className = "sources-list hidden";

    sources.forEach((src) => {
      const item = document.createElement("div");
      item.className = "source-item";

      const header = document.createElement("div");
      header.className = "source-header";

      const title = document.createElement("span");
      title.className = "source-title";
      let heading = src.section_number
        ? `Section ${src.section_number} – ${src.section_title || "Policy provision"}`
        : src.section_title || "Policy extract";
      if (src.is_continuation && src.section_number) {
        heading += " (continued)";
      }
      title.textContent = heading;

      const meta = document.createElement("span");
      meta.className = "source-meta";
      meta.textContent = `Chunk #${src.chunk_id}`;

      header.appendChild(title);
      header.appendChild(meta);

      const contentText = (src.content || "").trim();
      const previewLimit = 320;
      const isLong = contentText.length > previewLimit;
      const previewText = isLong
        ? contentText.slice(0, previewLimit).replace(/\s+\S*$/, "") + "..."
        : contentText;

      const body = document.createElement("div");
      body.className = "source-text";
      body.textContent = previewText;

      item.appendChild(header);
      item.appendChild(body);

      if (isLong) {
        let expanded = false;
        const expandBtn = document.createElement("button");
        expandBtn.className = "source-expand-btn";
        expandBtn.type = "button";
        expandBtn.textContent = "Read full extract";
        expandBtn.addEventListener("click", () => {
          expanded = !expanded;
          body.textContent = expanded ? contentText : previewText;
          expandBtn.textContent = expanded ? "Show less" : "Read full extract";
        });
        item.appendChild(expandBtn);
      }

      list.appendChild(item);
    });

    toggle.addEventListener("click", () => {
      const hidden = list.classList.toggle("hidden");
      toggle.lastElementChild.textContent = hidden ? "Show" : "Hide";
    });

    box.appendChild(toggle);
    box.appendChild(list);
    return box;
  }

  function renderMessageNode(msg) {
    const row = document.createElement("div");
    row.className = `message-row ${msg.role}${msg.isError ? " error" : ""}`;

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = msg.role === "assistant" ? "MC" : "You";

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";

    if (msg.role === "assistant" && msg.isUnavailable && !msg.isError) {
      const banner = document.createElement("div");
      banner.className = "unavailable-banner";
      banner.textContent = "Information limitation: Not fully specified in supplied policy document";
      bubble.appendChild(banner);
    }

    const contentEl = document.createElement("div");
    contentEl.className = "message-content";
    if (msg.role === "assistant") {
      contentEl.innerHTML = window.MotorCareMarkdown.render(msg.content);
    } else {
      const p = document.createElement("p");
      p.textContent = msg.content;
      contentEl.appendChild(p);
    }
    bubble.appendChild(contentEl);

    if (msg.role === "assistant" && Array.isArray(msg.sources) && msg.sources.length > 0) {
      bubble.appendChild(buildSourcesElement(msg.sources));
    }

    const footer = document.createElement("div");
    footer.className = "message-footer";

    const timeSpan = document.createElement("span");
    timeSpan.textContent = formatTime(msg.timestamp) + (msg.model ? ` · ${msg.model}` : "");
    footer.appendChild(timeSpan);

    if (msg.role === "assistant" && !msg.isError) {
      const actions = document.createElement("div");
      actions.className = "message-actions";

      const copyBtn = document.createElement("button");
      copyBtn.className = "copy-btn";
      copyBtn.type = "button";
      copyBtn.innerHTML = "📋 Copy";
      copyBtn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(msg.content);
          copyBtn.classList.add("copied");
          copyBtn.innerHTML = "✓ Copied";
          setTimeout(() => {
            copyBtn.classList.remove("copied");
            copyBtn.innerHTML = "📋 Copy";
          }, 1800);
        } catch (_err) {
          // Fallback selection copy
          const temp = document.createElement("textarea");
          temp.value = msg.content;
          document.body.appendChild(temp);
          temp.select();
          document.execCommand("copy");
          document.body.removeChild(temp);
          copyBtn.innerHTML = "✓ Copied";
          setTimeout(() => {
            copyBtn.innerHTML = "📋 Copy";
          }, 1800);
        }
      });

      actions.appendChild(copyBtn);
      footer.appendChild(actions);
    }

    bubble.appendChild(footer);
    row.appendChild(avatar);
    row.appendChild(bubble);
    return row;
  }

  function renderMessages() {
    const chat = getActiveChat();
    currentChatTitle.textContent = chat.messages.length > 0 ? chat.title : "MotorCare AI";

    if (chat.messages.length === 0) {
      welcomeScreen.classList.remove("hidden");
      messagesList.classList.add("hidden");
      messagesList.innerHTML = "";
      return;
    }

    welcomeScreen.classList.add("hidden");
    messagesList.classList.remove("hidden");
    messagesList.innerHTML = "";

    chat.messages.forEach((msg) => {
      messagesList.appendChild(renderMessageNode(msg));
    });

    scrollToBottom();
  }

  function appendLoadingBubble() {
    welcomeScreen.classList.add("hidden");
    messagesList.classList.remove("hidden");

    const row = document.createElement("div");
    row.className = "message-row assistant";
    row.id = "loadingMessageRow";

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = "MC";

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";
    bubble.innerHTML = `
      <div class="typing-indicator">
        <div class="typing-dots"><span></span><span></span><span></span></div>
        <span>MotorCare AI is analysing policy sections...</span>
      </div>
    `;

    row.appendChild(avatar);
    row.appendChild(bubble);
    messagesList.appendChild(row);
    scrollToBottom();
    return row;
  }

  function renderAll() {
    renderHistorySidebar();
    renderMessages();
    autoResizeInput();
  }

  async function sendQuestion(rawQuestion) {
    const question = rawQuestion.trim();
    if (!question || isGenerating) return;

    const chat = getActiveChat();
    const priorHistory = chat.messages
      .filter((m) => !m.isError)
      .slice(-8)
      .map((m) => ({ role: m.role, content: m.content }));

    // Update title on first question
    if (chat.messages.length === 0) {
      chat.title = question.length > 44 ? question.slice(0, 44) + "..." : question;
    }

    chat.messages.push({
      role: "user",
      content: question,
      timestamp: new Date().toISOString(),
    });

    questionInput.value = "";
    isGenerating = true;
    saveConversations();
    renderAll();

    const loadingNode = appendLoadingBubble();

    try {
      const response = await fetch(`${API_BASE}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          history: priorHistory,
          session_id: chat.id,
          model: modelSelect.value,
          max_output_tokens: Number(tokensSelect.value),
        }),
      });

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
  let friendlyMessage;

  if (response.status === 429) {
    friendlyMessage = "Our AI assistant is receiving too many requests. Please wait a moment and try again.";
  } else if ([500, 502, 503, 504].includes(response.status)) {
    friendlyMessage = "MotorCare AI is temporarily unavailable. Please try again in a few moments.";
  } else if (response.status === 422) {
    friendlyMessage = data.detail || "Please check your question and try again.";
  } else {
    friendlyMessage = "We couldn't process your request right now. Please try again.";
  }

  throw new Error(friendlyMessage);
}

      chat.messages.push({
        role: "assistant",
        content: data.answer,
        sources: data.sources || [],
        isUnavailable: Boolean(data.is_unavailable),
        model: data.model || modelSelect.value,
        timestamp: new Date().toISOString(),
      });
    } catch (err) {
      chat.messages.push({
        role: "assistant",
        content: `**Service temporarily unavailable:** ${err.message || "Please check your connection and try again."}`,
        sources: [],
        isError: true,
        timestamp: new Date().toISOString(),
      });
    } finally {
      if (loadingNode && loadingNode.parentNode) {
        loadingNode.parentNode.removeChild(loadingNode);
      }
      isGenerating = false;
      saveConversations();
      renderAll();
      questionInput.focus();
    }
  }

  async function checkBackendHealth() {
    try {
      const res = await fetch(`${API_BASE}/api/health`);
      if (!res.ok) throw new Error("Health check failed");
      const data = await res.json();

      if (data.gemini_configured) {
        statusBadge.className = "status-badge status-online";
        statusText.textContent = "AI Online";
      } else {
        statusBadge.className = "status-badge status-offline";
        statusText.textContent = "API Key Missing";
      }

      if (data.model && [...modelSelect.options].some((o) => o.value === data.model)) {
        modelSelect.value = data.model;
      }
      if (data.indexed_chunks && data.total_sections) {
        kbMetaText.textContent = `Policy Index: ${data.total_sections} sections · ${data.indexed_chunks} chunks`;
      }
    } catch (_err) {
      statusBadge.className = "status-badge status-offline";
      statusText.textContent = "Backend Offline";
      kbMetaText.textContent = "Unable to reach backend API";
    }
  }

  // Event listeners
  openSidebarBtn.addEventListener("click", openMobileSidebar);
  closeSidebarBtn.addEventListener("click", closeMobileSidebar);
  sidebarBackdrop.addEventListener("click", closeMobileSidebar);

  newChatBtn.addEventListener("click", () => {
    if (isGenerating) return;
    const current = getActiveChat();
    if (current.messages.length === 0) {
      closeMobileSidebar();
      questionInput.focus();
      return;
    }
    createConversation();
    renderAll();
    closeMobileSidebar();
    questionInput.focus();
  });

  function clearCurrentConversation() {
    if (isGenerating) return;
    const current = getActiveChat();
    current.messages = [];
    current.title = "New Conversation";
    saveConversations();
    renderAll();
    fetch(`${API_BASE}/api/history/${encodeURIComponent(current.id)}`, {
      method: "DELETE",
    }).catch(() => {});
  }

  clearChatBtn.addEventListener("click", clearCurrentConversation);
  clearAllHistoryBtn.addEventListener("click", clearCurrentConversation);

  suggestionsGrid.addEventListener("click", (ev) => {
    const card = ev.target.closest(".suggestion-card");
    if (!card) return;
    const question = card.getAttribute("data-question");
    if (question) {
      sendQuestion(question);
    }
  });

  questionInput.addEventListener("input", autoResizeInput);

  questionInput.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      if (!sendBtn.disabled) {
        sendQuestion(questionInput.value);
      }
    }
  });

  chatForm.addEventListener("submit", (ev) => {
    ev.preventDefault();
    sendQuestion(questionInput.value);
  });

  // Initialize
  renderAll();
  checkBackendHealth();
})();
