/* ==========================================================================
   api.js
   ==========================================================================
   The only file in the frontend that knows the backend exists.

   Every page calls functions like `api.sendMessage(...)` or `api.faculties()`.
   None of them build a URL, set a header, or know what a status code is. That
   boundary is the frontend mirror of app/db/repository.py on the backend: one
   file to change if an endpoint moves, and one file to read to see every
   request the site can make.

   NO ACCOUNTS
   -----------
   The site has no sign-in. Every visitor is anonymous, and the chatbot
   remembers their marks for the conversation only, keyed by the id below.
   Text from a learner or from the API is still inserted with `textContent`,
   never `innerHTML` - see `escapeHtml`.
   ========================================================================== */

const api = (function () {
    "use strict";

    /* ----------------------------------------------------------------------
       Where is the backend?
       ----------------------------------------------------------------------
       Two situations, handled automatically so nobody has to remember to edit
       a URL before a demonstration:

         1. FastAPI is serving these pages, so the site and the API share an
            origin. Relative URLs work and there is no CORS involved at all.
         2. The page was opened straight from the file system (file://) or
            from Live Server on another port. Then we must name the backend
            explicitly.
    */
    const BASE = (function () {
        if (window.location.protocol === "file:") {
            return "http://127.0.0.1:8000";
        }

        // Served by VS Code Live Server (ports 5500 and up). Point at the
        // API's own port on the SAME machine the page came from - on a phone
        // over Wi-Fi, 127.0.0.1 would be the phone itself. Any other port is
        // FastAPI serving the site itself, whatever port it was started on.
        const LIVE_SERVER_PORTS = ["5500", "5501", "5502"];

        if (LIVE_SERVER_PORTS.includes(window.location.port)) {
            return "http://" + window.location.hostname + ":8000";
        }

        return "";
    })();

    const SESSION_KEY = "unizulu_session_id";

    // The site used to have accounts. A browser that signed in back then
    // still holds the old token; remove it so every visit is anonymous.
    try {
        localStorage.removeItem("unizulu_token");
        localStorage.removeItem("unizulu_learner");
    } catch (error) {
        /* storage unavailable - nothing stored either */
    }

    /* ----------------------------------------------------------------------
       Stored state
       ---------------------------------------------------------------------- */

    /* The conversation id, so the chatbot remembers marks across messages.
       Generated once per browser and kept, so closing the tab does not start
       the conversation over. */
    function conversationId() {
        try {
            let id = localStorage.getItem(SESSION_KEY);

            if (!id) {
                id = "web-" + Math.random().toString(36).slice(2, 11);
                localStorage.setItem(SESSION_KEY, id);
            }

            return id;
        } catch (error) {
            return "web-anonymous";
        }
    }

    /* ----------------------------------------------------------------------
       One request function, used by everything below
       ---------------------------------------------------------------------- */

    /**
     * An error carrying the HTTP status, so callers can tell a bad request
     * (4xx) from "the server is down" (0) without parsing message text.
     */
    class ApiError extends Error {
        constructor(message, status, detail) {
            super(message);
            this.name = "ApiError";
            this.status = status;
            this.detail = detail;
        }
    }

    async function request(path, options = {}) {
        const headers = { "Content-Type": "application/json" };

        let response;

        try {
            response = await fetch(BASE + path, {
                method: options.method || "GET",
                headers: headers,
                body: options.body ? JSON.stringify(options.body) : undefined,
            });
        } catch (error) {
            // fetch only rejects when the request never reached a server:
            // wrong port, backend not started, no network.
            throw new ApiError(
                "Could not reach the server. Is the backend running? " +
                "Start it with: uvicorn app.main:app --reload",
                0,
                null
            );
        }

        if (response.status === 204) {
            return null;
        }

        let payload = null;

        try {
            payload = await response.json();
        } catch (error) {
            payload = null;
        }

        if (!response.ok) {
            throw new ApiError(readableError(payload, response.status),
                               response.status, payload);
        }

        return payload;
    }

    /**
     * Turn FastAPI's error shapes into one sentence a learner can read.
     *
     * FastAPI returns `detail` as a string for our own HTTPExceptions, and as
     * a list of field objects for validation failures. Both arrive here.
     */
    function readableError(payload, status) {
        if (!payload) {
            return "Something went wrong (" + status + "). Please try again.";
        }

        const detail = payload.detail;

        if (typeof detail === "string") {
            return detail;
        }

        if (Array.isArray(detail)) {
            return detail
                .map(function (item) {
                    if (typeof item === "string") return item;

                    // A pydantic validation error: name the field it is about.
                    const field = Array.isArray(item.loc)
                        ? item.loc[item.loc.length - 1]
                        : null;
                    const message = item.msg || "is not valid";

                    return field ? prettyField(field) + ": " + message : message;
                })
                .join(" ");
        }

        return "Something went wrong (" + status + "). Please try again.";
    }

    function prettyField(name) {
        return String(name)
            .replace(/_/g, " ")
            .replace(/^./, function (c) { return c.toUpperCase(); });
    }

    /* ----------------------------------------------------------------------
       Escaping
       ----------------------------------------------------------------------
       Used wherever text must go into markup rather than into textContent.
       Prefer textContent; use this only when building a string of HTML is
       genuinely the clearest option, and never on text a learner typed.
    */
    function escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = String(text == null ? "" : text);
        return div.innerHTML;
    }

    /* ----------------------------------------------------------------------
       Reference data and the chatbot
       ---------------------------------------------------------------------- */

    function qualifications() {
        return request("/qualifications");
    }

    function faculties() {
        return request("/faculties");
    }

    function languages() {
        return request("/languages");
    }

    function health() {
        return request("/health");
    }

    function subjectAdvice(code) {
        return request("/qualifications/" + encodeURIComponent(code) + "/subjects");
    }

    /* ----------------------------------------------------------------------
       The APS calculator page
       ---------------------------------------------------------------------- */

    function calculatorSubjects() {
        return request("/calculator/subjects");
    }

    /** marks: { "mathematics": 72, "english": 65, ... } */
    function calculateAps(marks) {
        return request("/calculator", {
            method: "POST",
            body: { subjects: marks },
        });
    }

    function sendMessage(message, language) {
        return request("/chat", {
            method: "POST",
            body: {
                message: message,
                session_id: conversationId(),
                language: language || null,
            },
        });
    }

    function resetConversation() {
        return request("/chat/session/" + encodeURIComponent(conversationId()), {
            method: "DELETE",
        });
    }

    /* ---------------------------------------------------------------------- */

    return {
        BASE: BASE,
        ApiError: ApiError,

        conversationId: conversationId,
        escapeHtml: escapeHtml,

        qualifications: qualifications,
        faculties: faculties,
        languages: languages,
        health: health,
        subjectAdvice: subjectAdvice,

        calculatorSubjects: calculatorSubjects,
        calculateAps: calculateAps,

        sendMessage: sendMessage,
        resetConversation: resetConversation,
    };
})();
