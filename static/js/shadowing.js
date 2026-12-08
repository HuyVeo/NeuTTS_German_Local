document.addEventListener("DOMContentLoaded", () => {
    const BOOK_META = {
        a1_1: {
            id: "a1_1",
            title: "Menschen A1.1",
            viFolder: "Menschen_A1_1_KB_Audio/vi/",
        },
        a1_2: {
            id: "a1_2",
            title: "Menschen A1.2",
            viFolder: "Menschen_A1_2_KB_Audio/vi/",
        },
        a2_1: {
            id: "a2_1",
            title: "Menschen A2.1",
            viFolder: "Menschen_A2_1_KB_Audio/vi/",
        },
        a2_2: {
            id: "a2_2",
            title: "Menschen A2.2",
            viFolder: "Menschen_A2_2_KB_Audio/vi/",
        },
    };

    const savedBook = localStorage.getItem("menschen_active_book");
    const state = {
        activeBook: BOOK_META[savedBook] ? savedBook : "a1_1",
        tracks: [],
        filteredTracks: [],
        activeTrackId: null,
        trackData: null,
        sentences: [],
        wordEls: [],
        sentenceEls: [],
        activeSentenceIdx: 0,
        activeWordIdx: -1,
        autoScroll: true,
        showVi: false,
        loopSentence: false,
        loopTrack: false,
        rafId: null,
        pendingSeekTime: null,
    };

    // DOM Elements
    const sidebar = document.getElementById("sidebar");
    const sidebarBackdrop = document.getElementById("sidebarBackdrop");
    const bookSwitcherBtn = document.getElementById("bookSwitcherBtn");
    const bookMenu = document.getElementById("bookMenu");
    const bookMenuItems = document.querySelectorAll(".book-menu-item");
    const brandTitle = document.getElementById("brandTitle");
    const brandSwitchPill = document.getElementById("brandSwitchPill");
    const viEditorNote = document.getElementById("viEditorNote");
    const toggleSidebarBtn = document.getElementById("toggleSidebarBtn");
    const closeSidebarBtn = document.getElementById("closeSidebarBtn");
    const trackSearchInput = document.getElementById("trackSearchInput");
    const trackList = document.getElementById("trackList");

    const trackGroupPill = document.getElementById("trackGroupPill");
    const trackTitle = document.getElementById("trackTitle");
    const syncBadge = document.getElementById("syncBadge");
    const autoScrollBtn = document.getElementById("autoScrollBtn");
    const toggleViBtn = document.getElementById("toggleViBtn");
    const openEditorBtn = document.getElementById("openEditorBtn");

    const readerScroll = document.getElementById("readerScroll");
    const transcriptStage = document.getElementById("transcriptStage");
    const wordFocusBox = document.getElementById("wordFocusBox");
    const sentencesList = document.getElementById("sentencesList");

    const audio = document.getElementById("audioPlayer");
    const progressWrap = document.getElementById("progressWrap");
    const progressFill = document.getElementById("progressFill");
    const progressThumb = document.getElementById("progressThumb");
    const timeReadout = document.getElementById("timeReadout");

    const playPauseBtn = document.getElementById("playPauseBtn");
    const playSvg = document.getElementById("playSvg");
    const pauseSvg = document.getElementById("pauseSvg");
    const prevSentenceBtn = document.getElementById("prevSentenceBtn");
    const nextSentenceBtn = document.getElementById("nextSentenceBtn");
    const rewindBtn = document.getElementById("rewindBtn");
    const forwardBtn = document.getElementById("forwardBtn");
    const loopSentenceBtn = document.getElementById("loopSentenceBtn");
    const loopTrackBtn = document.getElementById("loopTrackBtn");
    const speedBtns = document.querySelectorAll(".speed-btn");

    // Modal elements
    const editorModal = document.getElementById("editorModal");
    const closeEditorBtn = document.getElementById("closeEditorBtn");
    const rawTextEditor = document.getElementById("rawTextEditor");
    const saveRawTextBtn = document.getElementById("saveRawTextBtn");
    const viEditorList = document.getElementById("viEditorList");
    const saveViBtn = document.getElementById("saveViBtn");

    function formatTime(sec) {
        if (!Number.isFinite(sec) || sec < 0) return "00:00";
        const m = Math.floor(sec / 60);
        const s = Math.floor(sec % 60);
        return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    }

    function isMobile() {
        return window.innerWidth <= 860;
    }

    function toggleSidebar(forceOpen) {
        if (isMobile()) {
            const shouldOpen = forceOpen !== undefined ? forceOpen : !sidebar.classList.contains("open");
            sidebar.classList.toggle("open", shouldOpen);
            sidebarBackdrop.classList.toggle("hidden", !shouldOpen);
        } else {
            const shouldCollapse = forceOpen !== undefined ? !forceOpen : !sidebar.classList.contains("collapsed");
            sidebar.classList.toggle("collapsed", shouldCollapse);
            setTimeout(repositionFocusBox, 260);
        }
    }

    toggleSidebarBtn.addEventListener("click", () => toggleSidebar());
    closeSidebarBtn.addEventListener("click", () => toggleSidebar(false));
    sidebarBackdrop.addEventListener("click", () => toggleSidebar(false));

    function updateBookHeaderUI() {
        const meta = BOOK_META[state.activeBook] || BOOK_META.a1_1;
        brandTitle.textContent = meta.title;
        brandSwitchPill.textContent = "▾ Đổi sách";
        document.title = `${meta.title} — Shadowing Đồng Bộ Từng Từ`;
        if (viEditorNote) {
            viEditorNote.innerHTML = `Lưu vào thư mục <code>${escapeHtml(meta.viFolder)}</code>.`;
        }
        bookMenuItems.forEach((item) => {
            item.classList.toggle("active", item.dataset.book === state.activeBook);
        });
    }

    function setBookMenuOpen(open) {
        bookMenu.classList.toggle("hidden", !open);
        bookSwitcherBtn.setAttribute("aria-expanded", String(open));
    }

    async function switchBook(nextBookId) {
        setBookMenuOpen(false);
        if (!BOOK_META[nextBookId] || nextBookId === state.activeBook) return;
        state.activeBook = nextBookId;
        state.activeTrackId = null;
        localStorage.setItem("menschen_active_book", nextBookId);
        trackSearchInput.value = "";
        updateBookHeaderUI();
        await loadTracks();
    }

    bookSwitcherBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const isOpen = !bookMenu.classList.contains("hidden");
        setBookMenuOpen(!isOpen);
    });

    bookMenuItems.forEach((item) => {
        item.addEventListener("click", (e) => {
            e.stopPropagation();
            switchBook(item.dataset.book);
        });
    });

    document.addEventListener("click", (e) => {
        if (!bookMenu.classList.contains("hidden") && !bookMenu.contains(e.target) && !bookSwitcherBtn.contains(e.target)) {
            setBookMenuOpen(false);
        }
    });

    // Load tracks
    async function loadTracks(selectTrackId = null) {
        updateBookHeaderUI();
        trackList.innerHTML = `<div class="loading-hint">Đang tải danh sách bài...</div>`;
        const res = await fetch(`/api/tracks?book=${encodeURIComponent(state.activeBook)}`);
        const data = await res.json();
        state.tracks = data.tracks || [];
        applyTrackFilter();

        if (selectTrackId && state.tracks.some((t) => t.id === selectTrackId)) {
            await selectTrack(selectTrackId);
        } else if (state.tracks.length > 0) {
            const storageKey = `menschen_last_track_${state.activeBook}`;
            const saved = localStorage.getItem(storageKey) || (state.activeBook === "a1_1" ? localStorage.getItem("menschen_last_track") : null);
            const exists = state.tracks.some((t) => t.id === saved);
            await selectTrack(exists ? saved : state.tracks[0].id);
        } else {
            state.activeTrackId = null;
            state.sentences = [];
            sentencesList.innerHTML = `<div class="loading-hint">Chưa có bài học nào trong bộ sách này.</div>`;
        }
    }

    function applyTrackFilter() {
        const q = trackSearchInput.value.trim().toLowerCase();
        state.filteredTracks = q
            ? state.tracks.filter(
                  (t) =>
                      t.id.toLowerCase().includes(q) ||
                      t.label.toLowerCase().includes(q) ||
                      t.preview.toLowerCase().includes(q)
              )
            : state.tracks;
        renderTrackList();
    }

    trackSearchInput.addEventListener("input", applyTrackFilter);

    function renderTrackList() {
        if (!state.filteredTracks.length) {
            trackList.innerHTML = `<div class="loading-hint">Không tìm thấy bài phù hợp.</div>`;
            return;
        }

        let html = "";
        let lastGroup = null;
        for (const t of state.filteredTracks) {
            if (t.group !== lastGroup) {
                html += `<div class="track-group-header">${escapeHtml(t.group)}</div>`;
                lastGroup = t.group;
            }
            const activeCls = t.id === state.activeTrackId ? "active" : "";
            const syncCls = t.has_timestamps ? "" : "approx";
            const syncText = t.has_timestamps ? "Sync" : "Ước lượng";
            html += `
                <button class="track-item ${activeCls}" data-track-id="${escapeAttr(t.id)}">
                    <div class="track-item-top">
                        <span class="track-item-label">${escapeHtml(t.label)}</span>
                        <span class="track-sync-dot ${syncCls}">${syncText}</span>
                    </div>
                    <div class="track-item-preview">${escapeHtml(t.preview)}</div>
                </button>
            `;
        }
        trackList.innerHTML = html;

        trackList.querySelectorAll(".track-item").forEach((btn) => {
            btn.addEventListener("click", () => {
                const id = btn.getAttribute("data-track-id");
                selectTrack(id);
                if (isMobile()) toggleSidebar(false);
            });
        });
    }

    async function selectTrack(trackId) {
        state.activeTrackId = trackId;
        state.pendingSeekTime = null;
        localStorage.setItem(`menschen_last_track_${state.activeBook}`, trackId);
        renderTrackList();

        audio.pause();
        updatePlayIcon(false);
        hideFocusBox();

        sentencesList.innerHTML = `<div class="loading-hint">Đang nạp bài nghe và đồng bộ từng từ...</div>`;

        const res = await fetch(
            `/api/tracks/${encodeURIComponent(trackId)}?book=${encodeURIComponent(state.activeBook)}`
        );
        const data = await res.json();
        state.trackData = data;
        state.sentences = data.sentences || [];
        state.activeSentenceIdx = 0;
        state.activeWordIdx = -1;

        trackGroupPill.textContent = data.group || "";
        trackTitle.textContent = data.label || trackId;
        const isExact = data.alignment_method === "whisper_word";
        syncBadge.textContent = isExact ? "Whisper Sync" : "Ước lượng";
        syncBadge.classList.toggle("approx", !isExact);

        toggleViBtn.classList.toggle("active", state.showVi);

        renderSentences();

        audio.src = data.audio_url;
        audio.load();
        updateTimeUI(0, data.duration || 0);
    }

    function renderSentences() {
        state.wordEls = [];
        state.sentenceEls = [];
        sentencesList.innerHTML = "";

        let flatWords = [];
        state.sentences.forEach((sent, sIdx) => {
            const card = document.createElement("div");
            card.className = "sentence-card" + (sIdx === 0 ? " active" : "");
            if (!state.showVi) card.classList.add("vi-hidden");
            card.dataset.sIdx = String(sIdx);

            const deLine = document.createElement("div");
            deLine.className = "sentence-de";

            (sent.words || []).forEach((w, wPos) => {
                const span = document.createElement("span");
                span.className = "word-token";
                span.textContent = w.text;
                span.dataset.sIdx = String(sIdx);
                span.dataset.wIdx = String(flatWords.length);
                span.dataset.start = String(w.start);
                span.dataset.end = String(w.end);

                span.addEventListener("click", (ev) => {
                    ev.stopPropagation();
                    jumpToTime(w.start, true);
                });

                deLine.appendChild(span);
                if (wPos < sent.words.length - 1) {
                    deLine.appendChild(document.createTextNode(" "));
                }

                flatWords.push({
                    el: span,
                    sIdx,
                    start: w.start,
                    end: w.end,
                });
            });

            card.appendChild(deLine);

            if (sent.vi && sent.vi.trim()) {
                const viLine = document.createElement("div");
                viLine.className = "sentence-vi";
                viLine.textContent = sent.vi;
                card.appendChild(viLine);
            }

            card.addEventListener("click", () => {
                jumpToSentence(sIdx, true);
            });

            sentencesList.appendChild(card);
            state.sentenceEls.push(card);
        });

        state.wordEls = flatWords;
    }

    function hideFocusBox() {
        wordFocusBox.style.opacity = "0";
    }

    function positionFocusBoxOnElement(el) {
        if (!el) {
            hideFocusBox();
            return;
        }
        const stageRect = transcriptStage.getBoundingClientRect();
        const wordRect = el.getBoundingClientRect();
        const padX = 7;
        const padY = 3;

        const left = wordRect.left - stageRect.left - padX;
        const top = wordRect.top - stageRect.top - padY;
        const width = wordRect.width + padX * 2;
        const height = wordRect.height + padY * 2;

        wordFocusBox.style.transform = `translate3d(${left}px, ${top}px, 0)`;
        wordFocusBox.style.width = `${width}px`;
        wordFocusBox.style.height = `${height}px`;
        wordFocusBox.style.opacity = "1";
        wordFocusBox.classList.toggle("paused-soft", audio.paused);
    }

    function repositionFocusBox() {
        if (state.activeWordIdx >= 0 && state.wordEls[state.activeWordIdx]) {
            positionFocusBoxOnElement(state.wordEls[state.activeWordIdx].el);
        }
    }

    window.addEventListener("resize", repositionFocusBox);

    function findWordIndexAtTime(t) {
        const words = state.wordEls;
        if (!words.length) return -1;

        // Binary search / linear check cho độ mượt 60fps
        let lo = 0;
        let hi = words.length - 1;
        let candidate = -1;

        while (lo <= hi) {
            const mid = (lo + hi) >> 1;
            if (words[mid].start <= t + 0.01) {
                candidate = mid;
                lo = mid + 1;
            } else {
                hi = mid - 1;
            }
        }

        if (candidate === -1) return -1;

        const w = words[candidate];
        // Nếu đang ở giữa từ hoặc khoảng nghỉ ngắn (< 1.4s) trước từ tiếp theo -> giữ ô vuông ở từ đó
        const nextW = words[candidate + 1];
        if (t <= w.end + 0.05) {
            return candidate;
        }
        if (nextW && nextW.start - w.end <= 1.4 && t < nextW.start) {
            return candidate;
        }
        return -1;
    }

    function findSentenceIndexAtTime(t) {
        const sents = state.sentences;
        if (!sents.length) return 0;
        for (let i = sents.length - 1; i >= 0; i--) {
            if (t >= sents[i].start - 0.05) {
                return i;
            }
        }
        return 0;
    }

    function setActiveSentence(sIdx) {
        if (sIdx === state.activeSentenceIdx && state.sentenceEls[sIdx]?.classList.contains("active")) {
            return;
        }
        state.sentenceEls.forEach((el, idx) => {
            el.classList.toggle("active", idx === sIdx);
        });
        state.activeSentenceIdx = sIdx;

        if (state.autoScroll && state.sentenceEls[sIdx]) {
            const containerRect = readerScroll.getBoundingClientRect();
            const cardRect = state.sentenceEls[sIdx].getBoundingClientRect();
            if (cardRect.top < containerRect.top + 48 || cardRect.bottom > containerRect.bottom - 48) {
                state.sentenceEls[sIdx].scrollIntoView({
                    behavior: "smooth",
                    block: "center",
                });
            }
        }
    }

    function setActiveWord(wIdx) {
        if (wIdx === state.activeWordIdx) {
            if (wIdx >= 0) {
                wordFocusBox.classList.toggle("paused-soft", audio.paused);
            }
            return;
        }

        if (state.activeWordIdx >= 0 && state.wordEls[state.activeWordIdx]) {
            state.wordEls[state.activeWordIdx].el.classList.remove("active");
        }
        state.activeWordIdx = wIdx;

        if (wIdx >= 0 && state.wordEls[wIdx]) {
            const wordObj = state.wordEls[wIdx];
            wordObj.el.classList.add("active");
            setActiveSentence(wordObj.sIdx);
            positionFocusBoxOnElement(wordObj.el);

            if (state.autoScroll) {
                const containerRect = readerScroll.getBoundingClientRect();
                const wordRect = wordObj.el.getBoundingClientRect();
                if (wordRect.top < containerRect.top + 80 || wordRect.bottom > containerRect.bottom - 90) {
                    wordObj.el.scrollIntoView({ behavior: "smooth", block: "center" });
                }
            }
        } else {
            hideFocusBox();
        }
    }

    function syncVisualsToTime(t) {
        const dur = audio.duration || state.trackData?.duration || 0;
        updateTimeUI(t, dur);

        // Chế độ lặp 1 câu
        if (state.loopSentence && !audio.paused && state.sentences[state.activeSentenceIdx]) {
            const curSent = state.sentences[state.activeSentenceIdx];
            if (t >= curSent.end + 0.15) {
                audio.currentTime = curSent.start;
                return;
            }
        }

        const wIdx = findWordIndexAtTime(t);
        if (wIdx >= 0) {
            setActiveWord(wIdx);
        } else {
            setActiveWord(-1);
            const sIdx = findSentenceIndexAtTime(t);
            setActiveSentence(sIdx);
        }
    }

    function tick() {
        syncVisualsToTime(audio.currentTime);
        if (!audio.paused) {
            state.rafId = requestAnimationFrame(tick);
        } else {
            state.rafId = null;
        }
    }

    function startSyncLoop() {
        if (state.rafId) cancelAnimationFrame(state.rafId);
        state.rafId = requestAnimationFrame(tick);
    }

    function stopSyncLoop() {
        if (state.rafId) {
            cancelAnimationFrame(state.rafId);
            state.rafId = null;
        }
        syncVisualsToTime(audio.currentTime);
    }

    function updateTimeUI(cur, dur) {
        const pct = dur > 0 ? Math.min(100, Math.max(0, (cur / dur) * 100)) : 0;
        progressFill.style.width = `${pct}%`;
        progressThumb.style.left = `${pct}%`;
        timeReadout.textContent = `${formatTime(cur)} / ${formatTime(dur)}`;
    }

    function updatePlayIcon(playing) {
        playSvg.classList.toggle("hidden", playing);
        pauseSvg.classList.toggle("hidden", !playing);
    }

    function togglePlay() {
        if (!audio.src) return;
        if (audio.paused) {
            audio.play().catch(() => {});
        } else {
            audio.pause();
        }
    }

    function jumpToTime(sec, autoPlay = true) {
        const dur = audio.duration || state.trackData?.duration || 0;
        const target = Math.max(0, Math.min(dur || sec, sec));
        if (audio.readyState < 1) {
            state.pendingSeekTime = target;
            syncVisualsToTime(target);
        } else {
            state.pendingSeekTime = null;
            audio.currentTime = target;
            syncVisualsToTime(audio.currentTime);
        }
        if (autoPlay && audio.paused) {
            audio.play().catch(() => {});
        }
    }

    function jumpToSentence(sIdx, autoPlay = true) {
        if (!state.sentences.length) return;
        const clamped = Math.max(0, Math.min(state.sentences.length - 1, sIdx));
        setActiveSentence(clamped);
        jumpToTime(state.sentences[clamped].start, autoPlay);
    }

    // Audio Events
    audio.addEventListener("play", () => {
        updatePlayIcon(true);
        startSyncLoop();
    });

    audio.addEventListener("pause", () => {
        updatePlayIcon(false);
        stopSyncLoop();
    });

    audio.addEventListener("ended", () => {
        if (state.loopSentence && state.sentences[state.activeSentenceIdx]) {
            audio.currentTime = state.sentences[state.activeSentenceIdx].start;
            audio.play().catch(() => {});
            return;
        }
        if (state.loopTrack) {
            audio.currentTime = 0;
            audio.play().catch(() => {});
            return;
        }
        updatePlayIcon(false);
        stopSyncLoop();
    });

    audio.addEventListener("loadedmetadata", () => {
        if (state.pendingSeekTime !== null) {
            audio.currentTime = state.pendingSeekTime;
            state.pendingSeekTime = null;
        }
        updateTimeUI(audio.currentTime, audio.duration);
        syncVisualsToTime(audio.currentTime);
    });

    audio.addEventListener("seeked", () => {
        syncVisualsToTime(audio.currentTime);
    });

    // Controls
    playPauseBtn.addEventListener("click", togglePlay);
    prevSentenceBtn.addEventListener("click", () => jumpToSentence(state.activeSentenceIdx - 1, true));
    nextSentenceBtn.addEventListener("click", () => jumpToSentence(state.activeSentenceIdx + 1, true));
    rewindBtn.addEventListener("click", () => jumpToTime(audio.currentTime - 3, !audio.paused));
    forwardBtn.addEventListener("click", () => jumpToTime(audio.currentTime + 3, !audio.paused));

    loopSentenceBtn.addEventListener("click", () => {
        state.loopSentence = !state.loopSentence;
        if (state.loopSentence) state.loopTrack = false;
        loopSentenceBtn.classList.toggle("active", state.loopSentence);
        loopTrackBtn.classList.toggle("active", state.loopTrack);
    });

    loopTrackBtn.addEventListener("click", () => {
        state.loopTrack = !state.loopTrack;
        if (state.loopTrack) state.loopSentence = false;
        loopTrackBtn.classList.toggle("active", state.loopTrack);
        loopSentenceBtn.classList.toggle("active", state.loopSentence);
    });

    speedBtns.forEach((btn) => {
        btn.addEventListener("click", () => {
            const spd = parseFloat(btn.dataset.speed);
            audio.playbackRate = spd;
            speedBtns.forEach((b) => b.classList.remove("active"));
            btn.classList.add("active");
        });
    });

    autoScrollBtn.addEventListener("click", () => {
        state.autoScroll = !state.autoScroll;
        autoScrollBtn.classList.toggle("active", state.autoScroll);
    });

    toggleViBtn.addEventListener("click", () => {
        state.showVi = !state.showVi;
        toggleViBtn.classList.toggle("active", state.showVi);
        state.sentenceEls.forEach((el) => el.classList.toggle("vi-hidden", !state.showVi));
        requestAnimationFrame(repositionFocusBox);
        setTimeout(repositionFocusBox, 40);
    });

    // Scrubbing timeline
    let isScrubbing = false;
    function scrubToClientX(clientX) {
        const rect = progressWrap.getBoundingClientRect();
        const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
        const dur = audio.duration || state.trackData?.duration || 0;
        if (dur > 0) {
            audio.currentTime = ratio * dur;
            syncVisualsToTime(audio.currentTime);
        }
    }

    progressWrap.addEventListener("mousedown", (e) => {
        isScrubbing = true;
        scrubToClientX(e.clientX);
    });
    window.addEventListener("mousemove", (e) => {
        if (isScrubbing) scrubToClientX(e.clientX);
    });
    window.addEventListener("mouseup", () => {
        isScrubbing = false;
    });

    // Keyboard shortcuts
    document.addEventListener("keydown", (e) => {
        const tag = e.target.tagName;
        if (tag === "INPUT" || tag === "TEXTAREA") return;

        if (e.code === "Space") {
            e.preventDefault();
            togglePlay();
        } else if (e.code === "ArrowLeft") {
            e.preventDefault();
            jumpToTime(audio.currentTime - 3, !audio.paused);
        } else if (e.code === "ArrowRight") {
            e.preventDefault();
            jumpToTime(audio.currentTime + 3, !audio.paused);
        } else if (e.code === "ArrowUp") {
            e.preventDefault();
            jumpToSentence(state.activeSentenceIdx - 1, true);
        } else if (e.code === "ArrowDown") {
            e.preventDefault();
            jumpToSentence(state.activeSentenceIdx + 1, true);
        } else if (e.key === "l" || e.key === "L") {
            loopSentenceBtn.click();
        }
    });

    // Editor Modal
    openEditorBtn.addEventListener("click", () => {
        if (!state.trackData) return;
        rawTextEditor.value = state.trackData.raw_text || "";
        viEditorList.innerHTML = state.sentences
            .map(
                (s) => `
                <div class="vi-editor-row">
                    <div class="vi-editor-de">${escapeHtml(s.text)}</div>
                    <input type="text" class="vi-input" data-sid="${s.id}" value="${escapeAttr(s.vi || "")}" placeholder="Nhập nghĩa tiếng Việt cho câu này...">
                </div>
            `
            )
            .join("");
        editorModal.classList.remove("hidden");
    });

    closeEditorBtn.addEventListener("click", () => editorModal.classList.add("hidden"));
    editorModal.addEventListener("click", (e) => {
        if (e.target === editorModal) editorModal.classList.add("hidden");
    });

    saveRawTextBtn.addEventListener("click", async () => {
        const text = rawTextEditor.value.trim();
        if (!text || !state.activeTrackId) return;
        await fetch(`/api/tracks/${encodeURIComponent(state.activeTrackId)}/text`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ book: state.activeBook, text }),
        });
        editorModal.classList.add("hidden");
        await loadTracks(state.activeTrackId);
    });

    saveViBtn.addEventListener("click", async () => {
        if (!state.activeTrackId) return;
        const translations = {};
        viEditorList.querySelectorAll(".vi-input").forEach((inp) => {
            const sid = inp.dataset.sid;
            if (inp.value.trim()) {
                translations[sid] = inp.value.trim();
            }
        });
        await fetch(`/api/tracks/${encodeURIComponent(state.activeTrackId)}/vi`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ book: state.activeBook, translations }),
        });
        editorModal.classList.add("hidden");
        state.showVi = true;
        await selectTrack(state.activeTrackId);
    });

    function escapeHtml(str) {
        return String(str)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function escapeAttr(str) {
        return escapeHtml(str).replace(/'/g, "&#39;");
    }

    loadTracks();
});
