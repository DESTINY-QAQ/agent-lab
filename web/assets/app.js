"use strict";

const byId = (id) => document.getElementById(id);
const generateForm = byId("generate-form");
const answerForm = byId("answer-form");
const topic = byId("topic");
const filename = byId("filename");
const dialog = byId("details");
const dialogBody = byId("details-body");

let filenames = [];
let quiz = null;
let latestRecord = null;
let previewFilename = null;
let previewRequest;
let busy = false;

async function request(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("连接已断开，请检查本地服务是否在运行。");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) {
    const detail = typeof data?.detail === "string" ? data.detail : null;
    const error = new Error(detail || `请求失败（HTTP ${response.status}），请稍后重试。`);
    error.status = response.status;
    error.code = data?.code;
    throw error;
  }
  return data;
}

function setStatus(id, text = "") {
  const element = byId(id);
  element.textContent = text;
  element.hidden = !text;
}

function setConnection(connected) {
  const element = byId("connection");
  element.dataset.state = connected ? "online" : "offline";
  element.textContent = connected ? "本地服务已连接" : "笔记库连接失败";
}

function currentMode() {
  return generateForm.elements.mode.value;
}

function syncControls() {
  const byTopic = currentMode() === "topic";
  byId("topic-fields").hidden = !byTopic;
  byId("file-fields").hidden = byTopic;
  topic.disabled = !byTopic || busy;
  filename.disabled = byTopic || busy || filenames.length === 0;
  byId("generate").disabled = busy || (!byTopic && filenames.length === 0);
  for (const radio of generateForm.elements.mode) radio.disabled = busy;
  for (const chip of byId("suggestions").querySelectorAll("button")) chip.disabled = busy;
  byId("submit-answer").disabled = busy || !quiz || quiz.completed || quiz.expired;
  byId("answer").readOnly = busy || Boolean(quiz?.completed || quiz?.expired);
  byId("use-note").disabled = busy;
}

function setBusy(form, active, progress = "") {
  busy = active;
  form.setAttribute("aria-busy", String(active));
  setStatus(form === generateForm ? "generation-progress" : "answer-progress", progress);
  syncControls();
}

function createText(tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

function createNoteItem(name, hit = null) {
  const item = document.createElement("li");
  const button = createText("button", "", "note-link");
  button.type = "button";
  const glyph = createText("span", "", "note-glyph");
  glyph.setAttribute("aria-hidden", "true");
  glyph.append(createText("span", "", "icon icon-file"));
  const arrow = createText("span", "↗", "note-arrow");
  arrow.setAttribute("aria-hidden", "true");
  const label = createText("span", name, "note-name");
  if (hit) label.append(createText("span", `第 ${hit.line_number} 行 · ${hit.content}`, "note-excerpt"));
  button.append(glyph, label, arrow);
  button.addEventListener("click", () => openNote(name));
  item.append(button);
  return item;
}

function renderNotes() {
  const priorSelection = filename.value;
  const options = filenames.map((name) => new Option(name, name));
  filename.replaceChildren(...options);
  if (filenames.includes(priorSelection)) filename.value = priorSelection;
  byId("note-list").replaceChildren(...filenames.map(name => createNoteItem(name)));
  byId("note-count").textContent = `${filenames.length} 篇`;
  setStatus("library-status", filenames.length === 0 ? "笔记库暂无笔记。请把 Markdown 或 TXT 文件放入 notes 文件夹。" : "");

  const suggestions = byId("suggestions");
  const label = suggestions.firstElementChild;
  suggestions.replaceChildren(label);
  const examples = { "python_dict.md": "Python 字典", "agent_intro.md": "Agent 循环" };
  for (const [note, example] of Object.entries(examples)) {
    if (!filenames.includes(note)) continue;
    const chip = createText("button", example, "chip");
    chip.type = "button";
    chip.addEventListener("click", () => {
      topic.value = example;
      topic.focus();
    });
    suggestions.append(chip);
  }
  suggestions.hidden = suggestions.childElementCount === 1;
  syncControls();
}

const query = byId("note-query");
let searchTimer;
let searchVersion = 0;
query.addEventListener("input", () => {
  clearTimeout(searchTimer);
  const version = ++searchVersion;
  const value = query.value.trim();
  if (!value) {
    renderNotes();
    return;
  }
  byId("note-list").replaceChildren();
  byId("note-count").textContent = "…";
  setStatus("library-status", "正在检索本地笔记…");
  searchTimer = setTimeout(async () => {
    try {
      const data = await request(`/notes/search?${new URLSearchParams({ q: value })}`);
      if (version !== searchVersion) return;
      byId("note-count").textContent = `${data.count} 篇`;
      byId("note-list").replaceChildren(...data.matches.map(hit => createNoteItem(hit.filename, hit)));
      const hints = [];
      if (!data.count) hints.push("没有匹配的笔记，请尝试更短的关键词。");
      if (data.truncated) hints.push("仅展示最相关的 5 篇。");
      if (data.skipped) hints.push(`${data.skipped} 篇超长或不可读，已跳过。`);
      setStatus("library-status", hints.join(" "));
    } catch (error) {
      if (version !== searchVersion) return;
      byId("note-count").textContent = "—";
      setStatus("library-status", error.message);
    }
  }, 220);
});

async function loadNotes() {
  const retry = byId("reload-notes");
  retry.hidden = true;
  setStatus("library-status", "正在加载笔记…");
  try {
    const data = await request("/notes");
    filenames = data.filenames;
    query.disabled = false;
    const offline = data.mode === "offline";
    byId("mode-label").textContent = offline
      ? "离线填空 · 按原文核对，不调用模型"
      : "AI 简答 · 相关笔记和作答将发送给 DeepSeek";
    byId("generate").textContent = offline ? "生成填空题 →" : "生成简答题 →";
    setConnection(true);
    renderNotes();
  } catch (error) {
    setConnection(false);
    setStatus("library-status", error.message);
    retry.hidden = false;
  }
}

function questionText(answer) {
  return answer.replace(/\r?\n已读取来源：[^\r\n]+。$/u, "").trim();
}

async function loadLatestRecord() {
  byId("latest-record").hidden = true;
  setStatus("history-status", "正在加载练习记录…");
  try {
    const data = await request("/quiz/latest");
    latestRecord = data.record;
    if (!latestRecord) {
      setStatus("history-status", "完成一道自测题后，最近一次作答会显示在这里。");
      return;
    }
    byId("record-file").textContent = latestRecord.filename;
    const time = byId("record-date");
    const date = new Date(latestRecord.created_at);
    time.dateTime = Number.isNaN(date.getTime()) ? "" : date.toISOString();
    time.textContent = time.dateTime ? new Intl.DateTimeFormat("zh-CN").format(date) : "";
    byId("record-question").textContent = questionText(latestRecord.question);
    setStatus("history-status");
    byId("latest-record").hidden = false;
  } catch (error) {
    setStatus("history-status", error.message);
  }
}

function openDetails(title) {
  previewRequest = null;
  previewFilename = null;
  byId("details-title").textContent = title;
  byId("details-actions").hidden = true;
  dialogBody.replaceChildren();
  if (!dialog.open) dialog.showModal();
}

async function openNote(name) {
  openDetails(name);
  dialogBody.append(createText("p", "正在读取笔记…", "muted"));
  const pending = request(`/notes/content?${new URLSearchParams({ filename: name })}`);
  previewRequest = pending;
  try {
    const note = await pending;
    if (!dialog.open || previewRequest !== pending) return;
    dialogBody.replaceChildren(createText("p", note.content || "这篇笔记没有正文。", "preserve-lines"));
    previewFilename = name;
    byId("details-actions").hidden = !filenames.includes(name);
  } catch (error) {
    if (dialog.open && previewRequest === pending) {
      dialogBody.replaceChildren(createText("p", error.message));
    }
  }
}

function evidenceText(item) {
  return item ? `原文 · 第 ${item.line} 行\n${item.quote}` : "";
}

function openLatestRecord() {
  if (!latestRecord) return;
  openDetails("最近一次练习");
  for (const [title, text] of [
    ["来源笔记", latestRecord.filename],
    ["题目", questionText(latestRecord.question)],
    ["你的作答", latestRecord.user_answer],
    ["作答反馈", latestRecord.feedback],
    ["核对依据", evidenceText(latestRecord.evidence)],
  ]) {
    dialogBody.append(createText("h3", title), createText("p", text, "preserve-lines"));
  }
}

function markSection() {
  const active = [ "#practice", "#library", "#history" ].includes(location.hash) ? location.hash : "#practice";
  for (const link of document.querySelectorAll(".nav-link")) {
    if (link.hash === active) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
}

function usePreviewNote() {
  if (busy || !filenames.includes(previewFilename)) return;
  const name = previewFilename;
  dialog.close();
  generateForm.elements.mode.value = "file";
  filename.value = name;
  syncControls();
  setStatus("generation-error");
  location.hash = "practice";
  byId("generate").focus();
}

function resultError(result) {
  if (!result.ok) return result.error || "这次请求没有完成，请重试。";
  if (result.insufficient) return result.answer || "笔记资料不足。";
  return "";
}

// A refresh or lost response should not require another generation request.
const draftKey = "agent-lab.quiz.v1";
function saveDraft() {
  try {
    if (!quiz || quiz.completed || quiz.expired) sessionStorage.removeItem(draftKey);
    else sessionStorage.setItem(draftKey, JSON.stringify({ ...quiz, draft: byId("answer").value }));
  } catch { /* Storage can be disabled in private windows. */ }
}

function showQuestion(item) {
  quiz = { id: item.id, source: item.source, text: item.text, completed: false, expired: false };
  byId("question").textContent = quiz.text;
  byId("quiz-source").textContent = quiz.source;
  byId("answer").value = item.draft || "";
  setStatus("answer-error");
  byId("feedback").hidden = true;
  byId("quiz").hidden = false;
}

byId("answer").addEventListener("input", saveDraft);
try {
  const saved = JSON.parse(sessionStorage.getItem(draftKey));
  if (saved?.id && saved.source && saved.text) showQuestion(saved);
} catch { /* An unreadable draft must not block a new quiz. */ }

generateForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const byTopic = currentMode() === "topic";
  const input = byTopic ? topic.value.trim() : filename.value;
  if (!input) {
    setStatus("generation-error", byTopic ? "请输入复习主题。" : "请选择一篇笔记。");
    return;
  }
  setStatus("generation-error");
  setBusy(generateForm, true, byTopic ? "正在查找相关笔记并生成题目…" : "正在根据笔记生成题目…");
  let generated = false;
  try {
    const result = await request(
      byTopic ? "/quiz/generate-by-topic" : "/quiz/generate",
      byTopic ? { topic: input } : { filename: input },
    );
    const error = resultError(result);
    if (error) throw new Error(error);
    if (!result.quiz_id || !result.read_files?.[0] || !result.answer?.trim()) {
      throw new Error("本次出题结果不完整，请重新出题。");
    }
    showQuestion({ id: result.quiz_id, source: result.read_files[0], text: questionText(result.answer) });
    saveDraft();
    generated = true;
  } catch (error) {
    setStatus("generation-error", error.message);
  } finally {
    setBusy(generateForm, false);
  }
  if (generated) byId("question").focus();
});

answerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy || !quiz || quiz.completed || quiz.expired) return;
  const answer = byId("answer").value.trim();
  if (!answer) {
    setStatus("answer-error", "请输入答案。");
    return;
  }
  setStatus("answer-error");
  setBusy(answerForm, true, "正在对照笔记评阅答案…");
  try {
    const result = await request("/quiz/answer", { quiz_id: quiz.id, user_answer: answer });
    const error = resultError(result);
    if (error) throw new Error(error);
    quiz.completed = true;
    saveDraft();
    byId("evidence").textContent = evidenceText(result.evidence);
    byId("feedback-text").textContent = result.answer;
    byId("feedback").hidden = false;
    byId("feedback").focus();
    void loadLatestRecord();
  } catch (error) {
    if (error.status === 404 || ["changed", "completed", "mode_changed"].includes(error.code)) {
      quiz.expired = true;
      saveDraft();
    }
    setStatus("answer-error", error.message);
  } finally {
    setBusy(answerForm, false);
  }
});

generateForm.addEventListener("change", () => {
  setStatus("generation-error");
  syncControls();
});
byId("quiz-source").addEventListener("click", () => openNote(quiz.source));
byId("open-record").addEventListener("click", openLatestRecord);
byId("reload-notes").addEventListener("click", loadNotes);
byId("use-note").addEventListener("click", usePreviewNote);
window.addEventListener("hashchange", markSection);

markSection();
syncControls();
void loadNotes();
void loadLatestRecord();
