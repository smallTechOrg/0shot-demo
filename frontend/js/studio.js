const form = document.getElementById("create");
const promptEl = document.getElementById("prompt");
const goBtn = document.getElementById("go");
const grid = document.getElementById("variations");
const STYLE_NAMES = { a: "Bold & playful", b: "Minimal & elegant" };

function el(tag, attrs = {}, text) {
  const n = document.createElement(tag);
  Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v));
  if (text !== undefined) n.textContent = text;
  return n;
}

function frame(html) {
  const f = el("iframe", { class: "frame", sandbox: "allow-scripts", title: "animation preview" });
  f.srcdoc = html;
  return f;
}

async function runVariation(card, prompt, style) {
  card.replaceChildren(
    el("h3", {}, STYLE_NAMES[style]),
    el("div", { class: "loader" }, "🎨"),
    el("p", { class: "status" }, "Designing & coding… (usually 20–60s)")
  );
  const t0 = performance.now();
  try {
    const r = await fetch("/api/animations/generate", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt, style }),
    });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || j.error?.message || `HTTP ${r.status}`);
    const v = j.data;
    const secs = ((performance.now() - t0) / 1000).toFixed(0);
    const save = el("button", { class: "btn btn-teal", type: "button" }, "💾 Save to gallery");
    const regen = el("button", { class: "btn", type: "button" }, "🔄 Regenerate");
    const status = el("span", { class: "status" });
    save.onclick = async () => {
      save.disabled = true;
      const s = await fetch("/api/animations", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt, title: v.title, technique: v.technique,
          style: v.style, storyboard: v.storyboard, html: v.html }),
      });
      if (s.ok) { save.textContent = "✅ Saved"; status.innerHTML = '<a href="/gallery">View gallery →</a>'; }
      else { save.disabled = false; status.textContent = "Save failed"; status.classList.add("err"); }
    };
    regen.onclick = () => runVariation(card, prompt, style);
    const actions = el("div", { class: "actions" });
    actions.append(save, regen, status);
    card.replaceChildren(
      el("h3", {}, `${v.title}`),
      frame(v.html),
      el("p", { class: "meta" }, `${STYLE_NAMES[style]} · ${v.technique} · ${secs}s · ${v.tokens.in + v.tokens.out} tokens`),
      el("p", { class: "storyboard" }, `Storyboard: ${v.storyboard}`),
      actions
    );
  } catch (e) {
    const regen = el("button", { class: "btn", type: "button" }, "🔄 Try again");
    regen.onclick = () => runVariation(card, prompt, style);
    card.replaceChildren(el("h3", {}, STYLE_NAMES[style]),
      el("p", { class: "status err" }, `Something went wrong: ${e.message}`), regen);
  }
}

form.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const prompt = promptEl.value.trim();
  if (prompt.length < 3) return;
  goBtn.disabled = true;
  grid.replaceChildren();
  const jobs = ["a", "b"].map((style) => {
    const card = el("article", { class: "card var-card" });
    grid.append(card);
    return runVariation(card, prompt, style);
  });
  await Promise.allSettled(jobs);
  goBtn.disabled = false;
});
