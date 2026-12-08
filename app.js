/* Vaani dashboard: live microphone transcription over WebSocket + transcription history CRUD. */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const METER_BARS = 24;
  const SCRIPT_LABELS = { "en,hi": "Hinglish", hi: "हिन्दी", en: "English", unknown: "Other" };

  const state = {
    config: null,
    page: 1,
    pageSize: 8,
    pages: 1,
    q: "",
    script: "",
    items: new Map(),
    // recording
    phase: "idle", // idle | connecting | recording | finalizing
    ws: null,
    stream: null,
    audioCtx: null,
    node: null,
    startedAt: 0,
    timerId: null,
    lastText: "",
    lastDuration: 0,
    // dialogs / tts
    editingId: null,
    speakingKey: null,
  };

  // ---------------------------------------------------------------- utilities
  const escapeHtml = (s) =>
    String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  const fmtDuration = (sec) => {
    sec = Math.round(sec || 0);
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
  };
  const fmtDate = (iso) =>
    new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso));
  const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

  function toast(message, kind = "") {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = message;
    $("#toasts").appendChild(el);
    setTimeout(() => el.remove(), kind === "error" ? 6000 : 3200);
  }

  // ---------------------------------------------------------------- API client
  const api = {
    async request(path, options = {}) {
      const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
      if (!res.ok) {
        let detail = res.statusText;
        try {
          const body = await res.json();
          detail = typeof body.detail === "string" ? body.detail : body.detail?.[0]?.msg || detail;
        } catch { /* ignore */ }
        throw new Error(detail);
      }
      return res.status === 204 ? null : res.json();
    },
    config: () => api.request("/api/config"),
    health: () => api.request("/api/health"),
    stats: () => api.request("/api/stats"),
    list: (params) => api.request(`/api/transcriptions?${new URLSearchParams(params)}`),
    create: (body) => api.request("/api/transcriptions", { method: "POST", body: JSON.stringify(body) }),
    update: (id, body) => api.request(`/api/transcriptions/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
    remove: (id) => api.request(`/api/transcriptions/${id}`, { method: "DELETE" }),
  };

  // ---------------------------------------------------------------- setup
  async function init() {
    buildMeter();
    bindEvents();
    await Promise.all([loadConfig(), checkHealth()]);
    await refresh();
    if ("speechSynthesis" in window) speechSynthesis.getVoices(); // warm up voice list
  }

  function buildMeter() {
    const meter = $("#meter");
    for (let i = 0; i < METER_BARS; i++) meter.appendChild(document.createElement("span"));
  }

  async function loadConfig() {
    try {
      state.config = await api.config();
    } catch (e) {
      toast(`Could not load configuration: ${e.message}`, "error");
      return;
    }
    const langOptions = state.config.languages.map((l) => `<option value="${escapeHtml(l.value)}">${escapeHtml(l.label)}</option>`).join("");
    $("#language").innerHTML = langOptions;
    $("#edit-language").innerHTML = langOptions;

    const providers = state.config.providers;
    $("#provider").innerHTML = providers.map((p) => `<option value="${p.value}">${escapeHtml(p.label)}</option>`).join("");
    if (state.config.default_provider) $("#provider").value = state.config.default_provider;
    if (!providers.length) {
      $("#mic-btn").disabled = true;
      $("#provider").disabled = true;
      const w = $("#config-warning");
      w.hidden = false;
      w.textContent = "No speech-to-text engine is configured on the server. Set GEMINI_API_KEY or install faster-whisper. History management still works.";
    }
  }

  async function checkHealth() {
    const pill = $("#health-pill");
    try {
      await api.health();
      pill.className = "status-pill ok";
      $("#health-text").textContent = "Connected";
    } catch {
      pill.className = "status-pill down";
      $("#health-text").textContent = "Server unavailable";
    }
  }

  function bindEvents() {
    $("#mic-btn").addEventListener("click", () => (state.phase === "recording" ? stopRecording() : startRecording()));
    document.addEventListener("keydown", (e) => {
      // Space toggles recording when focus is not in a form control.
      if (e.code === "Space" && !e.target.closest("input, textarea, select, button, dialog")) {
        e.preventDefault();
        $("#mic-btn").click();
      }
    });

    $("#copy-live").addEventListener("click", () => copyText(currentLiveText()));
    $("#speak-live").addEventListener("click", () => speak("live", currentLiveText()));
    $("#clear-live").addEventListener("click", () => { setLive("", ""); state.lastText = ""; $("#save-live").hidden = true; });
    $("#save-live").addEventListener("click", saveLive);

    $("#search").addEventListener("input", debounce((e) => { state.q = e.target.value.trim(); state.page = 1; loadHistory(); }, 300));
    $("#script-filter").addEventListener("change", (e) => { state.script = e.target.value; state.page = 1; loadHistory(); });
    $("#prev-page").addEventListener("click", () => { if (state.page > 1) { state.page--; loadHistory(); } });
    $("#next-page").addEventListener("click", () => { if (state.page < state.pages) { state.page++; loadHistory(); } });
    $("#new-btn").addEventListener("click", () => openEditor(null));

    $("#history-list").addEventListener("click", onHistoryClick);
    $("#edit-form").addEventListener("submit", onEditSubmit);
    $("#edit-cancel").addEventListener("click", () => $("#edit-dialog").close());
    window.addEventListener("beforeunload", () => { if (state.phase === "recording") stopRecording(); });
  }

  // ---------------------------------------------------------------- live transcription
  const wsUrl = () => `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/transcribe`;
  const currentLiveText = () => `${$("#committed").textContent} ${$("#interim").textContent}`.trim();

  function setLive(committed, interim) {
    $("#committed").textContent = committed;
    $("#interim").textContent = committed && interim ? ` ${interim}` : interim;
    const has = Boolean((committed + interim).trim());
    $("#placeholder").hidden = has || state.phase !== "idle";
    for (const id of ["#copy-live", "#speak-live", "#clear-live"]) $(id).disabled = !has || state.phase !== "idle";
    const box = $("#transcript");
    box.scrollTop = box.scrollHeight;
  }

  function setPhase(phase, statusText) {
    state.phase = phase;
    const mic = $("#mic-btn");
    mic.classList.toggle("recording", phase === "recording");
    mic.classList.toggle("busy", phase === "connecting" || phase === "finalizing");
    mic.setAttribute("aria-pressed", String(phase === "recording"));
    mic.setAttribute("aria-label", phase === "recording" ? "Stop recording" : "Start recording");
    $("#meter").classList.toggle("active", phase === "recording");
    for (const id of ["#language", "#provider", "#autosave"]) $(id).disabled = phase !== "idle";
    if (statusText) $("#live-status").textContent = statusText;
    if (phase === "idle") setLive($("#committed").textContent, $("#interim").textContent);
  }

  async function startRecording() {
    if (state.phase !== "idle") return;
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) {
      toast("This browser does not support microphone streaming. Try the latest Chrome, Edge or Firefox.", "error");
      return;
    }
    if (!window.isSecureContext) {
      toast("Microphone access requires HTTPS (or localhost).", "error");
      return;
    }
    setPhase("connecting", "Requesting microphone…");
    try {
      state.stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (e) {
      setPhase("idle", "Microphone permission was denied.");
      toast("Please allow microphone access to transcribe.", "error");
      return;
    }

    setLive("", "");
    $("#save-live").hidden = true;
    state.lastText = "";
    $("#live-status").textContent = "Connecting to transcription engine…";

    const ws = new WebSocket(wsUrl());
    ws.binaryType = "arraybuffer";
    state.ws = ws;
    ws.onopen = () =>
      ws.send(JSON.stringify({
        type: "start",
        language: $("#language").value || "auto",
        provider: $("#provider").value,
        autosave: $("#autosave").checked,
      }));
    ws.onmessage = (ev) => handleServerEvent(JSON.parse(ev.data));
    ws.onerror = () => toast("Connection to the transcription server failed.", "error");
    ws.onclose = () => {
      if (state.ws === ws) state.ws = null;
      if (state.phase !== "idle") {
        cleanupAudio();
        setPhase("idle", "Connection closed.");
      }
    };
  }

  async function handleServerEvent(evt) {
    switch (evt.type) {
      case "ready":
        try {
          await startAudio();
          setPhase("recording", `Listening via ${evt.provider === "gemini" ? "Gemini Live" : "Whisper"}… speak now.`);
        } catch (e) {
          toast(`Audio capture failed: ${e.message}`, "error");
          abortRecording();
        }
        break;
      case "partial":
        setLive(evt.committed || "", evt.interim || "");
        break;
      case "final": {
        state.lastText = evt.text || "";
        state.lastDuration = evt.duration_seconds || 0;
        setPhase("idle");
        setLive(state.lastText, "");
        if (!state.lastText) {
          $("#live-status").textContent = "No speech detected. Try again a little closer to the mic.";
        } else if (evt.transcription) {
          $("#live-status").textContent = `Saved to history · ${fmtDuration(state.lastDuration)} · ${evt.transcription.word_count} words`;
          toast("Transcription saved", "success");
          refresh();
        } else {
          $("#live-status").textContent = "Done. Not saved yet.";
          $("#save-live").hidden = false;
        }
        state.ws?.close();
        break;
      }
      case "info":
        $("#live-status").textContent = evt.message;
        break;
      case "error":
        toast(evt.message || "Transcription error", "error");
        abortRecording();
        break;
    }
  }

  async function startAudio() {
    const ctx = new AudioContext();
    state.audioCtx = ctx;
    await ctx.audioWorklet.addModule("pcm-worklet.js");
    const source = ctx.createMediaStreamSource(state.stream);
    const node = new AudioWorkletNode(ctx, "pcm-worklet");
    state.node = node;
    node.port.onmessage = (e) => {
      const msg = e.data;
      if (msg.type === "pcm") {
        if (state.ws?.readyState === WebSocket.OPEN) state.ws.send(msg.buffer);
      } else if (msg.type === "level") {
        drawLevel(msg.rms);
      } else if (msg.type === "flushed") {
        cleanupAudio();
        if (state.ws?.readyState === WebSocket.OPEN) state.ws.send(JSON.stringify({ type: "stop" }));
      }
    };
    source.connect(node);
    // Keep the graph pulled without playing the mic back through the speakers.
    const mute = ctx.createGain();
    mute.gain.value = 0;
    node.connect(mute).connect(ctx.destination);
    if (ctx.state === "suspended") await ctx.resume();

    state.startedAt = performance.now();
    $("#timer").textContent = "00:00";
    state.timerId = setInterval(() => {
      const sec = Math.floor((performance.now() - state.startedAt) / 1000);
      $("#timer").textContent = `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`;
    }, 250);
  }

  function stopRecording() {
    if (state.phase !== "recording") return;
    setPhase("finalizing", "Finalising transcript…");
    // Flush the last partial chunk; the worklet replies "flushed" and we then send "stop".
    if (state.node) state.node.port.postMessage({ type: "flush" });
    else state.ws?.send(JSON.stringify({ type: "stop" }));
  }

  function abortRecording() {
    cleanupAudio();
    if (state.ws) { try { state.ws.close(); } catch { /* ignore */ } state.ws = null; }
    setPhase("idle", "Recording stopped.");
  }

  function cleanupAudio() {
    clearInterval(state.timerId);
    state.timerId = null;
    state.stream?.getTracks().forEach((t) => t.stop());
    state.stream = null;
    if (state.node) { state.node.port.onmessage = null; state.node.disconnect(); state.node = null; }
    state.audioCtx?.close().catch(() => {});
    state.audioCtx = null;
    drawLevel(0);
  }

  function drawLevel(rms) {
    const bars = $("#meter").children;
    const level = Math.min(1, rms * 6);
    for (let i = 0; i < bars.length; i++) {
      const shape = 0.55 + 0.45 * Math.sin((i / bars.length) * Math.PI);
      const jitter = 0.75 + Math.random() * 0.5;
      bars[i].style.height = `${Math.max(4, level * shape * jitter * 22)}px`;
    }
  }

  async function saveLive() {
    const text = state.lastText.trim();
    if (!text) return;
    try {
      await api.create({
        text,
        language: $("#language").value || "auto",
        provider: $("#provider").value || "manual",
        duration_seconds: state.lastDuration,
      });
      $("#save-live").hidden = true;
      $("#live-status").textContent = "Saved to history.";
      toast("Transcription saved", "success");
      refresh();
    } catch (e) {
      toast(`Save failed: ${e.message}`, "error");
    }
  }

  // ---------------------------------------------------------------- text to speech
  function speak(key, text) {
    if (!("speechSynthesis" in window)) return toast("Text-to-speech is not supported in this browser.", "error");
    const synth = window.speechSynthesis;
    if (state.speakingKey === key) {
      synth.cancel();
      state.speakingKey = null;
      renderSpeaking();
      return;
    }
    synth.cancel();
    if (!text) return;
    const utterance = new SpeechSynthesisUtterance(text);
    // A Hindi (hi-IN) voice reads both Devanagari and English words, which suits Hinglish.
    utterance.lang = /[ऀ-ॿ]/.test(text) ? "hi-IN" : "en-IN";
    const voices = synth.getVoices();
    const voice =
      voices.find((v) => v.lang === utterance.lang) ||
      voices.find((v) => v.lang.replace("_", "-").startsWith(utterance.lang.slice(0, 2)));
    if (voice) utterance.voice = voice;
    utterance.rate = 1;
    utterance.onend = utterance.onerror = () => {
      if (state.speakingKey === key) { state.speakingKey = null; renderSpeaking(); }
    };
    state.speakingKey = key;
    renderSpeaking();
    synth.speak(utterance);
  }

  function renderSpeaking() {
    document.querySelectorAll('[data-action="speak"]').forEach((b) => {
      const active = state.speakingKey === Number(b.dataset.id);
      b.classList.toggle("active", active);
      b.textContent = active ? "■" : "🔊";
      b.title = active ? "Stop" : "Listen (text to speech)";
    });
    $("#speak-live").textContent = state.speakingKey === "live" ? "■ Stop" : "🔊 Speak";
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      toast("Copied to clipboard");
    } catch {
      toast("Copy failed", "error");
    }
  }

  // ---------------------------------------------------------------- history
  async function refresh() {
    await Promise.all([loadHistory(), loadStats()]);
  }

  async function loadStats() {
    try {
      const s = await api.stats();
      $("#stat-total").textContent = s.total.toLocaleString("en-IN");
      $("#stat-duration").textContent = fmtDuration(s.total_duration_seconds);
      $("#stat-words").textContent = s.total_words.toLocaleString("en-IN");
      $("#stat-mixed").textContent = s.mixed_language_count.toLocaleString("en-IN");
    } catch { /* non-critical */ }
  }

  async function loadHistory() {
    const params = { page: state.page, page_size: state.pageSize };
    if (state.q) params.q = state.q;
    if (state.script) params.script = state.script;
    let data;
    try {
      data = await api.list(params);
    } catch (e) {
      $("#history-list").innerHTML = `<div class="empty"><strong>Could not load history</strong>${escapeHtml(e.message)}</div>`;
      return;
    }
    // If the last item on a page was deleted, step back a page.
    if (!data.items.length && state.page > 1) { state.page--; return loadHistory(); }
    state.pages = data.pages;
    state.items = new Map(data.items.map((i) => [i.id, i]));
    renderHistory(data);
  }

  function renderHistory(data) {
    const list = $("#history-list");
    if (!data.items.length) {
      list.innerHTML = state.q || state.script
        ? `<div class="empty"><strong>No matches</strong>Try a different search or filter.</div>`
        : `<div class="empty"><strong>No transcriptions yet</strong>Press the mic above and say something in Hindi, English or both.</div>`;
    } else {
      list.innerHTML = data.items.map(renderItem).join("");
    }
    $("#pager").hidden = data.pages <= 1;
    $("#page-info").textContent = `Page ${data.page} of ${data.pages} · ${data.total} total`;
    $("#prev-page").disabled = data.page <= 1;
    $("#next-page").disabled = data.page >= data.pages;
    renderSpeaking();
  }

  function renderItem(t) {
    const label = SCRIPT_LABELS[t.detected_languages] || t.detected_languages;
    const chipClass = t.detected_languages === "en,hi" ? "chip" : "chip neutral";
    const provider = { gemini: "Gemini Live", whisper: "Whisper", manual: "Manual" }[t.provider] || t.provider;
    const edited = new Date(t.updated_at) - new Date(t.created_at) > 2000 ? " · edited" : "";
    return `
      <article class="item" data-id="${t.id}">
        <div>
          <h3>${escapeHtml(t.title)}</h3>
          <p class="text">${escapeHtml(t.text)}</p>
          <div class="meta">
            <span class="${chipClass}">${escapeHtml(label)}</span>
            <span>${t.word_count} words</span>
            ${t.duration_seconds ? `<span>${fmtDuration(t.duration_seconds)}</span>` : ""}
            <span>${escapeHtml(provider)}</span>
            <span>${fmtDate(t.created_at)}${edited}</span>
          </div>
        </div>
        <div class="item-actions">
          <button class="icon-btn" data-action="speak" data-id="${t.id}" title="Listen (text to speech)">🔊</button>
          <button class="icon-btn" data-action="copy" data-id="${t.id}" title="Copy">⧉</button>
          <a class="icon-btn" href="/api/transcriptions/${t.id}/download" title="Download .txt">⤓</a>
          <button class="icon-btn" data-action="edit" data-id="${t.id}" title="Edit">✎</button>
          <button class="icon-btn danger" data-action="delete" data-id="${t.id}" title="Delete">🗑</button>
        </div>
      </article>`;
  }

  function onHistoryClick(e) {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const id = Number(btn.dataset.id);
    const item = state.items.get(id);
    if (!item) return;
    switch (btn.dataset.action) {
      case "speak": speak(id, item.text); break;
      case "copy": copyText(item.text); break;
      case "edit": openEditor(item); break;
      case "delete": confirmDelete(item); break;
    }
  }

  function openEditor(item) {
    state.editingId = item ? item.id : null;
    $("#edit-title").textContent = item ? "Edit transcription" : "New transcription";
    $("#edit-title-input").value = item ? item.title : "";
    $("#edit-text").value = item ? item.text : "";
    $("#edit-language").value = item ? item.language : "auto";
    if (!$("#edit-language").value) $("#edit-language").value = "auto";
    $("#edit-dialog").showModal();
    $("#edit-text").focus();
  }

  async function onEditSubmit(e) {
    e.preventDefault();
    const text = $("#edit-text").value.trim();
    if (!text) return toast("Text cannot be empty", "error");
    const body = { title: $("#edit-title-input").value.trim() || null, text, language: $("#edit-language").value };
    const saveBtn = $("#edit-save");
    saveBtn.disabled = true;
    try {
      if (state.editingId) {
        await api.update(state.editingId, body);
        toast("Transcription updated", "success");
      } else {
        await api.create(body);
        toast("Transcription created", "success");
      }
      $("#edit-dialog").close();
      refresh();
    } catch (err) {
      toast(`Save failed: ${err.message}`, "error");
    } finally {
      saveBtn.disabled = false;
    }
  }

  function confirmDelete(item) {
    const dialog = $("#confirm-dialog");
    $("#confirm-text").textContent = `“${item.title}” will be permanently removed.`;
    dialog.returnValue = "";
    dialog.showModal();
    dialog.addEventListener("close", async function onClose() {
      dialog.removeEventListener("close", onClose);
      if (dialog.returnValue !== "confirm") return;
      try {
        if (state.speakingKey === item.id) speechSynthesis.cancel();
        await api.remove(item.id);
        toast("Transcription deleted");
        refresh();
      } catch (err) {
        toast(`Delete failed: ${err.message}`, "error");
      }
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
