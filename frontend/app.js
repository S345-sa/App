"use strict";

const $ = (id) => document.getElementById(id);

const FORMAT_LABELS = {
  markdown: "Markdown", html: "HTML", text: "نص عادي", pdf: "PDF",
  docx: "Word (DOCX)", rtf: "RTF", epub: "EPUB", csv: "CSV",
  json: "JSON", xml: "XML", latex: "LaTeX", rst: "reStructuredText",
};
const fmt = (id) => FORMAT_LABELS[id] || id || "—";

const SOURCE_LABELS = {
  "claude+web": "بحث مباشر عبر Claude + الويب",
  claude: "تحليل مباشر عبر Claude",
  cache: "نتيجة محفوظة مسبقًا",
  "heuristic-fallback": "تقدير افتراضي (البحث غير متاح)",
};

const DECISION = {
  already_optimal: { cls: "ok", text: "لا حاجة للتحويل" },
  already_suitable: { cls: "warn", text: "ملفك مناسب أصلًا" },
  converted: { cls: "convert", text: "تم التحويل" },
  converted_override: { cls: "convert", text: "تم التحويل (حسب طلبك)" },
  unsupported_source: { cls: "bad", text: "صيغة غير مدعومة" },
};

async function init() {
  // capability banner
  try {
    const h = await (await fetch("/api/health")).json();
    const live = h.research && h.research.live;
    $("capability").textContent = live
      ? "✓ البحث المباشر عن النماذج مُفعّل."
      : "ℹ️ مفتاح API غير مضبوط — سيُستخدم تقدير افتراضي بدل البحث المباشر.";
  } catch (_) {}

  // populate target formats
  try {
    const f = await (await fetch("/api/formats")).json();
    const sel = $("target");
    f.targets.forEach((t) => {
      const o = document.createElement("option");
      o.value = t.id;
      o.textContent = fmt(t.id);
      sel.appendChild(o);
    });
  } catch (_) {}

  wireDropzone();
  $("form").addEventListener("submit", onSubmit);
}

function wireDropzone() {
  const drop = $("drop");
  const input = $("file");
  const label = $("fileLabel");
  input.addEventListener("change", () => {
    label.textContent = input.files.length ? input.files[0].name : "اسحب الملف هنا أو انقر للاختيار";
  });
  ["dragenter", "dragover"].forEach((e) =>
    drop.addEventListener(e, (ev) => { ev.preventDefault(); drop.classList.add("over"); })
  );
  ["dragleave", "drop"].forEach((e) =>
    drop.addEventListener(e, (ev) => { ev.preventDefault(); drop.classList.remove("over"); })
  );
  drop.addEventListener("drop", (ev) => {
    if (ev.dataTransfer.files.length) {
      input.files = ev.dataTransfer.files;
      label.textContent = input.files[0].name;
    }
  });
}

async function onSubmit(ev) {
  ev.preventDefault();
  const file = $("file").files[0];
  const model = $("model").value.trim();
  if (!file || !model) return;

  const btn = $("submit");
  btn.disabled = true;
  btn.textContent = "جارٍ التحليل…";

  const fd = new FormData();
  fd.append("file", file);
  fd.append("model", model);
  if ($("target").value) fd.append("target", $("target").value);

  try {
    const resp = await fetch("/api/convert", { method: "POST", body: fd });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "حدث خطأ غير متوقع.");
    render(data);
  } catch (err) {
    renderError(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "حلّل وحوّل";
  }
}

function render(d) {
  $("result").classList.remove("hidden");
  const decision = DECISION[d.decision] || { cls: "convert", text: d.decision };
  const banner = $("banner");
  banner.className = "banner " + decision.cls;
  banner.textContent = decision.text;

  $("message").textContent = d.message || "";
  $("detected").textContent = `${fmt(d.detected_format)} (${Math.round(d.detection_confidence * 100)}%)`;
  $("best").textContent = fmt(d.best_format);
  $("source").textContent = SOURCE_LABELS[d.research_source] || d.research_source;
  $("confidence").textContent = `${Math.round(d.research_confidence * 100)}%`;
  $("reasoning").textContent = d.research_reasoning || "—";

  const dl = $("download");
  if (d.download && d.download.url) {
    dl.href = d.download.url;
    dl.classList.remove("hidden");
    const kb = Math.max(1, Math.round(d.download.size_bytes / 1024));
    dl.textContent = `تنزيل ${d.download.filename} (${kb} ك.ب)`;
  } else {
    dl.classList.add("hidden");
  }

  const notesBox = $("notesBox");
  const notes = $("notes");
  notes.innerHTML = "";
  if (d.notes && d.notes.length) {
    d.notes.forEach((n) => {
      const li = document.createElement("li");
      li.textContent = n;
      notes.appendChild(li);
    });
    notesBox.classList.remove("hidden");
  } else {
    notesBox.classList.add("hidden");
  }
  $("result").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function renderError(msg) {
  $("result").classList.remove("hidden");
  $("banner").className = "banner bad";
  $("banner").textContent = "خطأ";
  $("message").textContent = msg;
  ["detected", "best", "source", "confidence"].forEach((id) => ($(id).textContent = "—"));
  $("reasoning").textContent = "—";
  $("download").classList.add("hidden");
  $("notesBox").classList.add("hidden");
}

init();
