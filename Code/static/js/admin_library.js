/* ==========================================================================
   Smart Library Management System — Admin UI Interactions
   ========================================================================== */

(function () {
    "use strict";

    var THEME_KEY = "smartlib_admin_theme";

    function applyTheme(theme) {
        var resolved = theme === "dark" ? "dark" : "light";
        document.documentElement.setAttribute("data-theme", resolved);

        var toggleBtn = document.getElementById("themeToggleBtn");
        if (toggleBtn) {
            toggleBtn.setAttribute("aria-pressed", resolved === "dark" ? "true" : "false");
            var labelEl = toggleBtn.querySelector("[data-theme-label]");
            var sunEl = toggleBtn.querySelector("[data-theme-icon='sun']");
            var moonEl = toggleBtn.querySelector("[data-theme-icon='moon']");
            if (labelEl) {
                labelEl.textContent = resolved === "dark" ? "Ivory Mode" : "Night Mode";
            }
            if (sunEl && moonEl) {
                if (resolved === "dark") {
                    sunEl.removeAttribute("hidden");
                    moonEl.setAttribute("hidden", "");
                } else {
                    sunEl.setAttribute("hidden", "");
                    moonEl.removeAttribute("hidden");
                }
            }
        }
    }

    function initThemeToggle() {
        var saved = "light";
        try {
            saved = localStorage.getItem(THEME_KEY) || "light";
        } catch (_err) {
            saved = "light";
        }
        applyTheme(saved);

        var toggleBtn = document.getElementById("themeToggleBtn");
        if (!toggleBtn) {
            return;
        }
        toggleBtn.addEventListener("click", function () {
            var current = document.documentElement.getAttribute("data-theme") || "light";
            var next = current === "dark" ? "light" : "dark";
            applyTheme(next);
            try {
                localStorage.setItem(THEME_KEY, next);
            } catch (_err) {
                /* ignore storage restriction */
            }
        });
    }

    function initMobileDrawer() {
        var sidebar = document.getElementById("adminSidebar");
        var backdrop = document.getElementById("sidebarBackdrop");
        var openBtn = document.getElementById("mobileMenuBtn");
        var closeBtn = document.getElementById("sidebarCloseBtn");

        if (!sidebar || !openBtn) {
            return;
        }

        function setOpen(isOpen) {
            sidebar.classList.toggle("is-open", isOpen);
            if (backdrop) {
                backdrop.classList.toggle("is-visible", isOpen);
            }
            openBtn.setAttribute("aria-expanded", isOpen ? "true" : "false");
            if (isOpen && closeBtn) {
                closeBtn.focus();
            } else if (!isOpen && document.activeElement && sidebar.contains(document.activeElement)) {
                openBtn.focus();
            }
        }

        openBtn.addEventListener("click", function () {
            setOpen(!sidebar.classList.contains("is-open"));
        });

        if (closeBtn) {
            closeBtn.addEventListener("click", function () {
                setOpen(false);
            });
        }

        if (backdrop) {
            backdrop.addEventListener("click", function () {
                setOpen(false);
            });
        }

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
                setOpen(false);
            }
        });
    }

    function initSearchBar() {
        var form = document.getElementById("topbarSearchForm");
        var scopeSelect = document.getElementById("globalSearchScope");
        var queryInput = document.getElementById("globalSearchInput");
        var filterBar = document.getElementById("memberFilterBar");
        var filterMsg = document.getElementById("memberFilterStatusText");
        var clearBtn = document.getElementById("clearMemberFilterBtn");

        if (!form || !scopeSelect || !queryInput) {
            return;
        }

        function updatePlaceholder() {
            if (scopeSelect.value === "members") {
                queryInput.placeholder = "Filter visible member rows on this page...";
            } else {
                queryInput.placeholder = "Search books by title, author, category, ID...";
            }
        }

        function clearMemberFilter() {
            var rows = document.querySelectorAll("[data-searchable-member]");
            rows.forEach(function (row) {
                row.classList.remove("row-filtered-out");
            });
            if (filterBar) {
                filterBar.hidden = true;
            }
        }

        function applyMemberFilter(rawTerm) {
            var term = (rawTerm || "").trim().toLowerCase();
            var rows = document.querySelectorAll("[data-searchable-member]");

            if (!term) {
                clearMemberFilter();
                return;
            }

            if (rows.length === 0) {
                if (filterBar && filterMsg) {
                    filterMsg.textContent = "No member rows are loaded on this overview. Open Members Directory to inspect all member records.";
                    filterBar.hidden = false;
                }
                return;
            }

            var matches = 0;
            rows.forEach(function (row) {
                var hay = (row.getAttribute("data-searchable-member") || "").toLowerCase();
                var matched = hay.indexOf(term) !== -1;
                row.classList.toggle("row-filtered-out", !matched);
                if (matched) {
                    matches += 1;
                }
            });

            if (filterBar && filterMsg) {
                filterMsg.textContent = "Filtered " + matches + " of " + rows.length + " visible dashboard rows matching \"" + rawTerm.trim() + "\" (overview rows only).";
                filterBar.hidden = false;
            }
        }

        scopeSelect.addEventListener("change", function () {
            updatePlaceholder();
            if (scopeSelect.value === "books") {
                clearMemberFilter();
            } else if (queryInput.value.trim()) {
                applyMemberFilter(queryInput.value);
            }
        });

        queryInput.addEventListener("input", function () {
            if (scopeSelect.value === "members") {
                applyMemberFilter(queryInput.value);
            }
        });

        form.addEventListener("submit", function (event) {
            if (scopeSelect.value === "members") {
                event.preventDefault();
                applyMemberFilter(queryInput.value);
            }
        });

        if (clearBtn) {
            clearBtn.addEventListener("click", function () {
                queryInput.value = "";
                clearMemberFilter();
                queryInput.focus();
            });
        }

        updatePlaceholder();
    }

    document.addEventListener("DOMContentLoaded", function () {
        initThemeToggle();
        initMobileDrawer();
        initSearchBar();
    });
})();
