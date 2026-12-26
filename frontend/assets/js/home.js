/* ==========================================================================
   home.js
   ==========================================================================
   Fills the landing page with live data from the backend.

   WHY THE FACULTY AND COURSE CARDS ARE NOT WRITTEN INTO index.html
   ---------------------------------------------------------------
   They could be. It would be less code and the page would work with the
   backend switched off.

   They are loaded from the API instead because the alternative is two copies
   of the qualification list - one in qualifications.json that the chatbot
   reasons about, and one in the HTML that the visitor reads. The two would
   drift apart the first time somebody edited the JSON, and the site would
   then advertise an APS the chatbot disagreed with.

   This is the same rule the backend follows: one fact, one source.

   Every load below degrades rather than failing. If the backend is not
   running, the section shows a short message explaining how to start it,
   and the rest of the page is untouched.
   ========================================================================== */

(function () {
    "use strict";

    /* ----------------------------------------------------------------------
       Small helpers
       ---------------------------------------------------------------------- */

    /**
     * Build an element and set its text safely.
     *
     * textContent, never innerHTML, for anything that came from outside this
     * file. It is the single habit that makes cross-site scripting
     * impossible.
     */
    function element(tag, className, text) {
        const node = document.createElement(tag);

        if (className) node.className = className;
        if (text != null) node.textContent = text;

        return node;
    }

    function message(container, text) {
        container.replaceChildren(
            element("p", "text-muted text-center", text)
        );
        container.firstChild.style.gridColumn = "1/-1";
    }

    function backendDown(container) {
        message(
            container,
            "Could not load this from the server. Start the backend with " +
            "“uvicorn app.main:app --reload” and refresh the page."
        );
    }

    /* ----------------------------------------------------------------------
       Faculties
       ---------------------------------------------------------------------- */

    /* A one-line description per faculty. This is presentation copy, not data
       the chatbot reasons about, so it belongs in the frontend - but it is
       keyed on the faculty id from the API so a renamed faculty still matches. */
    const FACULTY_BLURB = {
        science: "Computing, agriculture, engineering and the health sciences.",
        commerce: "Accounting, business, administration and law.",
        education: "Teaching, from foundation phase through to senior school.",
        arts: "Social work, humanities, languages and the social sciences.",
    };

    const FACULTY_ICON = {
        science: "M12 2l1.5 5.5L19 9l-5.5 1.5L12 16l-1.5-5.5L5 9l5.5-1.5z",
        commerce: "M3 21h18M5 21V9l7-5 7 5v12M9 21v-6h6v6",
        education: "M22 10L12 5 2 10l10 5 10-5zM6 12v5c0 1.5 3 3 6 3s6-1.5 6-3v-5",
        arts: "M12 21s-7-4.35-7-10a4 4 0 017-2.65A4 4 0 0119 11c0 5.65-7 10-7 10z",
    };

    function iconSvg(path) {
        const namespace = "http://www.w3.org/2000/svg";
        const svg = document.createElementNS(namespace, "svg");

        svg.setAttribute("viewBox", "0 0 24 24");
        svg.setAttribute("fill", "none");
        svg.setAttribute("stroke", "currentColor");
        svg.setAttribute("stroke-width", "1.8");
        svg.setAttribute("stroke-linecap", "round");
        svg.setAttribute("stroke-linejoin", "round");
        svg.setAttribute("aria-hidden", "true");

        const shape = document.createElementNS(namespace, "path");
        shape.setAttribute("d", path);
        svg.appendChild(shape);

        return svg;
    }

    async function loadFaculties(qualifications) {
        const grid = document.getElementById("faculty-grid");

        if (!grid) return;

        let faculties;

        try {
            faculties = await api.faculties();
        } catch (error) {
            backendDown(grid);
            return;
        }

        if (!faculties.length) {
            message(grid, "No faculties are listed yet.");
            return;
        }

        // How many programmes sit in each faculty, counted from the
        // qualification list we already fetched rather than guessed at - and
        // counted the same way the Courses list shows them, so a card that
        // says "28 programmes" opens a list of 28.
        const counts = {};
        uniqueByName(qualifications || []).forEach(function (course) {
            counts[course.faculty] = (counts[course.faculty] || 0) + 1;
        });

        grid.replaceChildren();

        faculties.forEach(function (faculty) {
            const card = element("article", "card card--hover faculty reveal");

            const icon = element("div", "card__icon");
            icon.appendChild(iconSvg(FACULTY_ICON[faculty.id] || FACULTY_ICON.arts));
            card.appendChild(icon);

            card.appendChild(element("h3", null, faculty.name));
            card.appendChild(element(
                "p", null,
                FACULTY_BLURB[faculty.id] || "Programmes at the University of Zululand."
            ));

            const count = counts[faculty.id] || 0;
            const footer = element("div", "faculty__count");
            footer.appendChild(element(
                "span", null,
                count === 1 ? "1 programme listed" : count + " programmes listed"
            ));

            // The link covers the whole card (see .faculty__link in
            // home.css), so the card is one large target, while a keyboard
            // or screen-reader user still gets a real, labelled link.
            const link = element("a", "faculty__link", "View programmes");
            link.href = "#courses";
            link.setAttribute("aria-label", "View the programmes in the " + faculty.name);
            link.addEventListener("click", function (event) {
                event.preventDefault();
                showFaculty(faculty.id);

                const courses = document.getElementById("courses");
                if (courses) courses.scrollIntoView({ behavior: "smooth", block: "start" });
            });
            footer.appendChild(link);
            card.appendChild(footer);

            grid.appendChild(card);
        });

        revealNew(grid);
    }

    /* ----------------------------------------------------------------------
       Courses
       ---------------------------------------------------------------------- */

    /** The catalogue lists a few programmes twice; show each name once. */
    function uniqueByName(qualifications) {
        const seen = {};

        return qualifications.filter(function (course) {
            if (seen[course.name]) return false;
            seen[course.name] = true;
            return true;
        });
    }

    // Six programmes at first, six more per "Show more" click. A hundred
    // cards at once buries the section and makes the page endless on a phone.
    const COURSES_PER_PAGE = 6;

    let currentFaculty = null;
    let visibleLimit = COURSES_PER_PAGE;

    /**
     * Show only one faculty's programmes, or every programme for null.
     * Called by the faculty buttons above the list and by the faculty cards.
     * Choosing a faculty starts again at six; "Show more" passes keepLimit.
     */
    function showFaculty(facultyId, keepLimit) {
        const grid = document.getElementById("course-grid");
        const status = document.getElementById("course-status");

        if (!grid) return;

        if (!keepLimit) visibleLimit = COURSES_PER_PAGE;
        currentFaculty = facultyId || null;

        let matching = 0;
        let shown = 0;
        let facultyName = "";

        grid.querySelectorAll(".course").forEach(function (card) {
            const match = !facultyId || card.dataset.faculty === facultyId;
            const visible = match && matching < visibleLimit;

            if (match) matching += 1;
            card.hidden = !visible;

            if (visible) {
                shown += 1;
                // Cards hidden before they scrolled into view never got
                // their fade-in, so make sure a newly shown card is visible.
                card.classList.add("reveal--visible");
            }

            if (match) facultyName = facultyName || card.dataset.facultyName;
        });

        document.querySelectorAll("#course-filter .course-filter__button").forEach(function (button) {
            button.setAttribute("aria-pressed",
                                String((button.dataset.faculty || null) === (facultyId || null)));
        });

        if (status) {
            const programmes = matching === 1 ? "1 programme" : matching + " programmes";
            const where = facultyId ? " in the " + facultyName : "";
            status.textContent = shown < matching
                ? "Showing " + shown + " of " + programmes + where + "."
                : "Showing all " + programmes + where + ".";
        }

        buildMoreButtons(shown, matching);
    }

    /** "Show more" while programmes are hidden, "Show fewer" once expanded. */
    function buildMoreButtons(shown, matching) {
        const host = document.getElementById("course-more");

        if (!host) return;

        host.replaceChildren();

        if (shown < matching) {
            const remaining = matching - shown;
            const next = Math.min(COURSES_PER_PAGE, remaining);
            const more = element("button", "btn btn--primary",
                                 "Show " + next + " more (" + remaining + " left)");
            more.type = "button";
            more.addEventListener("click", function () {
                visibleLimit += COURSES_PER_PAGE;
                showFaculty(currentFaculty, true);
            });
            host.appendChild(more);

            const all = element("button", "btn btn--outline", "Show all " + matching);
            all.type = "button";
            all.addEventListener("click", function () {
                visibleLimit = Infinity;
                showFaculty(currentFaculty, true);
            });
            host.appendChild(all);
        } else if (matching > COURSES_PER_PAGE) {
            const fewer = element("button", "btn btn--outline", "Show fewer");
            fewer.type = "button";
            fewer.addEventListener("click", function () {
                showFaculty(currentFaculty);
                const courses = document.getElementById("courses");
                if (courses) courses.scrollIntoView({ behavior: "smooth", block: "start" });
            });
            host.appendChild(fewer);
        }
    }

    /** "All faculties" plus one button per faculty, each with its count. */
    function buildCourseFilter(courses, faculties) {
        const bar = document.getElementById("course-filter");

        if (!bar || !faculties || !faculties.length) return;

        bar.replaceChildren();

        function addButton(label, count, facultyId) {
            const button = element("button", "course-filter__button");
            button.type = "button";
            button.dataset.faculty = facultyId || "";
            button.appendChild(element("span", null, label));
            button.appendChild(element("span", "course-filter__count", String(count)));
            button.addEventListener("click", function () {
                showFaculty(facultyId);
            });
            bar.appendChild(button);
        }

        addButton("All faculties", courses.length, null);

        faculties.forEach(function (faculty) {
            const count = courses.filter(function (course) {
                return course.faculty === faculty.id;
            }).length;

            if (count) addButton(faculty.name, count, faculty.id);
        });
    }

    function loadCourses(qualifications, faculties) {
        const grid = document.getElementById("course-grid");

        if (!grid) return;

        if (!qualifications) {
            backendDown(grid);
            return;
        }

        if (!qualifications.length) {
            message(grid, "No programmes are listed yet.");
            return;
        }

        grid.replaceChildren();

        const courses = uniqueByName(qualifications);
        buildCourseFilter(courses, faculties);

        courses.forEach(function (course) {
            const card = element("article", "card card--hover course reveal");
            card.dataset.faculty = course.faculty;
            card.dataset.facultyName = course.faculty_name || "";

            const head = element("div", "course__head");

            const title = element("div");
            title.appendChild(element("h3", null, course.name));
            title.appendChild(element(
                "p", "text-sm text-muted",
                [course.code, course.department, course.duration_years
                    ? course.duration_years + (course.duration_years === 1 ? " year" : " years")
                    : null]
                    .filter(Boolean).join(" · ")
            ));
            head.appendChild(title);

            const aps = element("div", "course__aps");
            aps.appendChild(element("strong", null, course.min_aps));
            aps.appendChild(element("span", null, "APS"));
            head.appendChild(aps);

            card.appendChild(head);

            // Required subjects, written as a sentence rather than a dict.
            const required = course.required_subjects || {};
            const names = Object.keys(required);

            card.appendChild(element(
                "p", "course__requires",
                names.length
                    ? "Requires " + names.join(", ")
                    : "No specific subject requirements listed"
            ));

            const tags = element("div", "course__tags");
            (course.interests || []).forEach(function (interest) {
                tags.appendChild(element("span", "badge badge--gold", interest));
            });
            card.appendChild(tags);

            grid.appendChild(card);
        });

        revealNew(grid);
        showFaculty(null);
    }

    /* ----------------------------------------------------------------------
       Languages
       ---------------------------------------------------------------------- */

    async function loadLanguages() {
        const host = document.getElementById("language-chips");

        if (!host) return;

        let languages;

        try {
            languages = await api.languages();
        } catch (error) {
            host.replaceChildren(element(
                "span", "text-sm",
                "English, isiZulu, isiXhosa, siSwati, Sesotho and Afrikaans."
            ));
            return;
        }

        host.replaceChildren();

        languages.forEach(function (language) {
            const chip = element("span", "language-chip");

            // Every language is fully understood now: the language model
            // reads the learner's words and replies in the same language,
            // so there is no longer a "marks only" tier to show.
            chip.appendChild(element("span", "language-chip__dot"));
            chip.appendChild(element("span", null, language.name));
            chip.title = "Ask questions and send marks in " + language.name;

            host.appendChild(chip);
        });

        const note = element(
            "p", "text-sm mt-4",
            "No need to pick one - type in any of these and UniGuide " +
            "answers in the same language."
        );
        note.style.color = "var(--grey-300)";
        note.style.flexBasis = "100%";
        host.appendChild(note);
    }

    /* ----------------------------------------------------------------------
       The multilingual hero banner
       ----------------------------------------------------------------------
       Cycles a greeting through the six languages and lights up the matching
       language pill. Reduced-motion users see a still "Sawubona".
    */
    const GREETINGS = [
        { word: "Sawubona", lang: "isiZulu" },
        { word: "Molo", lang: "isiXhosa" },
        { word: "Dumela", lang: "Sesotho" },
        { word: "Hallo", lang: "Afrikaans" },
        { word: "Yebo", lang: "siSwati" },
        { word: "Hello", lang: "English" },
    ];

    function cycleGreeting() {
        const word = document.getElementById("hero-greeting");
        const pills = document.querySelectorAll("#hero-langs li");

        if (!word || !pills.length) return;
        if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

        let index = 0;

        setInterval(function () {
            index = (index + 1) % GREETINGS.length;
            const next = GREETINGS[index];

            word.classList.add("hero__greeting--out");

            setTimeout(function () {
                word.textContent = next.word;
                word.classList.remove("hero__greeting--out");

                pills.forEach(function (pill) {
                    pill.classList.toggle("is-active", pill.dataset.lang === next.lang);
                });
            }, 300);
        }, 2200);
    }

    /* ----------------------------------------------------------------------
       The hero figures
       ----------------------------------------------------------------------
       Counted from the live data rather than typed into the HTML, so the
       page cannot claim six programmes while the chatbot knows about four.
    */
    function updateStats(qualifications, faculties) {
        const programmes = document.querySelector('[data-stat="programmes"]');
        const facultyCount = document.querySelector('[data-stat="faculties"]');

        if (programmes && qualifications) {
            countUp(programmes, uniqueByName(qualifications).length);
        }

        if (facultyCount && faculties) {
            countUp(facultyCount, faculties.length);
        }
    }

    /** Count from zero to the real number. Skipped for reduced-motion users. */
    function countUp(node, target) {
        const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

        if (reduced || target > 200) {
            node.textContent = String(target);
            return;
        }

        const duration = 900;
        const started = performance.now();

        function frame(now) {
            const progress = Math.min((now - started) / duration, 1);
            // Ease out, so it slows as it arrives rather than stopping dead.
            const eased = 1 - Math.pow(1 - progress, 3);

            node.textContent = String(Math.round(eased * target));

            if (progress < 1) requestAnimationFrame(frame);
        }

        requestAnimationFrame(frame);
    }

    /* ----------------------------------------------------------------------
       Reveal cards that were added after the first observer ran
       ---------------------------------------------------------------------- */

    function revealNew(container) {
        const items = container.querySelectorAll(".reveal");

        if (!("IntersectionObserver" in window)) {
            items.forEach(function (item) { item.classList.add("reveal--visible"); });
            return;
        }

        const observer = new IntersectionObserver(function (entries) {
            entries.forEach(function (entry) {
                if (!entry.isIntersecting) return;

                entry.target.classList.add("reveal--visible");
                observer.unobserve(entry.target);
            });
        }, { threshold: 0.1 });

        items.forEach(function (item) { observer.observe(item); });
    }

    /* ----------------------------------------------------------------------
       The scroll-down button
       ---------------------------------------------------------------------- */

    function wireScrollButton() {
        const button = document.querySelector("[data-scroll-to]");

        if (!button) return;

        button.addEventListener("click", function () {
            const target = document.querySelector(button.getAttribute("data-scroll-to"));

            if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
        });
    }

    /* ----------------------------------------------------------------------
       Start
       ---------------------------------------------------------------------- */

    async function init() {
        wireScrollButton();
        cycleGreeting();
        loadLanguages();

        let qualifications = null;
        let faculties = null;

        try {
            qualifications = await api.qualifications();
        } catch (error) {
            qualifications = null;
        }

        try {
            faculties = await api.faculties();
        } catch (error) {
            faculties = null;
        }

        updateStats(qualifications, faculties);
        loadCourses(qualifications, faculties);
        loadFaculties(qualifications);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
