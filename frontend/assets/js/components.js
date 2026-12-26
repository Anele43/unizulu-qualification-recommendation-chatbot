/* ==========================================================================
   components.js
   ==========================================================================
   The navigation bar and the footer, written once and injected into every
   page.

   WHY THESE ARE BUILT IN JAVASCRIPT RATHER THAN FETCHED FROM AN HTML FILE
   ----------------------------------------------------------------------
   The obvious approach is a `partials/nav.html` file pulled in with fetch().
   It does not work here: a browser refuses fetch() on a file:// page for
   security reasons, so every page would show an empty nav when opened by
   double-clicking - which is exactly how this project gets demonstrated when
   something goes wrong with the server.

   A <script src> tag has no such restriction. So the markup lives in this
   file, and every page gets an identical nav whether it is served by FastAPI,
   by Live Server, or opened straight off the disk.

   The cost is that the markup is inside template strings rather than in an
   .html file. The benefit is one definition instead of thirteen copies, and
   a site that cannot break because a partial did not load.
   ========================================================================== */

(function () {
    "use strict";

    /* ----------------------------------------------------------------------
       Where things are, relative to the page doing the asking
       ----------------------------------------------------------------------
       Pages sit at two depths - index.html at the root, and the app pages in
       pages/. Rather than making every page declare its own prefix, we work
       it out from the address.
    */
    const inPagesFolder = window.location.pathname.includes("/pages/");
    const root = inPagesFolder ? "../" : "";

    const LINKS = [
        { label: "Home", href: root + "index.html", id: "home" },
        { label: "APS Calculator", href: root + "pages/aps-calculator.html", id: "aps" },
        { label: "Faculties", href: root + "index.html#faculties", id: "faculties" },
        { label: "Courses", href: root + "index.html#courses", id: "courses" },
        { label: "About", href: root + "index.html#about", id: "about" },
        { label: "FAQ", href: root + "index.html#faq", id: "faq" },
        { label: "Contact", href: root + "index.html#contact", id: "contact" },
    ];

    /* ----------------------------------------------------------------------
       The crest, with a fallback
       ----------------------------------------------------------------------
       If assets/img/unizulu-logo.png has not been saved yet, the <img> fails
       to load and its onerror handler swaps in a gold "UZ" circle. The page
       never shows a broken-image icon.
    */
    function crest(size) {
        const pixels = size || 46;

        return (
            '<img src="' + root + 'assets/img/unizulu-logo.png" alt="" ' +
            'class="nav__crest" style="width:' + pixels + 'px;height:' + pixels + 'px" ' +
            'onerror="this.outerHTML=\'<span class=&quot;crest-fallback&quot; ' +
            'style=&quot;width:' + pixels + 'px;height:' + pixels + 'px&quot;>UZ</span>\'">'
        );
    }

    /* ----------------------------------------------------------------------
       The navigation bar
       ---------------------------------------------------------------------- */

    function buildNav(activeId) {
        const links = LINKS.map(function (link) {
            const active = link.id === activeId ? " nav__link--active" : "";
            return '<a class="nav__link' + active + '" href="' + link.href + '">' +
                   link.label + "</a>";
        }).join("");

        return (
            '<nav class="nav" id="site-nav">' +
              '<div class="nav__inner">' +
                '<a class="nav__brand" href="' + root + 'index.html">' +
                  crest(46) +
                  '<span class="nav__name">University of<br>Zululand</span>' +
                "</a>" +

                '<button class="nav__toggle" type="button" aria-expanded="false" ' +
                        'aria-controls="nav-links" aria-label="Open the menu">' +
                  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
                       'stroke-width="2" stroke-linecap="round">' +
                    '<path d="M3 6h18M3 12h18M3 18h18"/>' +
                  "</svg>" +
                "</button>" +

                '<div class="nav__links" id="nav-links">' + links + "</div>" +
              "</div>" +
            "</nav>"
        );
    }

    /* ----------------------------------------------------------------------
       The footer
       ---------------------------------------------------------------------- */

    function buildFooter() {
        const year = new Date().getFullYear();

        return (
            '<footer class="footer">' +
              '<div class="container">' +

                '<div class="footer__grid">' +
                  "<div>" +
                    '<div class="nav__brand" style="margin-bottom:var(--space-4)">' +
                      crest(40) +
                      '<span class="nav__name">University of<br>Zululand</span>' +
                    "</div>" +
                    '<p class="text-sm">Course Recommendation Chatbot &mdash; helping ' +
                    "grade 10 to 12 learners find the programme that fits their " +
                    "subjects, marks and interests.</p>" +
                  "</div>" +

                  "<div>" +
                    "<h4>Explore</h4>" +
                    "<ul>" +
                      '<li><a href="' + root + 'index.html#faculties">Faculties</a></li>' +
                      '<li><a href="' + root + 'index.html#courses">Courses</a></li>' +
                      '<li><a href="' + root + 'index.html#about">About</a></li>' +
                      '<li><a href="' + root + 'index.html#faq">FAQ</a></li>' +
                    "</ul>" +
                  "</div>" +

                  "<div>" +
                    "<h4>Get help</h4>" +
                    "<ul>" +
                      '<li><a href="' + root + 'pages/chatbot.html">Ask the chatbot</a></li>' +
                      '<li><a href="' + root + 'pages/aps-calculator.html">APS calculator</a></li>' +
                      '<li><a href="' + root + 'index.html#how">How it works</a></li>' +
                      '<li><a href="https://www.unizulu.ac.za" target="_blank" ' +
                          'rel="noopener">Apply at unizulu.ac.za</a></li>' +
                    "</ul>" +
                  "</div>" +

                  '<div id="contact">' +
                    "<h4>Contact UNIZULU</h4>" +
                    '<ul class="text-sm">' +
                      "<li>KwaDlangezwa Campus</li>" +
                      "<li>Private Bag X1001, KwaDlangezwa, 3886</li>" +
                      '<li><a href="tel:+27359026000">+27 35 902 6000</a></li>' +
                      '<li><a href="https://www.unizulu.ac.za" target="_blank" ' +
                          'rel="noopener">www.unizulu.ac.za</a></li>' +
                    "</ul>" +
                  "</div>" +
                "</div>" +

                '<div class="footer__bottom">' +
                  "<span>&copy; " + year + " University of Zululand &mdash; student project</span>" +
                  '<span><a href="' + root + 'index.html#about">How it works</a></span>' +
                "</div>" +
              "</div>" +
            "</footer>"
        );
    }

    /* ----------------------------------------------------------------------
       Behaviour
       ---------------------------------------------------------------------- */

    /** Solid navigation bar once the page has scrolled off the hero. */
    function watchScroll(nav, transparentAtTop) {
        if (!transparentAtTop) {
            nav.classList.add("nav--solid");
            return;
        }

        function update() {
            nav.classList.toggle("nav--solid", window.scrollY > 40);
        }

        update();
        window.addEventListener("scroll", update, { passive: true });
    }

    /** The hamburger menu on narrow screens. */
    function wireMenu(nav) {
        const toggle = nav.querySelector(".nav__toggle");
        const links = nav.querySelector(".nav__links");

        if (!toggle || !links) return;

        toggle.addEventListener("click", function () {
            const open = links.classList.toggle("nav__links--open");

            toggle.setAttribute("aria-expanded", String(open));
            toggle.setAttribute("aria-label", open ? "Close the menu" : "Open the menu");
        });

        // Tapping a link should close the menu, or the panel covers the
        // section the learner just asked to see.
        links.addEventListener("click", function (event) {
            if (event.target.closest("a")) {
                links.classList.remove("nav__links--open");
                toggle.setAttribute("aria-expanded", "false");
            }
        });
    }

    /* ----------------------------------------------------------------------
       Fade sections in as they scroll into view
       ----------------------------------------------------------------------
       IntersectionObserver rather than a scroll listener: the browser does
       the work off the main thread, so the page does not stutter. Anything
       marked .reveal starts faded and slides up once it is on screen.

       If the browser is too old to have IntersectionObserver, everything is
       simply shown - the content is never hidden behind a feature test.
    */
    function wireReveal() {
        const items = document.querySelectorAll(".reveal");

        if (!items.length) return;

        if (!("IntersectionObserver" in window)) {
            items.forEach(function (item) { item.classList.add("reveal--visible"); });
            return;
        }

        const observer = new IntersectionObserver(function (entries) {
            entries.forEach(function (entry) {
                if (!entry.isIntersecting) return;

                entry.target.classList.add("reveal--visible");
                observer.unobserve(entry.target);   // animate once, not every scroll
            });
        }, { threshold: 0.12, rootMargin: "0px 0px -60px 0px" });

        items.forEach(function (item) { observer.observe(item); });
    }

    /* ----------------------------------------------------------------------
       Set-up, run on every page
       ---------------------------------------------------------------------- */

    function init() {
        const navHost = document.querySelector("[data-nav]");
        const footerHost = document.querySelector("[data-footer]");

        if (navHost) {
            const activeId = navHost.getAttribute("data-nav") || "";
            const transparent = navHost.hasAttribute("data-nav-transparent");

            navHost.outerHTML = buildNav(activeId);

            const nav = document.getElementById("site-nav");
            watchScroll(nav, transparent);
            wireMenu(nav);
        }

        if (footerHost) {
            footerHost.outerHTML = buildFooter();
        }

        wireReveal();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }

    // Exposed so a page can rebuild the nav after signing in or out.
    window.siteComponents = { buildNav: buildNav, buildFooter: buildFooter };
})();
