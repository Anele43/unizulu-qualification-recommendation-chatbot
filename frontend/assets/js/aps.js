/* ==========================================================================
   aps.js - the APS calculator page
   ==========================================================================
   The learner picks subjects from drop-downs and types a percentage for each.
   The APS, every level and every programme verdict come from the backend
   (POST /calculator), which uses the same code as the chatbot. This file
   does no arithmetic on marks: two implementations of the APS would one day
   disagree, and the learner would be told one thing here and another by the
   chatbot.

   Every piece of text from the API goes in with textContent, never innerHTML.
   ========================================================================== */

(function () {
    "use strict";

    // Seven is a full National Senior Certificate: home language, first
    // additional language, maths or maths literacy, Life Orientation and
    // three more. Twelve leaves room for learners with extra subjects.
    const START_ROWS = 7;
    const MAX_ROWS = 12;
    const STORAGE_KEY = "unizulu_aps_calculator";

    const rowsHost = document.getElementById("rows");
    const form = document.getElementById("aps-form");
    const addButton = document.getElementById("add-row");
    const clearButton = document.getElementById("clear");
    const calculateButton = document.getElementById("calculate");
    const formError = document.getElementById("form-error");

    const empty = document.getElementById("empty");
    const output = document.getElementById("output");
    const filter = document.getElementById("filter");

    let subjects = [];

    /* ---- Subject names as a learner reads them ------------------------ */

    // Language names keep their own capitalisation: "isiZulu", not "Isizulu".
    const SPECIAL_LABELS = {
        isizulu: "isiZulu",
        isixhosa: "isiXhosa",
        siswati: "siSwati",
        itsonga: "Xitsonga",
        tshivenda: "Tshivenda",
    };

    function label(subject) {
        if (SPECIAL_LABELS[subject]) return SPECIAL_LABELS[subject];

        return subject
            .split(" ")
            .map(function (word) {
                return word === "and" ? word : word.charAt(0).toUpperCase() + word.slice(1);
            })
            .join(" ");
    }

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text != null) node.textContent = text;
        return node;
    }

    /* ---- Rows ---------------------------------------------------------- */

    function makeRow(subject, percentage) {
        const row = el("div", "aps-row");

        const select = el("select", "field__select");
        select.setAttribute("aria-label", "Subject");
        select.appendChild(new Option("Choose a subject", ""));
        subjects.forEach(function (name) {
            select.appendChild(new Option(label(name), name));
        });
        select.value = subject || "";

        const percentWrap = el("div", "aps-percent");
        const input = el("input", "field__input");
        input.type = "number";
        input.inputMode = "numeric";
        input.min = "0";
        input.max = "100";
        input.step = "1";
        input.setAttribute("aria-label", "Percentage");
        if (percentage != null && percentage !== "") input.value = percentage;
        percentWrap.appendChild(input);

        const remove = el("button", "aps-remove");
        remove.type = "button";
        remove.setAttribute("aria-label", "Remove this subject");
        remove.innerHTML =
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" ' +
            'stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';

        select.addEventListener("change", function () {
            refreshChoices();
            save();
        });
        input.addEventListener("input", function () {
            input.removeAttribute("aria-invalid");
            save();
        });
        remove.addEventListener("click", function () {
            if (rowsHost.children.length > 1) {
                row.remove();
            } else {
                select.value = "";
                input.value = "";
            }
            refreshChoices();
            save();
        });

        row.appendChild(select);
        row.appendChild(percentWrap);
        row.appendChild(remove);
        return row;
    }

    function rows() {
        return Array.prototype.slice.call(rowsHost.querySelectorAll(".aps-row"));
    }

    /** A subject chosen in one row cannot be chosen again in another. */
    function refreshChoices() {
        const chosen = rows().map(function (row) {
            return row.querySelector("select").value;
        });

        rows().forEach(function (row) {
            const select = row.querySelector("select");

            Array.prototype.forEach.call(select.options, function (option) {
                option.disabled = option.value !== "" &&
                    option.value !== select.value &&
                    chosen.indexOf(option.value) !== -1;
            });
        });

        addButton.disabled = rows().length >= Math.min(MAX_ROWS, subjects.length);
    }

    function addRow(subject, percentage) {
        rowsHost.appendChild(makeRow(subject, percentage));
        refreshChoices();
    }

    function resetRows(saved) {
        rowsHost.textContent = "";
        const start = saved && saved.length ? saved : [];

        start.forEach(function (entry) {
            addRow(entry.subject, entry.percentage);
        });

        while (rows().length < START_ROWS) addRow();
    }

    /* ---- Remembering the form on this device ---------------------------
       A convenience only: refreshing the page should not wipe what the
       learner typed. Nothing is sent anywhere, and it fails silently where
       storage is unavailable. */

    function save() {
        try {
            const entries = rows().map(function (row) {
                return {
                    subject: row.querySelector("select").value,
                    percentage: row.querySelector("input").value,
                };
            }).filter(function (entry) {
                return entry.subject || entry.percentage;
            });

            localStorage.setItem(STORAGE_KEY, JSON.stringify(entries));
        } catch (error) {
            /* storage unavailable */
        }
    }

    function load() {
        try {
            const raw = localStorage.getItem(STORAGE_KEY);
            return raw ? JSON.parse(raw) : [];
        } catch (error) {
            return [];
        }
    }

    /* ---- Reading the form ------------------------------------------------ */

    function showError(message) {
        formError.textContent = message || "";
    }

    /** {subject: percentage}, or null after flagging what is wrong. */
    function readMarks() {
        const marks = {};
        let problem = "";

        rows().forEach(function (row) {
            const select = row.querySelector("select");
            const input = row.querySelector("input");
            const raw = input.value.trim();

            if (!select.value && raw === "") return;

            if (!select.value) {
                problem = problem || "Choose a subject for every percentage you entered.";
                select.focus();
                return;
            }

            const value = Number(raw);

            if (raw === "" || !Number.isInteger(value) || value < 0 || value > 100) {
                input.setAttribute("aria-invalid", "true");
                problem = problem ||
                    "Enter a whole-number percentage from 0 to 100 for " + label(select.value) + ".";
                return;
            }

            marks[select.value] = value;
        });

        if (problem) {
            showError(problem);
            return null;
        }

        if (Object.keys(marks).length === 0) {
            showError("Choose at least one subject and enter its percentage.");
            return null;
        }

        showError("");
        return marks;
    }

    /* ---- Showing the result --------------------------------------------- */

    function plural(count, one, many) {
        return count + " " + (count === 1 ? one : many);
    }

    function renderBreakdown(result) {
        const body = document.getElementById("breakdown");
        body.textContent = "";

        result.subjects.forEach(function (row) {
            const tr = el("tr", row.counted ? "" : "is-excluded");
            tr.appendChild(el("td", "", label(row.subject)));
            tr.appendChild(el("td", "", row.percentage + "%"));

            const levelCell = el("td");
            levelCell.appendChild(el("span", "aps-level", String(row.level)));
            tr.appendChild(levelCell);

            tr.appendChild(el("td", "", row.counted ? "Yes" : "Not counted"));
            body.appendChild(tr);
        });

        const table = body.parentNode;
        const oldFoot = table.querySelector("tfoot");
        if (oldFoot) oldFoot.remove();

        const foot = el("tfoot");
        const tr = el("tr");
        tr.appendChild(el("td", "", "Total APS"));
        tr.appendChild(el("td"));
        tr.appendChild(el("td", "", String(result.aps)));
        tr.appendChild(el("td"));
        foot.appendChild(tr);
        table.appendChild(foot);
    }

    /** One collapsible block per faculty, in the catalogue's order. */
    function renderGroups(host, programmes, order, open, withReasons) {
        host.textContent = "";

        if (!programmes.length) {
            host.appendChild(el("p", "aps-none", withReasons
                ? "None - every programme your APS reaches, you fully qualify for."
                : "None yet. Check the list below for programmes that are one subject away, " +
                  "or ask UniGuide what you could improve."));
            return;
        }

        const groups = {};
        programmes.forEach(function (p) {
            (groups[p.faculty] = groups[p.faculty] || []).push(p);
        });

        const faculties = order.filter(function (id) { return groups[id]; })
            .concat(Object.keys(groups).filter(function (id) {
                return order.indexOf(id) === -1;
            }));

        faculties.forEach(function (id) {
            const members = groups[id];
            const details = el("details", "aps-faculty");
            details.open = open;

            const summary = el("summary");
            summary.appendChild(el("span", "", members[0].faculty_name || "Other"));
            summary.appendChild(el("span", "badge badge--info aps-faculty__count",
                                   String(members.length)));
            details.appendChild(summary);

            const list = el("ul", "aps-list");

            members.forEach(function (p) {
                const li = el("li");
                li.dataset.name = p.name.toLowerCase();

                li.appendChild(el("span", "aps-list__name", p.name));

                const meta = el("span", "aps-list__meta");
                meta.appendChild(el("span", "badge badge--gold", "APS " + p.min_aps));
                if (p.duration_years) {
                    meta.appendChild(el("span", "badge badge--info",
                                        plural(p.duration_years, "year", "years")));
                }
                li.appendChild(meta);

                if (withReasons && p.reasons && p.reasons.length) {
                    const reason = p.reasons.join("; ");
                    li.appendChild(el("span", "aps-list__reason",
                                      reason.charAt(0).toUpperCase() + reason.slice(1)));
                }

                list.appendChild(li);
            });

            details.appendChild(list);
            host.appendChild(details);
        });
    }

    function render(result) {
        const qualifyCount = result.qualify.length;
        const closeCount = result.aps_only.length;
        const facultyCount = new Set(result.qualify.map(function (p) {
            return p.faculty;
        })).size;

        document.getElementById("aps-value").textContent = String(result.aps);

        const summary = document.getElementById("aps-summary");
        summary.textContent = "";
        if (qualifyCount) {
            summary.append("You qualify for ");
            summary.appendChild(el("strong", "", plural(qualifyCount, "programme", "programmes")));
            summary.append(" across " + plural(facultyCount, "faculty", "faculties") + ".");
        } else {
            summary.append("You don't fully qualify for a programme yet with these marks.");
        }
        if (closeCount) {
            summary.append(" Your APS also reaches " +
                           plural(closeCount, "more programme", "more programmes") +
                           " that need a different subject or level.");
        }

        renderBreakdown(result);

        document.getElementById("qualify-title").textContent =
            "Programmes you qualify for (" + qualifyCount + ")";
        renderGroups(document.getElementById("qualify"), result.qualify,
                     result.faculty_order, true, false);

        document.getElementById("close-title").textContent =
            "Your APS is enough, but a subject is not (" + closeCount + ")";
        renderGroups(document.getElementById("close"), result.aps_only,
                     result.faculty_order, false, true);

        filter.value = "";
        empty.hidden = true;
        output.hidden = false;

        // On a phone the results are below the form; take the learner there.
        if (window.matchMedia("(max-width: 900px)").matches) {
            output.scrollIntoView({ behavior: "smooth", block: "start" });
        }
    }

    /* ---- Filtering the lists ------------------------------------------- */

    filter.addEventListener("input", function () {
        const term = filter.value.trim().toLowerCase();

        document.querySelectorAll(".aps-faculty").forEach(function (group) {
            let visible = 0;

            group.querySelectorAll("li").forEach(function (li) {
                const match = !term || li.dataset.name.indexOf(term) !== -1;
                li.hidden = !match;
                if (match) visible += 1;
            });

            group.hidden = visible === 0;
            if (term && visible) group.open = true;
        });
    });

    /* ---- Wiring --------------------------------------------------------- */

    form.addEventListener("submit", async function (event) {
        event.preventDefault();

        const marks = readMarks();
        if (!marks) return;

        calculateButton.disabled = true;
        calculateButton.setAttribute("aria-busy", "true");

        try {
            render(await api.calculateAps(marks));
        } catch (error) {
            showError(error.message);
        } finally {
            calculateButton.disabled = false;
            calculateButton.removeAttribute("aria-busy");
        }
    });

    addButton.addEventListener("click", function () {
        addRow();
        const last = rows()[rows().length - 1];
        if (last) last.querySelector("select").focus();
    });

    clearButton.addEventListener("click", function () {
        resetRows([]);
        save();
        showError("");
        output.hidden = true;
        empty.hidden = false;
    });

    async function start() {
        try {
            subjects = await api.calculatorSubjects();
        } catch (error) {
            showError(error.message);
            subjects = [];
        }

        resetRows(load());
    }

    start();
})();
