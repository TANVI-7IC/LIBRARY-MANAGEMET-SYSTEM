/* ==========================================================================
   Smart Library — Personal Bookshelf Interactions
   ========================================================================== */

(function () {
    "use strict";

    var tabButtons = document.querySelectorAll("[data-shelf-filter]");
    var sections = document.querySelectorAll("[data-shelf-section]");

    if (tabButtons.length && sections.length) {
        tabButtons.forEach(function (btn) {
            btn.addEventListener("click", function () {
                var target = btn.getAttribute("data-shelf-filter") || "all";
                tabButtons.forEach(function (b) {
                    var active = b === btn;
                    b.classList.toggle("is-active", active);
                    b.setAttribute("aria-pressed", active ? "true" : "false");
                });
                sections.forEach(function (sec) {
                    var key = sec.getAttribute("data-shelf-section");
                    sec.hidden = target !== "all" && key !== target;
                });
            });
        });
    }

    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
        form.addEventListener("submit", function (event) {
            var message = form.getAttribute("data-confirm");
            if (message && !window.confirm(message)) {
                event.preventDefault();
            }
        });
    });
})();
