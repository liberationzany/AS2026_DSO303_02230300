// Exam portal SPA. No framework: the page is small and must load fast at exam start.
const API = (window.EXAM_CONFIG || {}).apiBase || "/api";
const $ = (id) => document.getElementById(id);
let token = sessionStorage.getItem("token");
let me = null;
let attempt = null;
let dirty = {};
let saveTimer = null;
let clockTimer = null;

async function api(method, path, body) {
  const res = await fetch(API + path, {
    method,
    headers: { "content-type": "application/json", ...(token ? { authorization: "Bearer " + token } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || res.status);
  return data;
}

function show(id) {
  for (const s of ["login", "student", "exam", "tutor"]) $(s).hidden = s !== id;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// ------------------------------------------------------------------ sign-in
$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  try {
    const r = await api("POST", "/auth/login", { username: f.get("username"), password: f.get("password") });
    token = r.accessToken;
    sessionStorage.setItem("token", token);
    await boot();
  } catch (err) {
    $("login-msg").textContent = "Sign-in failed: " + err.message;
    $("login-msg").className = "msg err";
  }
});

async function boot() {
  if (!token) return show("login");
  try {
    me = await api("GET", "/me");
  } catch {
    sessionStorage.removeItem("token");
    token = null;
    return show("login");
  }
  $("who").innerHTML = `${esc(me.username)} · ${esc(me.role)} <button class="secondary" id="logout">Sign out</button>`;
  $("logout").onclick = () => { sessionStorage.clear(); location.reload(); };
  if (me.role === "student") await loadStudent(); else await loadTutor();
}

// ------------------------------------------------------------------ student
async function loadStudent() {
  show("student");
  const { exams } = await api("GET", "/exams");
  $("exam-list").innerHTML = exams.map((x) =>
    `<li>${esc(x.title)} (${esc(x.course_code)}, ${x.duration_minutes} min) <button data-exam="${esc(x.exam_id)}">Open</button></li>`).join("") || "<li>No exams open.</li>";
  $("exam-list").querySelectorAll("button").forEach((b) => (b.onclick = () => openExam(b.dataset.exam)));
  const { results } = await api("GET", "/results");
  $("results").innerHTML = results.map((r) =>
    `<li>${esc(r.title)}: ${r.score}/${r.max_score}${r.needs_review ? " (short answers awaiting tutor review)" : ""}</li>`).join("") || "<li>None yet.</li>";
}

async function openExam(examId) {
  attempt = await api("POST", `/exams/${encodeURIComponent(examId)}/start`);
  if (attempt.status !== "in_progress") { alertMsg("This exam has already been submitted."); return; }
  show("exam");
  $("exam-title").textContent = attempt.title;
  $("questions").innerHTML = attempt.questions.map((q) => {
    const saved = attempt.saved[String(q.question_no).padStart(3, "0")] ?? "";
    const body = q.kind === "mcq"
      ? q.options.map((o, i) => `<label><input type="radio" name="q${q.question_no}" value="${i}" ${saved === String(i) ? "checked" : ""}> ${esc(o)}</label>`).join("")
      : `<textarea name="q${q.question_no}">${esc(saved)}</textarea>`;
    return `<li><p>${esc(q.prompt)} <small>(${q.marks} marks)</small></p>${body}</li>`;
  }).join("");
  clearInterval(saveTimer); clearInterval(clockTimer);
  saveTimer = setInterval(autosave, 30000);           // the 30-second autosave
  clockTimer = setInterval(tick, 1000); tick();
}

$("questions").addEventListener("input", (e) => {   // attached once; collects changed answers
  dirty[Number(e.target.name.slice(1))] = e.target.value;
});

async function autosave() {
  const batch = dirty; dirty = {};
  if (!Object.keys(batch).length) return;
  try {
    const r = await api("PUT", `/attempts/${encodeURIComponent(attempt.attemptId)}/answers`, { answers: batch });
    $("save-msg").textContent = `Saved ${r.saved} answer(s) at ${new Date(r.savedAt * 1000).toLocaleTimeString()}`;
    $("save-msg").className = "msg";
  } catch (err) {
    dirty = { ...batch, ...dirty };                  // keep unsaved answers; retry on the next tick
    $("save-msg").textContent = "Save failed, retrying: " + err.message;
    $("save-msg").className = "msg err";
  }
}

function tick() {
  const left = attempt.deadline - Math.floor(Date.now() / 1000);
  $("timer").textContent = left > 0 ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} left` : "Time is up";
  if (left <= 0) submitExam();
}

$("submit-exam").onclick = () => submitExam();
async function submitExam() {
  clearInterval(saveTimer); clearInterval(clockTimer);
  await autosave();
  try {
    await api("POST", `/attempts/${encodeURIComponent(attempt.attemptId)}/submit`);
  } catch (err) { /* already submitted */ }
  await loadStudent();
  alertMsg("Exam submitted. Marking is in progress.");
}

function alertMsg(t) { $("upload-msg").textContent = t; }

$("upload-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  const file = f.get("file");
  try {
    const p = await api("POST", "/uploads", { fileName: file.name, size: file.size, courseCode: f.get("course") });
    await putWithProgress(p, file);                   // straight to S3: the API never sees the bytes
    $("upload-msg").textContent = `Uploaded ${file.name}. Your tutor has been notified.`;
    $("upload-msg").className = "msg";
  } catch (err) {
    $("upload-msg").textContent = "Upload failed: " + err.message;
    $("upload-msg").className = "msg err";
  }
});

function putWithProgress(p, file) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("PUT", p.uploadUrl);
    x.setRequestHeader("content-type", p.contentType);
    for (const [k, v] of Object.entries(p.headers || {})) x.setRequestHeader(k, v);
    $("upload-progress").hidden = false;
    x.upload.onprogress = (ev) => { $("upload-progress").value = (ev.loaded / ev.total) * 100; };
    x.onload = () => (x.status < 300 ? resolve() : reject(new Error("S3 returned " + x.status)));
    x.onerror = () => reject(new Error("network error"));
    x.send(file);
  });
}

// ------------------------------------------------------------------ tutor
async function loadTutor() {
  show("tutor");
  const { exams } = await api("GET", "/exams");
  $("tutor-exams").innerHTML = exams.map((x) =>
    `<tr><td>${esc(x.title)}</td><td>${esc(x.course_code)}</td><td>${x.results_released ? "released" : "not released"}</td>
     <td>${x.results_released ? "" : `<button data-exam="${esc(x.exam_id)}">Release results</button>`}</td></tr>`).join("");
  $("tutor-exams").querySelectorAll("button").forEach((b) => (b.onclick = async () => {
    await api("POST", `/exams/${encodeURIComponent(b.dataset.exam)}/release`); loadTutor();
  }));
  const { submissions } = await api("GET", "/submissions");
  $("submissions").innerHTML = submissions.map((s) =>
    `<tr><td>${new Date(s.received_at).toLocaleString()}</td><td>${esc(s.course_code)}</td><td>${esc(s.username)}</td>
     <td>${esc(s.original_name)}</td><td>${(s.size_bytes / 1048576).toFixed(1)} MB</td><td>${esc(s.status)}</td></tr>`).join("");
}

boot();
