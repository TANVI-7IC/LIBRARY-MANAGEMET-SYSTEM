/* ==========================================================================
   BookLoop 2.0 – Accessible UI Primitives (Zero External Dependencies)
   ========================================================================== */

(function () {
    "use strict";

    document.addEventListener("DOMContentLoaded", function () {
        initMobileNavigation();
        initToastDismissal();
        initConfirmationDialogs();
        initFormLoadingStates();
    });

    function initMobileNavigation() {
        var toggle = document.getElementById("blNavToggle");
        var nav = document.getElementById("blPrimaryNav");
        if (!toggle || !nav) return;

        toggle.addEventListener("click", function () {
            var expanded = toggle.getAttribute("aria-expanded") === "true";
            toggle.setAttribute("aria-expanded", String(!expanded));
            nav.classList.toggle("open", !expanded);
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && nav.classList.contains("open")) {
                toggle.setAttribute("aria-expanded", "false");
                nav.classList.remove("open");
                toggle.focus();
            }
        });
    }

    function initToastDismissal() {
        document.querySelectorAll(".bl-toast-close").forEach(function (btn) {
            btn.addEventListener("click", function () {
                var toast = btn.closest(".bl-toast, .bl-flash");
                if (toast) toast.remove();
            });
        });
    }

    function initConfirmationDialogs() {
        var backdrop = document.getElementById("blConfirmBackdrop");
        var messageEl = document.getElementById("blConfirmMessage");
        var titleEl = document.getElementById("blConfirmTitle");
        var cancelBtn = document.getElementById("blConfirmCancel");
        var confirmBtn = document.getElementById("blConfirmSubmit");
        if (!backdrop || !messageEl || !cancelBtn || !confirmBtn) return;

        var pendingAction = null;
        var lastFocused = null;

        function closeDialog() {
            backdrop.classList.remove("open");
            backdrop.setAttribute("aria-hidden", "true");
            pendingAction = null;
            if (lastFocused && typeof lastFocused.focus === "function") {
                lastFocused.focus();
            }
        }

        document.addEventListener("click", function (event) {
            var trigger = event.target.closest("[data-confirm]");
            if (!trigger) return;

            if (trigger.dataset.confirmed === "true") {
                trigger.dataset.confirmed = "false";
                return;
            }

            event.preventDefault();
            lastFocused = trigger;
            pendingAction = trigger;
            titleEl.textContent = trigger.dataset.confirmTitle || "Please Confirm Action";
            messageEl.textContent = trigger.dataset.confirm || "Are you sure you want to continue?";
            confirmBtn.textContent = trigger.dataset.confirmLabel || "Confirm";
            backdrop.classList.add("open");
            backdrop.setAttribute("aria-hidden", "false");
            confirmBtn.focus();
        });

        cancelBtn.addEventListener("click", closeDialog);
        backdrop.addEventListener("click", function (event) {
            if (event.target === backdrop) closeDialog();
        });
        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && backdrop.classList.contains("open")) {
                closeDialog();
            }
        });

        confirmBtn.addEventListener("click", function () {
            if (!pendingAction) {
                closeDialog();
                return;
            }
            var target = pendingAction;
            closeDialog();
            target.dataset.confirmed = "true";
            if (target.tagName === "A" && target.href) {
                window.location.href = target.href;
                return;
            }
            var form = target.closest("form");
            if (form) {
                if (typeof form.requestSubmit === "function") {
                    form.requestSubmit(target);
                } else {
                    form.submit();
                }
            }
        });
    }

    function initFormLoadingStates() {
        document.querySelectorAll("form").forEach(function (form) {
            form.addEventListener("submit", function (event) {
                var submitter = event.submitter || form.querySelector("button[type='submit']");
                if (submitter && !submitter.classList.contains("no-loading")) {
                    submitter.classList.add("is-loading");
                    submitter.setAttribute("aria-busy", "true");
                }
            });
        });
    }
})();
