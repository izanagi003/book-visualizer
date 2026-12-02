"use strict";

// ---------- helpers ----------

const $ = (id) => document.getElementById(id);

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "style") el.style.cssText = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

// Static mode (exported site, e.g. GitHub Pages): read pre-generated JSON instead of the API.
const STATIC = window.BV_STATIC === true;

function staticPath(path) {
  if (path === "/books") return "story-data/books.json";
  let m = path.match(/^\/books\/(\d+)$/);
  if (m) return `story-data/books/${m[1]}.json`;
  m = path.match(/^\/books\/(\d+)\/chapters\/(\d+)$/);
  if (m) return `story-data/books/${m[1]}/chapters/${m[2]}.json`;
  return null;
}

async function api(path, options = {}) {
  if (STATIC) {
    const file = staticPath(path);
    if (!file || (options.method && options.method !== "GET")) throw new Error("Bản xem tĩnh không hỗ trợ thao tác này");
    const res = await fetch(file);
    if (!res.ok) throw new Error(res.status === 404 ? "Không tìm thấy dữ liệu" : `Lỗi ${res.status}`);
    return res.json();
  }
  const res = await fetch(`api${path}`, options);
  if (res.status === 204) return null;
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    throw new Error(detail || `Lỗi ${res.status}`);
  }
  return body;
}

const store = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch { /* storage unavailable */ } },
};

let toastTimer;
function toast(text) {
  const el = $("toast");
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), 3500);
}

function initials(name) {
  const words = name.replace(/[^\p{L}\p{N}\s]/gu, "").trim().split(/\s+/).filter(Boolean);
  if (!words.length) return "?";
  const first = words[0][0];
  const last = words.length > 1 ? words[words.length - 1][0] : "";
  return (first + last).toUpperCase();
}

function avatar(name, color, cls = "avatar") {
  return h("div", { class: cls, style: `background:${color}` }, initials(name));
}

const STATUS_LABEL = { pending: "Đang chờ", processing: "Đang phân tích", ready: "Sẵn sàng", failed: "Lỗi" };
const UNKNOWN_COLOR = "#6f6a63";

function showScreen(id, title = "") {
  document.querySelectorAll(".screen").forEach((s) => s.classList.toggle("active", s.id === id));
  $("banner").hidden = true;
  $("topbar-title").textContent = title;
}

// ---------- router ----------

let cleanup = () => {};

function route() {
  cleanup();
  cleanup = () => {};
  const match = location.hash.match(/^#\/books\/(\d+)/);
  if (match) openBook(Number(match[1]));
  else showLibrary();
}
window.addEventListener("hashchange", route);

// ---------- library ----------

async function showLibrary() {
  showScreen("screen-library");
  renderBookList();
  if (STATIC) return;
  try {
    const health = await api("/health");
    const banner = $("banner");
    banner.hidden = health.llm_configured;
    banner.textContent = "Chưa cấu hình OPENAI_API_KEY — hãy điền vào file .env rồi khởi động lại server để phân tích sách mới.";
  } catch { /* ignore */ }
}

async function renderBookList() {
  const list = $("book-list");
  let books;
  try {
    books = await api("/books");
  } catch (err) {
    list.replaceChildren(h("div", { class: "empty" }, `Không tải được danh sách: ${err.message}`));
    return;
  }
  if (!books.length) {
    list.replaceChildren(h("div", { class: "empty" }, "Chưa có cuốn sách nào. Hãy tải lên cuốn đầu tiên."));
    return;
  }
  list.replaceChildren(
    ...books.map((b) =>
      h("div", { class: "book-card", onclick: () => (location.hash = `#/books/${b.id}`) },
        h("div", { style: "font-size:26px" }, "📕"),
        h("div", { class: "grow" },
          h("div", { class: "name" }, b.title),
          h("div", { class: "meta" },
            [b.author, `${b.chapter_count} chương`, b.status === "processing" ? `${Math.round(b.progress * 100)}%` : null]
              .filter(Boolean).join(" · "))),
        h("span", { class: `status ${b.status}` }, STATUS_LABEL[b.status] ?? b.status),
        !STATIC && h("button", {
          class: "delete-btn", title: "Xoá",
          onclick: async (e) => {
            e.stopPropagation();
            if (!confirm(`Xoá "${b.title}" và toàn bộ dữ liệu đã phân tích?`)) return;
            try { await api(`/books/${b.id}`, { method: "DELETE" }); renderBookList(); }
            catch (err) { toast(err.message); }
          },
        }, "×"),
      )),
  );
}

async function uploadFiles(fileList, title) {
  const files = [...fileList].filter((f) => /\.(pdf|txt|md|markdown)$/i.test(f.name));
  const statusEl = $("upload-status");
  statusEl.hidden = false;
  statusEl.classList.remove("error");
  if (!files.length) {
    statusEl.textContent = "Không có file PDF/TXT/Markdown nào.";
    statusEl.classList.add("error");
    return;
  }
  statusEl.textContent = `Đang tải lên ${files.length} file…`;
  const form = new FormData();
  files.forEach((f) => form.append("files", f, f.name));
  if (title) form.append("title", title);
  try {
    const res = await api("/books", { method: "POST", body: form });
    statusEl.hidden = true;
    if (res.duplicate) toast("Cuốn sách này đã có trong thư viện — dùng lại kết quả đã phân tích.");
    location.hash = `#/books/${res.book.id}`;
  } catch (err) {
    statusEl.textContent = err.message;
    statusEl.classList.add("error");
  }
}

function setupUpload() {
  const fileInput = $("file-input");
  const folderInput = $("folder-input");
  $("pick-files").onclick = () => fileInput.click();
  $("pick-folder").onclick = () => folderInput.click();
  fileInput.onchange = () => { uploadFiles(fileInput.files); fileInput.value = ""; };
  folderInput.onchange = () => {
    const first = folderInput.files[0];
    const folder = first?.webkitRelativePath?.split("/")[0];
    uploadFiles(folderInput.files, folder);
    folderInput.value = "";
  };
  const zone = $("dropzone");
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("drag"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("drag"));
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("drag");
    uploadFiles(e.dataTransfer.files);
  });
}

// ---------- book: analysis or viewer ----------

async function openBook(id) {
  let book;
  try {
    book = await api(`/books/${id}`);
  } catch (err) {
    toast(err.message);
    location.hash = "#/";
    return;
  }
  if (book.status === "ready") startViewer(book);
  else showAnalysis(book);
}

function showAnalysis(book) {
  showScreen("screen-analyze", book.title);
  let timer = null;
  let stopped = false;

  const render = (b) => {
    $("an-title").textContent = b.title;
    $("an-percent").textContent = `${Math.round(b.progress * 100)}%`;
    $("an-bar").style.width = `${b.progress * 100}%`;
    $("an-heading").textContent = b.status === "failed" ? "Phân tích bị lỗi" : "Đang đọc câu chuyện…";

    const total = b.chapter_count;
    const analyzed = Math.min(total, Math.round((Math.min(b.progress, 0.3) / 0.3) * total));
    const scripted = b.chapters.filter((c) => c.script_ready).length;
    const castDone = b.characters.length > 0;
    const state = (done, active) => (done ? "done" : active && b.status !== "failed" ? "running" : "");
    const steps = [
      ["Trích xuất văn bản", `${total} chương đã được tách và lưu lại`, "done"],
      ["Đọc và tóm tắt từng chương", `${analyzed}/${total} chương`, state(analyzed === total && b.progress >= 0.3, true)],
      ["Nhận diện nhân vật", castDone ? b.characters.map((c) => c.name).join(", ") : "Hợp nhất các tên gọi khác nhau của cùng một người",
        state(castDone, analyzed === total)],
      ["Chuyển thể thành hội thoại", `${scripted}/${total} chương`, state(b.status === "ready", castDone)],
    ];
    $("an-steps").replaceChildren(
      ...steps.map(([t, d, s], i) =>
        h("li", { class: s }, h("div", { class: "dot" }, s === "done" ? "✓" : i + 1),
          h("div", {}, h("div", { class: "t" }, t), h("div", { class: "d" }, s === "running" && b.current_step ? b.current_step : d)))),
    );
    const err = $("an-error");
    err.hidden = b.status !== "failed";
    err.textContent = b.error ?? "";
    $("an-retry").hidden = b.status !== "failed";
  };

  const poll = async () => {
    if (stopped) return;
    try {
      const b = await api(`/books/${book.id}`);
      if (stopped) return;
      if (b.status === "ready") { startViewer(b); return; }
      render(b);
      if (b.status !== "failed") timer = setTimeout(poll, 2000);
    } catch {
      timer = setTimeout(poll, 4000);
    }
  };

  $("an-retry").onclick = async () => {
    try {
      await api(`/books/${book.id}/retry`, { method: "POST" });
      clearTimeout(timer);
      poll();
    } catch (err) { toast(err.message); }
  };

  render(book);
  if (book.status !== "failed") timer = setTimeout(poll, 1500);
  cleanup = () => { stopped = true; clearTimeout(timer); };
}

// ---------- viewer ----------

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

class StoryPlayer {
  constructor(book) {
    this.book = book;
    this.chars = new Map(book.characters.map((c) => [c.id, c]));
    this.cache = new Map();
    this.chapterIdx = 0;
    this.script = null;
    this.sceneIdx = 0;
    this.msgIdx = -1; // -1 = scene not entered yet
    this.playing = false;
    this.speed = 1;
    this.token = 0;
    this.revealed = new Set();
    this.clues = [];
    this.sceneAliases = new Map();
    this.storageKey = `bv:book:${book.id}:chapter`;
  }

  // --- data ---

  async fetchChapter(index) {
    if (!this.cache.has(index)) this.cache.set(index, await api(`/books/${this.book.id}/chapters/${index}`));
    return this.cache.get(index);
  }

  async enterChapter(index) {
    this.chapterIdx = index;
    this.script = await this.fetchChapter(index);
    this.sceneIdx = 0;
    this.msgIdx = -1;
    // Characters introduced in earlier chapters count as known.
    for (const c of this.book.characters) {
      if (c.first_chapter_index != null && c.first_chapter_index < index) this.revealed.add(c.id);
    }
    store.set(this.storageKey, String(index));
    $("c-chapter").value = String(index);
    this.append(h("div", { class: "chapter-divider fade-in" },
      h("small", {}, `Chương ${index + 1}`), this.script.title || ""));
    this.renderHeader();
    this.renderTimeline();
    this.prefetch(index + 1);
  }

  prefetch(index) {
    if (index < this.book.chapters.length) this.fetchChapter(index).catch(() => {});
  }

  get scene() { return this.script?.scenes[this.sceneIdx] ?? null; }

  // --- playback ---

  play() {
    if (this.playing) return;
    this.playing = true;
    $("c-play").textContent = "⏸";
    this.run();
  }

  pause() {
    this.playing = false;
    this.token++;
    $("c-play").textContent = "▶";
    this.removeTyping();
  }

  async run() {
    const token = ++this.token;
    while (this.playing && token === this.token) {
      const more = await this.step(token);
      if (!more && token === this.token) { this.pause(); break; }
    }
  }

  async wait(ms, token) {
    await sleep(ms / this.speed);
    return token === this.token;
  }

  /** Advance by one item. Returns false when the story is over or playback was interrupted. */
  async step(token) {
    if (!this.scene) {
      const next = this.chapterIdx + 1;
      if (next >= this.book.chapters.length) {
        if (!this.ended) this.append(h("div", { class: "the-end fade-in" }, "— Hết —"));
        this.ended = true;
        return false;
      }
      await this.enterChapter(next);
      return this.wait(1200, token);
    }
    if (this.msgIdx < 0) {
      this.enterScene();
      this.msgIdx = 0;
      return this.wait(700, token);
    }
    const msg = this.scene.messages[this.msgIdx];
    if (!msg) {
      this.finishScene();
      return true;
    }
    if (msg.kind !== "narration") {
      this.showTyping(msg);
      const ok = await this.wait(Math.min(2200, 500 + msg.content.length * 12), token);
      this.removeTyping();
      if (!ok) return false;
    }
    this.renderMessage(msg);
    this.msgIdx++;
    const readMs = Math.min(6000, Math.max(1200, msg.content.length * 38));
    return this.wait(readMs, token);
  }

  enterScene() {
    const scene = this.scene;
    this.sceneAliases = new Map();
    for (const m of scene.messages) {
      if (m.character_id && m.display_name && !this.sceneAliases.has(m.character_id)) {
        this.sceneAliases.set(m.character_id, m.display_name);
      }
    }
    this.append(h("div", { class: "scene-marker fade-in" }, `📍 ${scene.location} · ${scene.time}`));
    this.renderHeader();
    this.renderContext();
    this.renderCast();
  }

  finishScene() {
    for (const clue of this.scene.new_clues) if (!this.clues.includes(clue)) this.clues.push(clue);
    this.renderClues();
    this.sceneIdx++;
    this.msgIdx = -1;
  }

  /** Show the rest of the current scene immediately. */
  skipScene() {
    const wasPlaying = this.playing;
    this.pause();
    if (!this.scene) { if (wasPlaying) this.play(); else this.stepOnce(); return; }
    if (this.msgIdx < 0) { this.enterScene(); this.msgIdx = 0; }
    for (; this.msgIdx < this.scene.messages.length; this.msgIdx++) this.renderMessage(this.scene.messages[this.msgIdx], false);
    this.finishScene();
    this.scrollToBottom(true);
    if (wasPlaying) this.play();
  }

  async stepOnce() {
    const token = ++this.token;
    await this.step(token);
  }

  async jumpTo(index) {
    const wasPlaying = this.playing;
    this.pause();
    this.ended = false;
    this.clues = [];
    this.renderClues();
    $("v-inner").replaceChildren();
    try {
      await this.enterChapter(index);
    } catch (err) {
      toast(err.message);
      return;
    }
    if (wasPlaying) this.play();
    else { this.enterScene(); this.msgIdx = 0; }
  }

  // --- rendering: chat ---

  append(node, animate = true) {
    if (!animate) node.classList.remove("fade-in");
    const box = $("v-messages");
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 160;
    $("v-inner").append(node);
    if (nearBottom) this.scrollToBottom();
  }

  scrollToBottom(force = false) {
    const box = $("v-messages");
    box.scrollTo({ top: box.scrollHeight, behavior: force ? "auto" : "smooth" });
  }

  speaker(msg) {
    const c = this.chars.get(msg.character_id);
    const name = msg.display_name || c?.name || "???";
    const color = msg.display_name || !c ? UNKNOWN_COLOR : c.color;
    return { name, color };
  }

  renderMessage(msg, animate = true) {
    if (msg.kind === "narration") {
      this.append(h("div", { class: "narration fade-in" },
        h("span", { class: "tag" }, "Người kể chuyện"), h("br"), msg.content), animate);
      return;
    }
    if (!msg.display_name && msg.character_id) this.revealed.add(msg.character_id);
    const { name, color } = this.speaker(msg);
    const bubble = h("div", { class: "bubble" },
      msg.action ? h("span", { class: "action" }, `(${msg.action}) `) : null, msg.content);
    this.append(h("div", { class: `msg ${msg.kind} fade-in` },
      avatar(name, color, "avatar sm"),
      h("div", { class: "body" }, h("div", { class: "who", style: `color:${color}` }, name), bubble)), animate);
    this.renderCast();
  }

  showTyping(msg) {
    const { name, color } = this.speaker(msg);
    const node = h("div", { class: `msg typing-row ${msg.kind === "thought" ? "thought" : ""} fade-in` },
      avatar(name, color, "avatar sm"),
      h("div", { class: "body" }, h("div", { class: "who", style: `color:${color}` }, name),
        h("div", { class: "bubble" }, h("div", { class: "typing" }, h("i"), h("i"), h("i")))));
    this.append(node);
  }

  removeTyping() {
    document.querySelectorAll(".typing-row").forEach((n) => n.remove());
  }

  // --- rendering: panels ---

  castEntry(c, role, dim = false) {
    const name = this.sceneAliases.get(c.id) || c.name;
    const color = this.sceneAliases.has(c.id) ? UNKNOWN_COLOR : c.color;
    return h("div", { class: `char ${dim ? "dim" : ""}` }, avatar(name, color),
      h("div", { class: "info" }, h("div", { class: "n" }, name), h("div", { class: "r" }, role)));
  }

  renderCast() {
    const presentIds = new Set(this.scene?.character_ids ?? []);
    const present = [...presentIds].map((id) => this.chars.get(id)).filter(Boolean);
    $("v-present").replaceChildren(...(present.length
      ? present.map((c) => this.castEntry(c, this.sceneAliases.has(c.id) ? "Chưa rõ danh tính" : c.intro))
      : [h("div", { class: "muted small" }, "—")]));

    const known = this.book.characters.filter((c) => this.revealed.has(c.id) && !presentIds.has(c.id));
    $("v-known").replaceChildren(...(known.length
      ? known.map((c) => this.castEntry(c, c.intro, true))
      : [h("div", { class: "muted small" }, "—")]));

    const hidden = this.book.characters.filter((c) => !this.revealed.has(c.id) && !presentIds.has(c.id)).length;
    $("v-hidden").textContent = hidden ? `+${hidden} nhân vật chưa xuất hiện` : "";

    $("v-stack").replaceChildren(...present.slice(0, 5).map((c) =>
      avatar(this.sceneAliases.get(c.id) || c.name, this.sceneAliases.has(c.id) ? UNKNOWN_COLOR : c.color)));
  }

  renderHeader() {
    $("v-chapter").textContent = `Chương ${this.chapterIdx + 1} · ${this.script?.title ?? ""}`;
    const scene = this.scene;
    const sceneCount = this.script?.scenes.length ?? 0;
    $("v-scene").textContent = scene
      ? `Cảnh ${this.sceneIdx + 1}/${sceneCount} · ${scene.title}`
      : `${sceneCount} cảnh`;
  }

  renderContext() {
    const scene = this.scene;
    if (!scene) return;
    const row = (k, v) => h("div", {}, h("div", { class: "k" }, k), v);
    $("v-context").replaceChildren(
      row("Thời gian", scene.time), row("Địa điểm", scene.location), row("Không khí", scene.mood));
  }

  renderClues() {
    $("v-clues").replaceChildren(...(this.clues.length
      ? this.clues.map((c) => h("div", { class: "clue" }, `📌 ${c}`))
      : [h("div", { class: "muted small" }, "Chưa có điều gì đáng chú ý.")]));
  }

  renderTimeline() {
    const items = this.book.chapters.slice(0, this.chapterIdx + 1).map((c) =>
      h("li", { class: c.index === this.chapterIdx ? "now" : "" }, `Ch.${c.index + 1} · ${c.title ?? ""}`));
    const rest = this.book.chapters.length - this.chapterIdx - 1;
    if (rest > 0) items.push(h("li", {}, `… còn ${rest} chương`));
    $("v-timeline").replaceChildren(...items);
  }
}

let player = null;

async function startViewer(book) {
  showScreen("screen-viewer", book.title);
  player?.pause();
  player = new StoryPlayer(book);

  $("v-cover").textContent = book.title;
  $("v-title").textContent = book.title;
  $("v-meta").textContent = [book.author, `${book.chapters.length} chương`].filter(Boolean).join(" · ");
  $("v-inner").replaceChildren();
  $("v-context").replaceChildren();
  player.renderClues();

  const select = $("c-chapter");
  select.replaceChildren(...book.chapters.map((c) =>
    h("option", { value: c.index }, `Chương ${c.index + 1}${c.title ? ` · ${c.title}` : ""}`)));
  select.onchange = () => player.jumpTo(Number(select.value));
  $("c-play").onclick = () => (player.playing ? player.pause() : player.play());
  $("c-skip").onclick = () => player.skipScene();
  $("c-prev").onclick = () => player.jumpTo(Math.max(0, player.chapterIdx - 1));
  document.querySelectorAll("#c-speed button").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.speed) === player.speed);
    b.onclick = () => {
      player.speed = Number(b.dataset.speed);
      document.querySelectorAll("#c-speed button").forEach((x) => x.classList.toggle("active", x === b));
    };
  });

  const saved = Number(store.get(player.storageKey) ?? 0);
  const start = Number.isInteger(saved) && saved >= 0 && saved < book.chapters.length ? saved : 0;
  try {
    await player.enterChapter(start);
    player.enterScene();
    player.msgIdx = 0;
  } catch (err) {
    toast(err.message);
    return;
  }
  $("c-status").textContent = "Bạn đang theo dõi câu chuyện — bấm ▶ để các nhân vật bắt đầu trò chuyện.";
  cleanup = () => player?.pause();
}

document.addEventListener("keydown", (e) => {
  if (!player || !$("screen-viewer").classList.contains("active")) return;
  if (e.target.closest("input, select, textarea")) return;
  if (e.code === "Space") { e.preventDefault(); player.playing ? player.pause() : player.play(); }
  if (e.code === "ArrowRight") player.skipScene();
});

if (STATIC) {
  document.querySelectorAll(".upload-only").forEach((el) => el.remove());
  $("library-sub").textContent = "Chọn một cuốn sách để theo dõi câu chuyện qua những đoạn chat giữa các nhân vật.";
  document.querySelector("#screen-library .section-title").textContent = "Sách";
} else {
  setupUpload();
}
route();
