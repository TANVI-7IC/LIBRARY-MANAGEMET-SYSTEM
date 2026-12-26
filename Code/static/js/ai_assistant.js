(function () {
    "use strict";

    var root = document.getElementById("smartlibAiRoot");
    if (!root) {
        return;
    }

    var launcher = document.getElementById("smartlibAiLauncher");
    var panel = document.getElementById("smartlibAiPanel");
    var closeBtn = document.getElementById("smartlibAiCloseBtn");
    var expandBtn = document.getElementById("smartlibAiExpandBtn");
    var historyBtn = document.getElementById("smartlibAiHistoryBtn");
    var closeHistoryBtn = document.getElementById("smartlibAiCloseHistoryBtn");
    var historyDrawer = document.getElementById("smartlibAiHistoryDrawer");
    var historyList = document.getElementById("smartlibAiHistoryList");
    var newBtn = document.getElementById("smartlibAiNewBtn");
    var clearBtn = document.getElementById("smartlibAiClearBtn");
    var clearConfirm = document.getElementById("smartlibAiClearConfirm");
    var clearCancel = document.getElementById("smartlibAiClearCancel");
    var clearConfirmBtn = document.getElementById("smartlibAiClearConfirmBtn");
    var alertBox = document.getElementById("smartlibAiAlert");
    var messagesBox = document.getElementById("smartlibAiMessages");
    var welcomeBox = document.getElementById("smartlibAiWelcome");
    var typingBox = document.getElementById("smartlibAiTyping");
    var suggestionsBox = document.getElementById("smartlibAiSuggestions");
    var form = document.getElementById("smartlibAiForm");
    var input = document.getElementById("smartlibAiInput");
    var sendBtn = document.getElementById("smartlibAiSendBtn");
    var modeButtons = Array.prototype.slice.call(root.querySelectorAll("[data-ai-mode]"));

    var csrfToken = root.getAttribute("data-csrf-token") || "";
    var activeMode = root.getAttribute("data-default-mode") || "librarian";
    var ebookId = root.getAttribute("data-ebook-id") || "";
    var activeSessionId = null;
    var isSending = false;

    function getCurrentReaderPage() {
        var pageInput = document.getElementById("pageJumpInput");
        if (pageInput && pageInput.value) {
            return pageInput.value;
        }
        return root.getAttribute("data-initial-page") || "";
    }

    function showError(msg) {
        if (!msg) {
            alertBox.hidden = true;
            alertBox.textContent = "";
            return;
        }
        alertBox.textContent = msg;
        alertBox.hidden = false;
    }

    function scrollMessagesToBottom() {
        messagesBox.scrollTop = messagesBox.scrollHeight;
    }

    function copyText(text, btn) {
        function markCopied() {
            var orig = btn.textContent;
            btn.textContent = "Copied";
            window.setTimeout(function () {
                btn.textContent = orig;
            }, 1400);
        }

        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).then(markCopied).catch(function () {
                fallbackCopy(text, markCopied);
            });
        } else {
            fallbackCopy(text, markCopied);
        }
    }

    function fallbackCopy(text, onDone) {
        var ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.select();
        try {
            document.execCommand("copy");
            onDone();
        } catch (_err) {}
        document.body.removeChild(ta);
    }

    function sendFeedback(messageId, rating, targetBtn, siblingBtn) {
        var url = root.getAttribute("data-feedback-url");
        fetch(url, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": csrfToken
            },
            body: JSON.stringify({ message_id: messageId, rating: rating })
        }).then(function (r) {
            if (!r.ok) {
                throw new Error("Could not save feedback.");
            }
            targetBtn.classList.add("is-selected");
            if (siblingBtn) {
                siblingBtn.classList.remove("is-selected");
            }
        }).catch(function () {});
    }

    function appendMessage(msg) {
        if (welcomeBox) {
            welcomeBox.hidden = true;
        }
        var row = document.createElement("div");
        row.className = "smartlib-ai-msg " + (msg.sender === "user" ? "is-user" : "is-assistant");

        var bubble = document.createElement("div");
        bubble.className = "smartlib-ai-bubble";
        bubble.textContent = msg.content || "";
        row.appendChild(bubble);

        if (msg.sender === "assistant") {
            var tools = document.createElement("div");
            tools.className = "smartlib-ai-msg-tools";

            var copyBtn = document.createElement("button");
            copyBtn.type = "button";
            copyBtn.className = "smartlib-ai-mini-btn";
            copyBtn.textContent = "Copy";
            copyBtn.setAttribute("aria-label", "Copy response");
            copyBtn.addEventListener("click", function () {
                copyText(msg.content || "", copyBtn);
            });
            tools.appendChild(copyBtn);

            if (msg.message_id) {
                var upBtn = document.createElement("button");
                upBtn.type = "button";
                upBtn.className = "smartlib-ai-mini-btn" + (msg.user_feedback === "helpful" ? " is-selected" : "");
                upBtn.textContent = "Helpful";
                upBtn.setAttribute("aria-label", "Mark response helpful");

                var downBtn = document.createElement("button");
                downBtn.type = "button";
                downBtn.className = "smartlib-ai-mini-btn" + (msg.user_feedback === "not_helpful" ? " is-selected" : "");
                downBtn.textContent = "Not helpful";
                downBtn.setAttribute("aria-label", "Mark response not helpful");

                upBtn.addEventListener("click", function () {
                    sendFeedback(msg.message_id, "helpful", upBtn, downBtn);
                });
                downBtn.addEventListener("click", function () {
                    sendFeedback(msg.message_id, "not_helpful", downBtn, upBtn);
                });
                tools.appendChild(upBtn);
                tools.appendChild(downBtn);
            }
            row.appendChild(tools);
        }

        messagesBox.appendChild(row);
        scrollMessagesToBottom();
    }

    function renderSuggestions(items) {
        suggestionsBox.textContent = "";
        (items || []).forEach(function (label) {
            var chip = document.createElement("button");
            chip.type = "button";
            chip.className = "smartlib-ai-chip";
            chip.textContent = label;
            chip.addEventListener("click", function () {
                input.value = label;
                submitPrompt(label);
            });
            suggestionsBox.appendChild(chip);
        });
    }

    function loadSuggestions() {
        var base = root.getAttribute("data-suggestions-url");
        var q = "?mode=" + encodeURIComponent(activeMode);
        if (ebookId) {
            q += "&ebook_id=" + encodeURIComponent(ebookId);
        }
        fetch(base + q)
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (data && data.ok) {
                    renderSuggestions(data.suggestions);
                }
            })
            .catch(function () {});
    }

    function setActiveMode(nextMode) {
        activeMode = nextMode;
        modeButtons.forEach(function (btn) {
            var match = btn.getAttribute("data-ai-mode") === nextMode;
            btn.classList.toggle("is-active", match);
            btn.setAttribute("aria-pressed", match ? "true" : "false");
        });
        loadSuggestions();
    }

    function resetToFreshConversation() {
        activeSessionId = null;
        clearConfirm.hidden = true;
        showError("");
        var items = Array.prototype.slice.call(messagesBox.querySelectorAll(".smartlib-ai-msg"));
        items.forEach(function (el) { el.remove(); });
        if (welcomeBox) {
            welcomeBox.hidden = false;
        }
    }

    function loadSessions() {
        var url = root.getAttribute("data-sessions-url");
        fetch(url)
            .then(function (r) { return r.json(); })
            .then(function (data) {
                historyList.textContent = "";
                var sessions = (data && data.sessions) || [];
                if (!sessions.length) {
                    var empty = document.createElement("div");
                    empty.style.fontSize = "12px";
                    empty.style.color = "#475569";
                    empty.textContent = "No saved conversations yet.";
                    historyList.appendChild(empty);
                    return;
                }
                sessions.forEach(function (s) {
                    var btn = document.createElement("button");
                    btn.type = "button";
                    btn.className = "smartlib-ai-history-item";
                    var titleSpan = document.createElement("span");
                    titleSpan.textContent = s.title || "Conversation";
                    var modeSpan = document.createElement("small");
                    modeSpan.textContent = (s.assistant_mode || "librarian").toUpperCase();
                    btn.appendChild(titleSpan);
                    btn.appendChild(modeSpan);
                    btn.addEventListener("click", function () {
                        openSession(s.session_id);
                    });
                    historyList.appendChild(btn);
                });
            })
            .catch(function () {});
    }

    function openSession(sid) {
        var tpl = root.getAttribute("data-session-detail-template");
        var url = tpl.replace("__SID__", encodeURIComponent(sid));
        fetch(url)
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data || !data.ok) {
                    return;
                }
                resetToFreshConversation();
                activeSessionId = data.session.session_id;
                setActiveMode(data.session.assistant_mode || activeMode);
                (data.messages || []).forEach(appendMessage);
                historyDrawer.hidden = true;
                historyBtn.setAttribute("aria-expanded", "false");
            })
            .catch(function () {});
    }

    function submitPrompt(overrideText) {
        if (isSending) {
            return;
        }
        var text = (typeof overrideText === "string" ? overrideText : input.value).trim();
        if (!text) {
            showError("Please enter a question before sending.");
            return;
        }
        showError("");
        isSending = true;
        sendBtn.disabled = true;
        typingBox.hidden = false;
        appendMessage({ sender: "user", content: text });
        input.value = "";

        fetch(root.getAttribute("data-chat-url"), {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": csrfToken
            },
            body: JSON.stringify({
                message: text,
                mode: activeMode,
                session_id: activeSessionId,
                ebook_id: ebookId || null,
                page_number: getCurrentReaderPage() || null
            })
        })
            .then(function (r) {
                return r.json().then(function (body) {
                    return { ok: r.ok, body: body };
                });
            })
            .then(function (res) {
                if (!res.ok || !res.body || !res.body.ok) {
                    showError((res.body && res.body.error) || "Unable to reach SmartLib AI right now.");
                    return;
                }
                if (res.body.session && res.body.session.session_id) {
                    activeSessionId = res.body.session.session_id;
                }
                if (res.body.message) {
                    appendMessage(res.body.message);
                }
                if (res.body.suggestions) {
                    renderSuggestions(res.body.suggestions);
                }
            })
            .catch(function () {
                showError("Network error while contacting SmartLib AI.");
            })
            .finally(function () {
                isSending = false;
                sendBtn.disabled = false;
                typingBox.hidden = true;
                input.focus();
            });
    }

    function openPanel() {
        panel.hidden = false;
        launcher.setAttribute("aria-expanded", "true");
        loadSuggestions();
        window.setTimeout(function () {
            input.focus();
        }, 40);
    }

    function closePanel() {
        panel.hidden = true;
        historyDrawer.hidden = true;
        clearConfirm.hidden = true;
        historyBtn.setAttribute("aria-expanded", "false");
        launcher.setAttribute("aria-expanded", "false");
        launcher.focus();
    }

    launcher.addEventListener("click", function () {
        if (panel.hidden) {
            openPanel();
        } else {
            closePanel();
        }
    });

    closeBtn.addEventListener("click", closePanel);

    expandBtn.addEventListener("click", function () {
        var expanded = panel.classList.toggle("is-expanded");
        expandBtn.setAttribute("aria-pressed", expanded ? "true" : "false");
    });

    historyBtn.addEventListener("click", function () {
        var willOpen = historyDrawer.hidden;
        historyDrawer.hidden = !willOpen;
        historyBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
        if (willOpen) {
            loadSessions();
        }
    });

    closeHistoryBtn.addEventListener("click", function () {
        historyDrawer.hidden = true;
        historyBtn.setAttribute("aria-expanded", "false");
    });

    newBtn.addEventListener("click", function () {
        resetToFreshConversation();
        input.focus();
    });

    clearBtn.addEventListener("click", function () {
        if (!activeSessionId) {
            resetToFreshConversation();
            return;
        }
        clearConfirm.hidden = false;
    });

    clearCancel.addEventListener("click", function () {
        clearConfirm.hidden = true;
    });

    clearConfirmBtn.addEventListener("click", function () {
        if (!activeSessionId) {
            resetToFreshConversation();
            return;
        }
        var tpl = root.getAttribute("data-session-clear-template");
        var url = tpl.replace("__SID__", encodeURIComponent(activeSessionId));
        fetch(url, {
            method: "POST",
            headers: { "X-CSRFToken": csrfToken }
        })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (data && data.ok) {
                    resetToFreshConversation();
                } else {
                    showError((data && data.error) || "Could not clear conversation.");
                }
            })
            .catch(function () {
                showError("Could not clear conversation.");
            });
    });

    modeButtons.forEach(function (btn) {
        btn.addEventListener("click", function () {
            setActiveMode(btn.getAttribute("data-ai-mode"));
        });
    });

    form.addEventListener("submit", function (e) {
        e.preventDefault();
        submitPrompt();
    });

    input.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            submitPrompt();
        }
    });

    document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && !panel.hidden) {
            closePanel();
        }
    });
})();
