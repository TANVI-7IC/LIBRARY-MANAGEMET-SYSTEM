/* ==========================================================================
   Smart Library — PyMuPDF Server-Rendered Reader Interactions
   ========================================================================== */

(function () {
    "use strict";

    var appEl = document.getElementById("ebookReaderApp");
    if (!appEl) {
        return;
    }

    var totalPages = Math.max(parseInt(appEl.dataset.totalPages || "1", 10), 1);
    var currentPage = Math.min(Math.max(parseInt(appEl.dataset.initialPage || "1", 10), 1), totalPages);
    var downloadAllowed = appEl.dataset.downloadAllowed === "1";
    var csrfToken = appEl.dataset.csrfToken || "";
    var pageUrlTemplate = appEl.dataset.pageUrlTemplate || "";
    var searchUrl = appEl.dataset.searchUrl || "";
    var progressUrl = appEl.dataset.progressUrl || "";
    var bookmarksUrl = appEl.dataset.bookmarksUrl || "";
    var deleteBookmarkTemplate = appEl.dataset.deleteBookmarkTemplate || "";

    var viewport = document.getElementById("readerViewport");
    var pageJumpInput = document.getElementById("pageJumpInput");
    var prevPageBtn = document.getElementById("prevPageBtn");
    var nextPageBtn = document.getElementById("nextPageBtn");
    var zoomOutBtn = document.getElementById("zoomOutBtn");
    var zoomInBtn = document.getElementById("zoomInBtn");
    var fitWidthBtn = document.getElementById("fitWidthBtn");
    var zoomLabel = document.getElementById("zoomLabel");
    var headerProgressText = document.getElementById("headerProgressText");
    var headerProgressFill = document.getElementById("headerProgressFill");
    var bookmarkCountBadge = document.getElementById("bookmarkCountBadge");
    var headerBookmarkBtn = document.getElementById("headerBookmarkBtn");
    var bookmarkCurrentBtn = document.getElementById("bookmarkCurrentBtn");
    var togglePanelBtn = document.getElementById("togglePanelBtn");
    var closeDrawerBtn = document.getElementById("closeDrawerBtn");
    var fullscreenBtn = document.getElementById("fullscreenBtn");
    var readerDrawer = document.getElementById("readerDrawer");
    var tabBookmarksBtn = document.getElementById("tabBookmarksBtn");
    var tabSearchBtn = document.getElementById("tabSearchBtn");
    var panelBookmarks = document.getElementById("panelBookmarks");
    var panelSearch = document.getElementById("panelSearch");
    var addBookmarkForm = document.getElementById("addBookmarkForm");
    var bookmarkPageInput = document.getElementById("bookmarkPageInput");
    var bookmarkLabelInput = document.getElementById("bookmarkLabelInput");
    var bookmarkNoteInput = document.getElementById("bookmarkNoteInput");
    var bookmarksList = document.getElementById("bookmarksList");
    var bookmarksEmpty = document.getElementById("bookmarksEmpty");
    var readerSearchForm = document.getElementById("readerSearchForm");
    var searchQueryInput = document.getElementById("searchQueryInput");
    var searchStatusText = document.getElementById("searchStatusText");
    var searchResultsList = document.getElementById("searchResultsList");
    var readerToast = document.getElementById("readerToast");

    var bookmarks = [];
    try {
        var rawBm = document.getElementById("initialBookmarksData");
        if (rawBm && rawBm.textContent) {
            bookmarks = JSON.parse(rawBm.textContent) || [];
        }
    } catch (_e) {
        bookmarks = [];
    }

    // Zoom state: null means fit-to-width; otherwise percentage 60..200
    var zoomMode = "fit";
    var zoomPercent = 100;
    var BASE_WIDTH_PX = 820;
    var progressTimer = null;
    var lastSavedPage = currentPage;
    var toastTimer = null;

    function showToast(msg, isError) {
        if (!readerToast) {
            return;
        }
        readerToast.textContent = msg;
        readerToast.classList.toggle("is-error", !!isError);
        readerToast.hidden = false;
        if (toastTimer) {
            clearTimeout(toastTimer);
        }
        toastTimer = setTimeout(function () {
            readerToast.hidden = true;
        }, 3800);
    }

    function pageImageUrl(pageNum) {
        var dpiScale = 1.5;
        if (zoomMode === "custom") {
            if (zoomPercent >= 160) {
                dpiScale = 2.0;
            } else if (zoomPercent >= 125) {
                dpiScale = 1.8;
            }
        }
        return pageUrlTemplate.replace("999999", String(pageNum)) + "?scale=" + dpiScale;
    }

    function updateProgressUI(pageNum) {
        currentPage = Math.min(Math.max(parseInt(pageNum, 10) || 1, 1), totalPages);
        var pct = currentPage >= totalPages ? 100 : Math.min(Math.round((currentPage / totalPages) * 100), 99);
        if (headerProgressText) {
            headerProgressText.textContent = "Page " + currentPage + " of " + totalPages + " (" + pct + "%)";
        }
        if (headerProgressFill) {
            headerProgressFill.style.width = pct + "%";
        }
        if (pageJumpInput && document.activeElement !== pageJumpInput) {
            pageJumpInput.value = String(currentPage);
        }
        if (bookmarkPageInput && document.activeElement !== bookmarkPageInput) {
            bookmarkPageInput.value = String(currentPage);
        }
        if (prevPageBtn) {
            prevPageBtn.disabled = currentPage <= 1;
        }
        if (nextPageBtn) {
            nextPageBtn.disabled = currentPage >= totalPages;
        }
    }

    function saveProgressNow(pageNum, useBeacon) {
        var fd = new FormData();
        fd.append("csrf_token", csrfToken);
        fd.append("current_page", String(pageNum));

        if (useBeacon && navigator.sendBeacon) {
            navigator.sendBeacon(progressUrl, fd);
            lastSavedPage = pageNum;
            return;
        }

        fetch(progressUrl, {
            method: "POST",
            body: fd,
            credentials: "same-origin",
        })
            .then(function (resp) {
                if (resp.status === 400 || resp.status === 401) {
                    showToast("Session expired or security check failed. Please refresh.", true);
                    return null;
                }
                return resp.json();
            })
            .then(function (data) {
                if (data && data.ok) {
                    lastSavedPage = pageNum;
                }
            })
            .catch(function () {
                /* Silent retry next page change */
            });
    }

    function scheduleProgressSave(pageNum) {
        if (pageNum === lastSavedPage) {
            return;
        }
        if (progressTimer) {
            clearTimeout(progressTimer);
        }
        progressTimer = setTimeout(function () {
            saveProgressNow(pageNum, false);
        }, 850);
    }

    function loadPageSlot(slot) {
        if (!slot) {
            return;
        }
        var pageNum = parseInt(slot.dataset.page || "0", 10);
        if (!pageNum) {
            return;
        }
        var img = slot.querySelector(".reader-page-img");
        var frame = slot.querySelector(".reader-page-frame");
        var loadingEl = slot.querySelector(".page-loading-overlay");
        var errorEl = slot.querySelector(".page-error-overlay");
        if (!img || !frame) {
            return;
        }

        var desiredSrc = pageImageUrl(pageNum);
        if (img.getAttribute("data-loaded-src") === desiredSrc && frame.classList.contains("is-loaded")) {
            return;
        }

        if (loadingEl) {
            loadingEl.hidden = false;
        }
        if (errorEl) {
            errorEl.hidden = true;
        }

        img.onload = function () {
            img.setAttribute("data-loaded-src", desiredSrc);
            frame.classList.remove("is-loading");
            frame.classList.add("is-loaded");
            if (loadingEl) {
                loadingEl.hidden = true;
            }
            if (errorEl) {
                errorEl.hidden = true;
            }
        };

        img.onerror = function () {
            frame.classList.remove("is-loading");
            if (loadingEl) {
                loadingEl.hidden = true;
            }
            if (errorEl) {
                errorEl.hidden = false;
            }
        };

        img.src = desiredSrc;
    }

    function scrollToPage(pageNum, smooth) {
        var target = Math.min(Math.max(parseInt(pageNum, 10) || 1, 1), totalPages);
        var slot = document.getElementById("pageSlot-" + target);
        if (!slot || !viewport) {
            return;
        }
        loadPageSlot(slot);
        if (target > 1) {
            loadPageSlot(document.getElementById("pageSlot-" + (target - 1)));
        }
        if (target < totalPages) {
            loadPageSlot(document.getElementById("pageSlot-" + (target + 1)));
        }
        viewport.scrollTo({
            top: Math.max(slot.offsetTop - 16, 0),
            behavior: smooth ? "smooth" : "auto",
        });
        updateProgressUI(target);
        scheduleProgressSave(target);
    }

    function applyZoom(mode, nextPct) {
        var anchorPage = currentPage;
        zoomMode = mode;
        if (mode === "fit") {
            zoomPercent = 100;
            if (zoomLabel) {
                zoomLabel.textContent = "Fit Width";
            }
            if (fitWidthBtn) {
                fitWidthBtn.classList.add("tb-btn-active");
            }
        } else {
            zoomPercent = Math.min(Math.max(nextPct, 60), 200);
            if (zoomLabel) {
                zoomLabel.textContent = zoomPercent + "%";
            }
            if (fitWidthBtn) {
                fitWidthBtn.classList.remove("tb-btn-active");
            }
        }

        var slots = document.querySelectorAll(".reader-page-slot");
        var widthStyle = zoomMode === "fit"
            ? "min(860px, 100%)"
            : Math.round((BASE_WIDTH_PX * zoomPercent) / 100) + "px";

        slots.forEach(function (slot) {
            slot.style.maxWidth = zoomMode === "fit" ? "860px" : "none";
            slot.style.width = widthStyle;
        });

        // Re-anchor viewport to keep reading position stable after resize
        var anchorSlot = document.getElementById("pageSlot-" + anchorPage);
        if (anchorSlot && viewport) {
            viewport.scrollTo({
                top: Math.max(anchorSlot.offsetTop - 16, 0),
                behavior: "auto",
            });
        }

        // Refresh already-loaded nearby images if higher DPI needed
        for (var p = Math.max(1, anchorPage - 1); p <= Math.min(totalPages, anchorPage + 1); p++) {
            loadPageSlot(document.getElementById("pageSlot-" + p));
        }
    }

    function openDrawer(tabName) {
        if (!readerDrawer) {
            return;
        }
        readerDrawer.hidden = false;
        if (togglePanelBtn) {
            togglePanelBtn.setAttribute("aria-expanded", "true");
        }
        var showSearch = tabName === "search";
        if (panelBookmarks) {
            panelBookmarks.hidden = showSearch;
        }
        if (panelSearch) {
            panelSearch.hidden = !showSearch;
        }
        if (tabBookmarksBtn) {
            tabBookmarksBtn.classList.toggle("is-active", !showSearch);
            tabBookmarksBtn.setAttribute("aria-selected", !showSearch ? "true" : "false");
        }
        if (tabSearchBtn) {
            tabSearchBtn.classList.toggle("is-active", showSearch);
            tabSearchBtn.setAttribute("aria-selected", showSearch ? "true" : "false");
        }
    }

    function closeDrawer() {
        if (!readerDrawer) {
            return;
        }
        readerDrawer.hidden = true;
        if (togglePanelBtn) {
            togglePanelBtn.setAttribute("aria-expanded", "false");
        }
    }

    function renderBookmarks() {
        if (bookmarkCountBadge) {
            bookmarkCountBadge.textContent = String(bookmarks.length);
        }

        var flags = document.querySelectorAll("[data-bookmark-flag]");
        var bookmarkedPages = new Set(
            bookmarks.map(function (b) { return parseInt(b.page_number, 10); })
        );
        flags.forEach(function (flag) {
            var p = parseInt(flag.getAttribute("data-bookmark-flag") || "0", 10);
            flag.hidden = !bookmarkedPages.has(p);
        });

        if (!bookmarksList || !bookmarksEmpty) {
            return;
        }
        bookmarksList.textContent = "";
        bookmarksEmpty.hidden = bookmarks.length > 0;

        bookmarks.forEach(function (bm) {
            var card = document.createElement("div");
            card.className = "drawer-item";

            var top = document.createElement("div");
            top.className = "drawer-item-top";

            var jumpBtn = document.createElement("button");
            jumpBtn.type = "button";
            jumpBtn.className = "drawer-jump-btn";
            jumpBtn.textContent = "Page " + bm.page_number + (bm.label && bm.label !== "Page " + bm.page_number ? " — " + bm.label : "");
            jumpBtn.addEventListener("click", function () {
                scrollToPage(bm.page_number, true);
            });

            var delBtn = document.createElement("button");
            delBtn.type = "button";
            delBtn.className = "drawer-delete-btn";
            delBtn.textContent = "Remove";
            delBtn.addEventListener("click", function () {
                deleteBookmark(bm.bookmark_id);
            });

            top.appendChild(jumpBtn);
            top.appendChild(delBtn);
            card.appendChild(top);

            if (bm.note) {
                var noteP = document.createElement("p");
                noteP.className = "drawer-item-snippet";
                noteP.textContent = bm.note;
                card.appendChild(noteP);
            }

            bookmarksList.appendChild(card);
        });
    }

    function deleteBookmark(bookmarkId) {
        var url = deleteBookmarkTemplate.replace("999999", String(bookmarkId));
        var fd = new FormData();
        fd.append("csrf_token", csrfToken);

        fetch(url, {
            method: "POST",
            body: fd,
            credentials: "same-origin",
        })
            .then(function (resp) { return resp.json().then(function (j) { return { status: resp.status, body: j }; }); })
            .then(function (res) {
                if (!res.body || !res.body.ok) {
                    showToast((res.body && res.body.message) || "Could not remove bookmark.", true);
                    return;
                }
                bookmarks = bookmarks.filter(function (b) { return b.bookmark_id !== bookmarkId; });
                renderBookmarks();
                showToast("Bookmark removed.", false);
            })
            .catch(function () {
                showToast("Network error while removing bookmark.", true);
            });
    }

    function saveBookmark(pageNum, label, note) {
        var fd = new FormData();
        fd.append("csrf_token", csrfToken);
        fd.append("page_number", String(pageNum));
        fd.append("label", label || "");
        fd.append("note", note || "");

        fetch(bookmarksUrl, {
            method: "POST",
            body: fd,
            credentials: "same-origin",
        })
            .then(function (resp) { return resp.json().then(function (j) { return { status: resp.status, body: j }; }); })
            .then(function (res) {
                if (!res.body || !res.body.ok) {
                    showToast((res.body && (res.body.message || res.body.error)) || "Unable to save bookmark.", true);
                    return;
                }
                bookmarks.push(res.body.bookmark);
                bookmarks.sort(function (a, b) { return a.page_number - b.page_number; });
                renderBookmarks();
                if (bookmarkLabelInput) bookmarkLabelInput.value = "";
                if (bookmarkNoteInput) bookmarkNoteInput.value = "";
                showToast("Bookmarked page " + pageNum + ".", false);
            })
            .catch(function () {
                showToast("Network error while saving bookmark.", true);
            });
    }

    function runDocumentSearch(query) {
        var clean = (query || "").trim();
        if (!clean) {
            showToast("Enter a keyword to search.", true);
            return;
        }
        openDrawer("search");
        if (searchStatusText) {
            searchStatusText.textContent = "Searching document...";
        }
        if (searchResultsList) {
            searchResultsList.textContent = "";
        }

        fetch(searchUrl + "?q=" + encodeURIComponent(clean), { credentials: "same-origin" })
            .then(function (resp) { return resp.json().then(function (j) { return { status: resp.status, body: j }; }); })
            .then(function (res) {
                if (!res.body || !res.body.ok) {
                    if (searchStatusText) {
                        searchStatusText.textContent = (res.body && res.body.error) || "Search failed.";
                    }
                    return;
                }
                var data = res.body;
                if (!data.has_extractable_text || data.total_occurrences === 0) {
                    if (searchStatusText) {
                        searchStatusText.textContent = data.notice || "No matches found.";
                    }
                    return;
                }

                if (searchStatusText) {
                    searchStatusText.textContent =
                        "Found " + data.total_occurrences + " match(es) across " + data.matched_pages + " page(s)"
                        + (data.truncated ? " (showing first " + data.matched_pages + " pages)." : ".");
                }

                data.matches.forEach(function (hit) {
                    var item = document.createElement("div");
                    item.className = "drawer-item";

                    var top = document.createElement("div");
                    top.className = "drawer-item-top";

                    var btn = document.createElement("button");
                    btn.type = "button";
                    btn.className = "drawer-jump-btn";
                    btn.textContent = "Page " + hit.page + " (" + hit.count + " hit" + (hit.count === 1 ? "" : "s") + ")";
                    btn.addEventListener("click", function () {
                        scrollToPage(hit.page, true);
                    });
                    top.appendChild(btn);
                    item.appendChild(top);

                    var snip = document.createElement("p");
                    snip.className = "drawer-item-snippet";
                    snip.appendChild(document.createTextNode(hit.prefix || ""));
                    var mark = document.createElement("mark");
                    mark.textContent = hit.match || clean;
                    snip.appendChild(mark);
                    snip.appendChild(document.createTextNode(hit.suffix || ""));
                    item.appendChild(snip);

                    searchResultsList.appendChild(item);
                });
            })
            .catch(function () {
                if (searchStatusText) {
                    searchStatusText.textContent = "Search request failed. Check your connection.";
                }
            });
    }

    // Wire Retry buttons for failed pages
    document.querySelectorAll(".retry-page-btn").forEach(function (btn) {
        btn.addEventListener("click", function () {
            var p = btn.getAttribute("data-retry-page");
            var slot = document.getElementById("pageSlot-" + p);
            if (slot) {
                var img = slot.querySelector(".reader-page-img");
                if (img) img.removeAttribute("data-loaded-src");
                loadPageSlot(slot);
            }
        });
    });

    // Restrict casual image save context menu when downloads disabled
    if (!downloadAllowed && viewport) {
        viewport.addEventListener("contextmenu", function (e) {
            if (e.target && e.target.classList.contains("reader-page-img")) {
                e.preventDefault();
            }
        });
    }

    // IntersectionObserver for Lazy Loading + Active Page Tracking
    if ("IntersectionObserver" in window && viewport) {
        var lazyObserver = new IntersectionObserver(
            function (entries) {
                entries.forEach(function (entry) {
                    if (entry.isIntersecting) {
                        loadPageSlot(entry.target);
                    }
                });
            },
            { root: viewport, rootMargin: "700px 0px", threshold: 0.01 }
        );

        var activeObserver = new IntersectionObserver(
            function (entries) {
                var bestPage = null;
                var bestRatio = 0;
                entries.forEach(function (entry) {
                    if (entry.isIntersecting && entry.intersectionRatio > bestRatio) {
                        bestRatio = entry.intersectionRatio;
                        bestPage = parseInt(entry.target.dataset.page || "1", 10);
                    }
                });
                if (bestPage !== null && bestPage !== currentPage) {
                    updateProgressUI(bestPage);
                    scheduleProgressSave(bestPage);
                }
            },
            { root: viewport, threshold: [0.25, 0.55] }
        );

        document.querySelectorAll(".reader-page-slot").forEach(function (slot) {
            lazyObserver.observe(slot);
            activeObserver.observe(slot);
        });
    } else {
        loadPageSlot(document.getElementById("pageSlot-" + currentPage));
    }

    // Controls wiring
    if (prevPageBtn) {
        prevPageBtn.addEventListener("click", function () {
            if (currentPage > 1) scrollToPage(currentPage - 1, true);
        });
    }
    if (nextPageBtn) {
        nextPageBtn.addEventListener("click", function () {
            if (currentPage < totalPages) scrollToPage(currentPage + 1, true);
        });
    }
    if (pageJumpInput) {
        pageJumpInput.addEventListener("change", function () {
            scrollToPage(pageJumpInput.value, true);
        });
        pageJumpInput.addEventListener("keydown", function (e) {
            if (e.key === "Enter") {
                e.preventDefault();
                scrollToPage(pageJumpInput.value, true);
            }
        });
    }

    if (zoomInBtn) {
        zoomInBtn.addEventListener("click", function () {
            applyZoom("custom", (zoomMode === "fit" ? 100 : zoomPercent) + 20);
        });
    }
    if (zoomOutBtn) {
        zoomOutBtn.addEventListener("click", function () {
            applyZoom("custom", (zoomMode === "fit" ? 100 : zoomPercent) - 20);
        });
    }
    if (fitWidthBtn) {
        fitWidthBtn.addEventListener("click", function () {
            applyZoom("fit", 100);
        });
    }

    if (headerBookmarkBtn) {
        headerBookmarkBtn.addEventListener("click", function () {
            openDrawer("bookmarks");
        });
    }
    if (bookmarkCurrentBtn) {
        bookmarkCurrentBtn.addEventListener("click", function () {
            openDrawer("bookmarks");
            saveBookmark(currentPage, "", "");
        });
    }
    if (togglePanelBtn) {
        togglePanelBtn.addEventListener("click", function () {
            if (readerDrawer && readerDrawer.hidden) {
                openDrawer("bookmarks");
            } else {
                closeDrawer();
            }
        });
    }
    if (closeDrawerBtn) {
        closeDrawerBtn.addEventListener("click", closeDrawer);
    }
    if (tabBookmarksBtn) {
        tabBookmarksBtn.addEventListener("click", function () { openDrawer("bookmarks"); });
    }
    if (tabSearchBtn) {
        tabSearchBtn.addEventListener("click", function () { openDrawer("search"); });
    }

    if (addBookmarkForm) {
        addBookmarkForm.addEventListener("submit", function (e) {
            e.preventDefault();
            saveBookmark(
                bookmarkPageInput ? bookmarkPageInput.value : currentPage,
                bookmarkLabelInput ? bookmarkLabelInput.value : "",
                bookmarkNoteInput ? bookmarkNoteInput.value : ""
            );
        });
    }

    if (readerSearchForm) {
        readerSearchForm.addEventListener("submit", function (e) {
            e.preventDefault();
            runDocumentSearch(searchQueryInput ? searchQueryInput.value : "");
        });
    }

    if (fullscreenBtn && document.fullscreenEnabled) {
        fullscreenBtn.addEventListener("click", function () {
            if (!document.fullscreenElement) {
                appEl.requestFullscreen().catch(function () {});
            } else {
                document.exitFullscreen().catch(function () {});
            }
        });
    } else if (fullscreenBtn) {
        fullscreenBtn.hidden = true;
    }

    document.addEventListener("keydown", function (e) {
        var tag = (e.target && e.target.tagName) || "";
        var inField = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
        if (e.key === "Escape" && readerDrawer && !readerDrawer.hidden) {
            closeDrawer();
            return;
        }
        if (inField) return;
        if (e.key === "ArrowRight" || e.key === "PageDown") {
            if (currentPage < totalPages) scrollToPage(currentPage + 1, true);
        } else if (e.key === "ArrowLeft" || e.key === "PageUp") {
            if (currentPage > 1) scrollToPage(currentPage - 1, true);
        } else if (e.key === "/") {
            e.preventDefault();
            if (searchQueryInput) searchQueryInput.focus();
        }
    });

    window.addEventListener("pagehide", function () {
        if (currentPage !== lastSavedPage) {
            saveProgressNow(currentPage, true);
        }
    });

    // Initial state & automatic resume
    renderBookmarks();
    updateProgressUI(currentPage);
    requestAnimationFrame(function () {
        scrollToPage(currentPage, false);
    });
})();
