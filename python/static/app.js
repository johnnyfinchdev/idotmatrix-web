"use strict";
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const size = () => Number($("#size").value);

/* ---------- comunicacion ---------- */
let toastTimer;
function toast(message, bad = false) {
  const t = $("#toast");
  t.textContent = message;
  t.className = "show" + (bad ? " bad" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = ""), bad ? 6000 : 2000);
  const li = document.createElement("li");
  li.textContent = `${new Date().toLocaleTimeString()} · ${message}`;
  $("#history ul").prepend(li);
  while ($("#history ul").children.length > 50) $("#history ul").lastChild.remove();
}

function showStatus(s) {
  if (s.connected === undefined) return;
  const b = $("#status");
  b.textContent = s.connected ? `${s.demo ? "Demo" : "Conectado"} · ${s.address}` : s.demo ? "Demo sin conectar" : "Sin conexión";
  b.classList.toggle("ok", s.connected);
}

async function api(path, body) {
  const options = { method: "POST", headers: { "X-IDM": "1" } };
  if (body instanceof FormData) options.body = body;
  else {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body || {});
  }
  let data;
  try {
    data = await (await fetch(path, options)).json();
  } catch {
    throw new Error("No se puede hablar con el servidor. ¿Sigue abierto app.py?");
  }
  showStatus(data);
  if (!data.ok) throw new Error(data.error);
  return data;
}

async function busy(button, work, done = "Enviado") {
  if (button) button.disabled = true;
  try {
    await work();
    if (done) toast(done);
  } catch (error) {
    toast(error.message, true);
  } finally {
    if (button) button.disabled = false;
  }
}

/* ---------- conexion ---------- */
$("#scan").onclick = e => busy(e.target, async () => {
  toast("Buscando paneles…");
  const { devices } = await api("/api/scan");
  $("#found").replaceChildren(...devices.map(d => new Option(d, d)));
  if (!devices.length) throw new Error("No se ha encontrado ningún panel IDM-*.");
  $("#address").value = devices[0];
  toast(`Encontrados: ${devices.join(", ")}`);
}, null);
$("#connect").onclick = e => busy(e.target, async () => {
  toast("Conectando…");
  const data = await api("/api/connect", { address: $("#address").value || "auto" });
  $("#address").value = data.address;
  localStorage.setItem("address", data.address);
}, "Conectado");
$("#disconnect").onclick = e => busy(e.target, () => api("/api/disconnect"), "Desconectado");

/* ---------- pestanas ---------- */
$$("#tabs button").forEach(b => (b.onclick = () => {
  $$("#tabs button, main section").forEach(x => x.classList.remove("on"));
  b.classList.add("on");
  $("#" + b.dataset.tab).classList.add("on");
}));

/* ---------- botones y formularios genericos ---------- */
$$("button[data-do]").forEach(b => (b.onclick = () => {
  const { do: name, confirm: question, ...data } = b.dataset;
  if (question && !confirm(question)) return;
  busy(b, () => api("/api/do/" + name, data));
}));

$$("form[data-do]").forEach(form => (form.onsubmit = event => {
  event.preventDefault();
  if (form.dataset.confirm && !confirm(form.dataset.confirm)) return;
  const body = new FormData(form);
  body.set("size", size());
  if (event.submitter?.name) body.set(event.submitter.name, event.submitter.value);
  if (form.dataset.do === "text") {
    // hay un <select> y un <input file> llamados "font": se envia solo uno
    const file = form.querySelector("input[type=file][name=font]").files[0];
    body.delete("font");
    body.set("font", file || form.querySelector("select[name=font]").value);
  }
  const name = form.dataset.do;
  let send = body;
  if (name === "effect") {
    send = { style: body.get("style"), colors: $$("#colors input").map(i => i.value) };
  }
  busy(event.submitter, () => api("/api/do/" + name, send));
}));

$$("input[type=range]").forEach(r => (r.oninput = () => (r.closest("label").querySelector("output").value = r.value)));
$$("input[type=file][name=file]").forEach(input => (input.onchange = () => {
  const img = input.closest("form").querySelector(".preview");
  if (img.src) URL.revokeObjectURL(img.src);
  if (input.files[0]) img.src = URL.createObjectURL(input.files[0]);
  else img.removeAttribute("src");
}));

/* ---------- efectos ---------- */
$("#addColor").onclick = () => {
  const n = $$("#colors input").length;
  if (n >= 7) return toast("Máximo 7 colores", true);
  const i = Object.assign(document.createElement("input"), { type: "color", value: "#ffff00" });
  i.setAttribute("aria-label", `Color ${n + 1}`);
  $("#colors").append(i);
};
$("#delColor").onclick = () => {
  if ($$("#colors input").length <= 2) return toast("Mínimo 2 colores", true);
  $("#colors").lastElementChild.remove();
};

/* ---------- marcador ---------- */
$$("[data-score]").forEach(b => (b.onclick = () => {
  const [side, step] = b.dataset.score.split(":");
  const input = $("#scoreForm").elements[side];
  input.value = Math.min(999, Math.max(0, Number(input.value) + Number(step)));
  $("#scoreForm").requestSubmit();
}));
$("#zero").onclick = () => {
  $("#scoreForm").reset();
  $("#scoreForm").requestSubmit();
};

/* ---------- lienzo ---------- */
const canvas = $("#canvas"), ctx = canvas.getContext("2d");
let grid = [], painting = false, erasing = false, queue = new Map(), sending = false;

function blank() { grid = Array(size() * size()).fill("#000000"); render(); }
function render() {
  const n = size(), c = canvas.width / n;
  ctx.fillStyle = "#222";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  grid.forEach((color, i) => {
    ctx.fillStyle = color;
    ctx.fillRect((i % n) * c, Math.floor(i / n) * c, c - 1, c - 1);
  });
}
async function flush() {
  if (sending) return;
  sending = true;
  while (queue.size) {
    const pixels = [...queue.values()];
    queue.clear();
    try { await api("/api/do/pixels", { size: size(), pixels }); }
    catch (error) { toast(error.message, true); queue.clear(); }
  }
  sending = false;
}
function paint(event) {
  const box = canvas.getBoundingClientRect(), n = size();
  const x = Math.floor((event.clientX - box.left) / box.width * n);
  const y = Math.floor((event.clientY - box.top) / box.height * n);
  if (x < 0 || y < 0 || x >= n || y >= n) return;
  const color = erasing ? "#000000" : $("#pen").value;
  if (grid[y * n + x] === color) return;
  grid[y * n + x] = color;
  render();
  if ($("#live").checked) { queue.set(y * n + x, { x, y, color }); flush(); }
}
canvas.onpointerdown = e => { painting = true; canvas.setPointerCapture(e.pointerId); paint(e); };
canvas.onpointermove = e => painting && paint(e);
canvas.onpointerup = canvas.onpointercancel = () => (painting = false);
$("#eraser").onclick = e => { erasing = !erasing; e.target.setAttribute("aria-pressed", erasing); };
$("#clear").onclick = blank;
$("#size").onchange = () => { localStorage.setItem("size", size()); blank(); };

function exportCanvas() {
  const out = document.createElement("canvas"), n = size();
  out.width = out.height = n;
  const o = out.getContext("2d");
  grid.forEach((color, i) => { o.fillStyle = color; o.fillRect(i % n, Math.floor(i / n), 1, 1); });
  return new Promise(resolve => out.toBlob(resolve, "image/png"));
}
$("#save").onclick = async () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await exportCanvas());
  a.download = "dibujo.png";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
$("#load").onchange = async e => {
  if (!e.target.files[0]) return;
  try {
    const bitmap = await createImageBitmap(e.target.files[0]), n = size();
    const out = document.createElement("canvas");
    out.width = out.height = n;
    const o = out.getContext("2d");
    o.imageSmoothingEnabled = false;
    o.fillRect(0, 0, n, n);
    o.drawImage(bitmap, 0, 0, n, n);
    const d = o.getImageData(0, 0, n, n).data;
    grid = grid.map((_, i) => "#" + [0, 1, 2].map(k => d[i * 4 + k].toString(16).padStart(2, "0")).join(""));
    render();
  } catch { toast("No se pudo abrir la imagen", true); }
  e.target.value = "";
};
$("#sendDrawing").onclick = e => busy(e.target, async () => {
  const body = new FormData();
  body.set("size", size());
  body.set("pixelated", "true");
  body.set("file", await exportCanvas(), "dibujo.png");
  await api("/api/do/image", body);
});

/* ---------- arranque ---------- */
$("#size").value = localStorage.getItem("size") || "32";
$("#address").value = localStorage.getItem("address") || "";
blank();
fetch("/api/status").then(r => r.json()).then(showStatus).catch(() => {});
