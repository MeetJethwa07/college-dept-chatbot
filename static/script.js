const chatWindow = document.getElementById("chat-window");
const chatForm   = document.getElementById("chat-form");
const userInput  = document.getElementById("user-input");

// ── Markdown parser ──────────────────────────────────────────────────────────
function renderReply(bubble, text) {
    const container = document.createElement("div");
    container.className = "answer-content";
    let list = null;
    for (const raw of text.split(/\r?\n/)) {
        const line = raw.trim();
        if (!line) { list = null; continue; }
        const item = line.match(/^(?:([-*])|(\d+)[.)])\s+(.+)$/);
        let node;
        let content;
        if (item) {
            const tag = item[1] ? "ul" : "ol";
            if (!list || list.localName !== tag) {
                list = document.createElement(tag);
                container.append(list);
            }
            node = document.createElement("li");
            list.append(node);
            content = item[3];
        } else {
            list = null;
            const heading = line.match(/^#{1,6}\s+(.+)$/);
            node = document.createElement(heading ? "h3" : "p");
            container.append(node);
            content = heading ? heading[1] : line;
        }
        for (const part of content.split(/(\*\*[^*]+\*\*|\*[^*]+\*)/g)) {
            const bold = part.startsWith("**") && part.endsWith("**") && part.length > 4;
            const italic = !bold && part.startsWith("*") && part.endsWith("*") && part.length > 2;
            const value = bold ? part.slice(2,-2) : italic ? part.slice(1,-1) : part;
            const plain = value.replace(/&lt;/g,"<").replace(/&gt;/g,">").replace(/&amp;/g,"&");
            if (bold || italic) {
                const el = document.createElement(bold ? "strong" : "em");
                el.textContent = plain;
                node.append(el);
            } else node.append(document.createTextNode(plain));
        }
    }
    bubble.append(container);
}

// ── Add message bubble ───────────────────────────────────────────────────────
function addMessage(text, sender = "bot") {
    const msg    = document.createElement("div");
    msg.classList.add("message", sender);

    const avatar = document.createElement("div");
    avatar.classList.add("avatar");
    avatar.textContent = sender === "user" ? "🧑" : "🤖";

    const bubble = document.createElement("div");
    bubble.classList.add("bubble");
    if (sender === "bot") renderReply(bubble, text);
    else bubble.textContent = text;

    if (sender === "user") {
        msg.appendChild(bubble);
        msg.appendChild(avatar);
    } else {
        msg.appendChild(avatar);
        msg.appendChild(bubble);
    }

    chatWindow.appendChild(msg);
    chatWindow.scrollTop = chatWindow.scrollHeight;
}

// ── Source links pill (clickable toggle) ────────────────────────────────────
function buildSourcesUI(sources) {
    if (!Array.isArray(sources)) return null;
    sources = sources.filter(value => {
        try { return typeof value === "string" && new URL(value).protocol === "https:"; }
        catch { return false; }
    });
    if (!sources.length) return null;

    // Wrapper
    const wrapper = document.createElement("div");
    wrapper.classList.add("sources-wrapper");

    // Pill button
    const pill = document.createElement("button");
    pill.classList.add("sources-pill");
    pill.innerHTML = `🔗 <span>${sources.length} Source${sources.length > 1 ? "s" : ""}</span>`;

    // Dropdown panel
    const panel = document.createElement("div");
    panel.classList.add("sources-panel");
    panel.style.display = "none";

    sources.forEach((url, i) => {
        const slug  = url.replace(/\/$/, "").split("/").pop();
        const label = slug
            ? slug.replace(/-/g, " ").replace(/\b\w/g, c => c.toUpperCase())
            : `Source ${i + 1}`;

        const link = document.createElement("a");
        link.href        = url;
        link.target      = "_blank";
        link.rel         = "noopener noreferrer";
        link.textContent = `↗ ${label}`;
        link.classList.add("source-link-item");

        panel.appendChild(link);
    });

    // Toggle on click
    pill.addEventListener("click", () => {
        const isOpen = panel.style.display === "block";
        panel.style.display = isOpen ? "none" : "block";
        pill.classList.toggle("active", !isOpen);
    });

    wrapper.appendChild(pill);
    wrapper.appendChild(panel);
    return wrapper;
}

// ── Submit handler ───────────────────────────────────────────────────────────
chatForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = userInput.value.trim();
    if (!text) return;

    addMessage(text, "user");
    userInput.value = "";

    // Typing indicator
    const typingEl = document.createElement("div");
    typingEl.classList.add("message", "bot");

    const tAvatar = document.createElement("div");
    tAvatar.classList.add("avatar");
    tAvatar.textContent = "🤖";

    const tBubble = document.createElement("div");
    tBubble.classList.add("bubble", "typing");
    tBubble.innerHTML = '<span></span><span></span><span></span>';

    typingEl.appendChild(tAvatar);
    typingEl.appendChild(tBubble);
    chatWindow.appendChild(typingEl);
    chatWindow.scrollTop = chatWindow.scrollHeight;

    try {
        const response = await fetch("/chat", {
            method:  "POST",
            headers: { "Content-Type": "application/json" },
            body:    JSON.stringify({ message: text }),
        });

        const data = await response.json();
        typingEl.remove();

        // Separate reply text from source HTML (sent by backend)
        // We now handle sources purely in JS — strip any old source HTML
        let replyText = (data.reply || "No reply from server.")
            .replace(/<div class="sources-box">[\s\S]*?<\/div>/g, "")
            .trim();

        // Build bot message
        const msg    = document.createElement("div");
        msg.classList.add("message", "bot");

        const avatar = document.createElement("div");
        avatar.classList.add("avatar");
        avatar.textContent = "🤖";

        const bubble = document.createElement("div");
        bubble.classList.add("bubble");
        renderReply(bubble, replyText);

        msg.appendChild(avatar);
        msg.appendChild(bubble);

        // Attach sources pill if sources came back
        if (data.sources && data.sources.length > 0) {
            const sourcesUI = buildSourcesUI(data.sources);
            if (sourcesUI) bubble.appendChild(sourcesUI);
        }

        chatWindow.appendChild(msg);
        chatWindow.scrollTop = chatWindow.scrollHeight;

    } catch (err) {
        typingEl.remove();
        addMessage("⚠️ Error: could not reach the server.", "bot");
        console.error(err);
    }
});