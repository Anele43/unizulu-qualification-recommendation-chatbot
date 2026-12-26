/* ==========================================================================
   chat.js
   ==========================================================================
   The conversation.

   Everything shown here comes from one call to POST /chat. The backend
   returns the reply text plus the reasoning behind it - which language it
   settled on, which intent won, what it extracted, and a trace of each
   pipeline stage. This file renders the reply and, on request, the reasoning.

   WHY textContent AND NEVER innerHTML FOR ANYTHING FROM OUTSIDE
   ------------------------------------------------------------
   A learner's own message goes straight back onto the page. If it were
   inserted as HTML, typing <img src=x onerror=...> into the chat box would
   run that code - and since the session token is in localStorage, it could be
   read and sent away. Building every bubble with createElement and
   textContent makes that impossible, which is the trade-off named at the top
   of api.js being paid for here.
   ========================================================================== */

(function () {
    "use strict";

    const messages = document.getElementById("messages");
    const composer = document.getElementById("composer");
    const input = document.getElementById("input");
    const sendButton = document.getElementById("send");
    const suggestionBar = document.getElementById("suggestions");
    const traceToggle = document.getElementById("toggle-trace");
    const restartButton = document.getElementById("restart");

    // Matches RECOMMENDATION_LIMIT in backend/app/config.py.
    const MAX_CARDS = 5;

    if (!messages) return;

    let showTrace = false;
    let busy = false;

    /* ======================================================================
       Building a message
       ====================================================================== */

    function avatar(who) {
        const node = document.createElement("span");
        node.className = "msg__avatar";
        node.setAttribute("aria-hidden", "true");

        if (who === "bot") {
            node.innerHTML =
                '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
                'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' +
                '<rect x="4" y="8" width="16" height="12" rx="2"/>' +
                '<path d="M12 8V4M9 14h.01M15 14h.01M9 17h6"/></svg>';
        } else {
            node.textContent = "You";
        }

        return node;
    }

    /**
     * Add one message to the log.
     *
     * `text` is set with textContent - see the note at the top of this file.
     */
    function addMessage(who, text, data) {
        const row = document.createElement("div");
        row.className = "msg msg--" + who;

        row.appendChild(avatar(who));

        const bubble = document.createElement("div");
        bubble.className = "msg__bubble";
        bubble.textContent = text;

        // Recommendation cards, when the reply carried a short list. A long
        // one ("every programme you qualify for", grouped by faculty) is
        // already written out in the reply text, and eighty cards under it
        // would only repeat it.
        if (data && data.recommendations && data.recommendations.length &&
            data.recommendations.length <= MAX_CARDS) {
            bubble.appendChild(recommendationList(data.recommendations));
        }

        // The pipeline trace, when the learner has asked to see it.
        if (showTrace && data && data.trace && data.trace.length) {
            bubble.appendChild(traceBlock(data));
        }

        row.appendChild(bubble);
        messages.appendChild(row);

        // Keep the newest message in view.
        messages.scrollTop = messages.scrollHeight;

        return row;
    }

    function recommendationList(recommendations) {
        const list = document.createElement("div");
        list.className = "rec-list";

        recommendations.forEach(function (rec) {
            const card = document.createElement("div");
            card.className = "rec" + (rec.eligible ? " rec--eligible" : "");

            const head = document.createElement("div");
            head.className = "rec__head";

            const name = document.createElement("span");
            name.className = "rec__name";
            name.textContent = rec.name;
            head.appendChild(name);

            const badge = document.createElement("span");
            badge.className = "badge " + (rec.eligible ? "badge--success" : "badge--warning");
            // A tick or a dash as well as the colour, because colour alone is
            // not readable for everyone.
            badge.textContent = rec.eligible ? "✓ You qualify" : "Not yet";
            head.appendChild(badge);

            card.appendChild(head);

            const reason = document.createElement("div");
            reason.className = "rec__reason";
            reason.textContent = "APS " + rec.aps_achieved + " of " +
                                 rec.aps_required + " — " +
                                 (rec.reasons || []).join("; ");
            card.appendChild(reason);

            list.appendChild(card);
        });

        return list;
    }

    function traceBlock(data) {
        const block = document.createElement("div");
        block.className = "trace";

        const title = document.createElement("div");
        title.className = "trace__title";
        title.textContent = "How this answer was worked out";
        block.appendChild(title);

        data.trace.forEach(function (line) {
            const row = document.createElement("span");
            row.className = "trace__line";
            row.textContent = line;
            block.appendChild(row);
        });

        return block;
    }

    /* ---- The typing indicator --------------------------------------------
       Shown while the request is in flight. It is honest rather than
       decorative: the backend may be waiting on the language model, and
       without it the page looks frozen. */

    function showTyping() {
        const row = document.createElement("div");
        row.className = "msg msg--bot";
        row.id = "typing";

        row.appendChild(avatar("bot"));

        const bubble = document.createElement("div");
        bubble.className = "msg__bubble typing";
        bubble.innerHTML = "<span></span><span></span><span></span>";
        bubble.setAttribute("aria-label", "The assistant is typing");

        row.appendChild(bubble);
        messages.appendChild(row);
        messages.scrollTop = messages.scrollHeight;
    }

    function hideTyping() {
        const row = document.getElementById("typing");
        if (row) row.remove();
    }

    /* ======================================================================
       Sending
       ====================================================================== */

    async function send(text) {
        if (busy || !text.trim()) return;

        busy = true;
        sendButton.disabled = true;

        addMessage("learner", text.trim());

        input.value = "";
        input.style.height = "auto";

        showTyping();

        try {
            // No language is sent: the learner just types in whichever
            // language they like, and the backend works it out.
            const reply = await api.sendMessage(text.trim(), null);

            hideTyping();
            addMessage("bot", reply.reply, reply);

            updateSuggestions(reply);

        } catch (error) {
            hideTyping();

            addMessage("bot", error.message);
        } finally {
            busy = false;
            sendButton.disabled = false;
            input.focus();
        }
    }

    /* ======================================================================
       Suggestions
       ====================================================================== */

    const OPENING_SUGGESTIONS = [
        "What can I study?",
        "What does nursing require?",
        "Which subjects should I take for computer science?",
        "What faculties are there?",
        "How do I apply?",
    ];

    function updateSuggestions(reply) {
        // After a reply, offer the next question that actually makes sense
        // rather than the same five every time.
        let next = [];

        if (reply && reply.target) {
            next = ["Am I on track?", "What else could I study?",
                    "Which subjects should I improve?"];
        } else if (reply && reply.recommendations && reply.recommendations.length) {
            next = ["What does the first one require?",
                    "I want to study nursing", "How do I apply?"];
        } else if (reply && reply.intent === "ask_recommendation") {
            next = ["maths 68, english 72, life sciences 64",
                    "What subjects do I need for law?"];
        } else {
            next = OPENING_SUGGESTIONS.slice(0, 3);
        }

        renderSuggestions(next);
    }

    function renderSuggestions(items) {
        suggestionBar.replaceChildren();

        items.forEach(function (text) {
            const chip = document.createElement("button");
            chip.type = "button";
            chip.className = "suggestion";
            chip.textContent = text;

            chip.addEventListener("click", function () { send(text); });

            suggestionBar.appendChild(chip);
        });
    }

    /* ======================================================================
       Set-up
       ====================================================================== */

    function greet() {
        const opening =
            "Hello! 👋 I'm UniGuide. " +
            "Type your subjects and marks (for example: maths 72, english 65) " +
            "and I'll show every programme you qualify for, or ask me about " +
            "any programme, faculty or department.";

        addMessage("bot", opening);
        renderSuggestions(OPENING_SUGGESTIONS.slice(0, 4));
    }

    /* ---- The composer ------------------------------------------------- */

    // Grow the box as the message gets longer, up to the CSS max-height.
    input.addEventListener("input", function () {
        input.style.height = "auto";
        input.style.height = Math.min(input.scrollHeight, 120) + "px";
    });

    // Enter sends; Shift+Enter makes a new line. This is what people expect
    // from a chat box, and getting it the wrong way round is infuriating.
    input.addEventListener("keydown", function (event) {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            send(input.value);
        }
    });

    composer.addEventListener("submit", function (event) {
        event.preventDefault();
        send(input.value);
    });

    /* ---- Header buttons ------------------------------------------------ */

    traceToggle.addEventListener("click", function () {
        showTrace = !showTrace;

        traceToggle.setAttribute("aria-pressed", String(showTrace));
        traceToggle.title = showTrace
            ? "Hide how the answer was worked out"
            : "Show how the answer was worked out";

        addMessage("bot", showTrace
            ? "Reasoning is on. Every answer from here will show which module " +
              "decided what, in order."
            : "Reasoning is off.");
    });

    restartButton.addEventListener("click", async function () {
        restartButton.disabled = true;

        try {
            await api.resetConversation();
        } catch (error) {
            // Losing the server-side conversation is not worth blocking on.
        }

        messages.replaceChildren();
        greet();

        restartButton.disabled = false;
    });

    /* ---- Go ------------------------------------------------------------- */

    greet();
    input.focus();
})();
