// The screen. It shows what the backend did, step by step. It never calculates an amount or makes a decision itself.
const $ = (q, el = document) => el.querySelector(q), $$ = (q, el = document) => [...el.querySelectorAll(q)];
const h = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const icon = n => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICON[n] || ""}</svg>`;
const CREW = ["triage", "tracer", "scorer", "challenger", "action", "investigator"];
const PLAY = '<svg viewBox="0 0 16 16"><path d="M4 2.500v11l9-5.500z"/></svg>', PAUSE = '<svg viewBox="0 0 16 16"><path d="M4 3h3v10H4zM9 3h3v10H9z"/></svg>';
const PREV = '<svg viewBox="0 0 16 16"><path d="M10.500 3v10l-6-5z"/></svg>', NEXT = '<svg viewBox="0 0 16 16"><path d="M5.500 3v10l6-5z"/></svg>';

const S = {about: {}, queue: [], bank: "demo", pick: null, brain: "recorded", challenger: true, id: null, run: null,
  at: 0, playing: false, pinned: null, tab: "map", page: "case", model: "claude", busy: false, error: "", results: null, answer: null};
let timer = null, poll = null, token = 0;

async function call(path, body) {
  const r = await fetch(path, body ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Something went wrong. Please try again.");
  return d;
}
function money(x, cur = S.run?.currency || (S.bank === "ibm" ? "$" : "₹")) {
  const n = Math.round(x * 100) / 100;
  return cur + n.toLocaleString(cur === "$" ? "en-US" : "en-IN", {maximumFractionDigits: cur === "$" || Number.isInteger(n) ? 0 : 2});
}

/* ---------- what is known at the current step ---------- */
const log = () => S.run?.log || [];
const waiting = () => S.run?.status === "waiting";
const last = () => log().length - 1 + (waiting() ? 1 : 0);          // the extra step is the person's turn
const step = () => log()[S.at];
const finished = () => S.run && S.run.status !== "working" && S.at >= last();
const idOf = who => who.toLowerCase();
function active() {
  if (!S.run) return null;
  if (S.run.status === "working" && S.at >= last()) {
    const l = log().at(-1);
    return l ? (l.who === "Supervisor" ? l.to : "supervisor") : "supervisor";
  }
  return step() ? idOf(step().who) : waiting() ? "investigator" : null;
}
function known() {
  const k = {opened: new Set(), scores: {}, verdict: {}, holds: null}, v = S.run;
  for (const l of log().slice(0, S.at + 1)) {
    if (l.opened) k.opened = new Set(l.opened);
    if (l.scores) k.scores = Object.fromEntries(l.scores.map(s => [s.code, s]));
    if (l.verdict) k.verdict[l.code] = l;
    if (l.holds) k.holds = Object.fromEntries(l.holds.map(x => [x.code, x.amount]));
  }
  if (v.decision && S.at >= log().length - 1) k.holds = Object.fromEntries(v.decision.holds.map(x => [x.code, x.amount]));
  k.frame = v.frames?.[k.opened.size] || {links: {}, left: {}};
  return k;
}
const account = x => S.run.accounts.find(a => a.account === x || a.code === x && !a.cash);

/* ---------- who decided a step ---------- */
function by(l) {
  const t = l.by;
  if (t === "Claude") return ["claude", "claude", "Decided by Claude"];
  if (t === "a person") return ["investigator", "person", "Decided by a person"];
  if (t === "code") return l.scores && S.run.bank === "ibm" ? ["lightgbm", "", "LightGBM model"] : l.scores ? ["points", "", "Point rules"] : ["formula", "", "Calculated by code"];
  if (t === "only one possible step" || t === "only one branch") return ["rule", "", "Only one choice"];
  if (t === "rule") return ["rule", "", "Written rule"];
  return ["rule", "", t.includes("failed the check") ? "Claude failed a check, so a rule decided" : "No answer from Claude, so a rule decided"];
}
const byChip = l => { const [i, c, t] = by(l); return `<span class="chip ${c}">${icon(i)}${h(t)}</span>`; };

/* ---------- which models power an agent in this run ---------- */
function power(id) {
  const ai = (S.run ? S.run.brain : S.brain) !== "rules" ? "claude" : "rule", ibm = (S.run?.bank || S.bank) === "ibm";
  return {supervisor: ["langgraph", ai], triage: ["formula"], tracer: [ai, "money", ...(ibm ? ["duckdb"] : [])], scorer: ibm ? ["lightgbm", "shap", "duckdb"] : ["points"],
    challenger: [ai], action: [ai, "money", "networkx"], investigator: ["langgraph"]}[id];
}
const chip = m => `<span class="chip ${m}">${icon(m)}${m === "formula" ? "Formula" : MODELS[m].name}</span>`;

/* ---------- left: complaints ---------- */
function desk() {
  $("#banks").innerHTML = S.about.ibm ? seg("bank", {demo: "Demo bank", ibm: "IBM data"}, S.bank) : "";
  $("#queue").innerHTML = S.queue.map(c => `<button class="case ${c.id === S.pick ? "on" : ""}" data-case="${h(c.id)}"><b>${h(c.title)}</b>
    <span>${money(c.loss, S.bank === "ibm" ? "$" : "₹")} lost, ${c.urgency.hours.toFixed(1)} hours ago</span><span class="story">${h(c.story)}</span></button>`).join("");
  const brains = {...(S.bank === "demo" && S.about.recorded ? {recorded: S.about.live ? "Recorded" : "Claude"} : {}), ...(S.about.live ? {live: "Live"} : {}), rules: S.about.live ? "Rules" : "Rules only"};
  if (!brains[S.brain]) S.brain = "rules";
  const day = S.about.recorded && new Date(S.about.recorded + "T00:00").toLocaleDateString("en-IN", {day: "numeric", month: "long", year: "numeric"});
  const hint = {recorded: `Real answers from Claude Opus 5.6, saved on ${day} and replayed. Code checks them again each time.`, live: "Asks Claude Opus 5.6 now. Usually takes under a minute and needs internet.", rules: "No AI. Each agent follows its written rule."}[S.brain];
  $("#options").innerHTML = `<p class="label">How the agents think</p>${seg("brain", brains, S.brain)}<p class="hint">${hint}</p>
    <button class="switch" role="switch" aria-checked="${S.challenger}" id="chal">Challenger agent<i></i></button>
    <p class="hint">${S.challenger ? "Every suspicious account gets a defence." : "Off: see who would be held without a defence."}</p>`;
  $("#go").disabled = S.busy || !S.pick;
  $("#go").textContent = S.busy ? "Working…" : "Investigate";
}
const seg = (name, o, on) => `<div class="seg">${Object.entries(o).map(([k, t]) => `<button data-seg="${name}" data-v="${k}" class="${k === on ? "on" : ""}" aria-pressed="${k === on}">${t}</button>`).join("")}</div>`;

async function addForm() {
  if (!S.about.add || S.bank !== "demo") { $("#add").innerHTML = ""; return; }
  if ($("#add details")) return;
  const pays = await call("/payments");
  $("#add").innerHTML = `<details><summary>Report a different payment</summary><div class="pays">${pays.map(p => `<label><input type="checkbox" value="${h(p.id)}">${h(p.id)}: ${money(p.amount, "₹")} at ${h(p.time.slice(11, 16))}</label>`).join("")}</div>
    <button class="plain" id="addcase">Add complaint</button></details>`;
}

/* ---------- centre: the team ---------- */
function board() {
  const on = active(), used = new Set(log().slice(0, S.at + 1).map(l => idOf(l.who))), off = S.run ? !S.run.challenger : !S.challenger;
  const seen = S.pinned?.type === "agent" ? S.pinned.id : null;
  const card = id => {
    const t = TEAM[id], n = log().slice(0, S.at + 1).filter(l => idOf(l.who) === id).length, human = id === "investigator", gone = id === "challenger" && off;
    const chips = human ? `<span class="chip person">${icon("investigator")}Human</span>` : (id === "supervisor" ? power(id) : power(id).slice(0, 1)).map(chip).join("");
    const text = `<b>${t.name}</b><small>${gone ? "Switched off in this run" : t.role}</small>`;
    return `<button class="agent ${id === on ? "on" : ""} ${used.has(id) ? "done" : ""} ${id === seen ? "seen" : ""} ${human ? "human" : ""} ${gone ? "off" : ""}" data-agent="${id}" title="${n ? n + (n > 1 ? " steps so far" : " step so far") : "Click to inspect"}">
      <span class="face">${icon(id)}</span>${id === "supervisor" ? `<span>${text}</span>` : text}<span class="chips">${chips}</span></button>`;
  };
  $("#lead").innerHTML = card("supervisor");
  $("#crew").innerHTML = CREW.map(card).join("");
  wires(on);
}
function wires(on) {
  const b = $("#board").getBoundingClientRect(), box = id => { const r = $(`[data-agent=${id}]`).getBoundingClientRect(); return {x: r.left - b.left + r.width / 2, t: r.top - b.top, b: r.bottom - b.top, l: r.left - b.left, r: r.right - b.left, m: (r.top + r.bottom) / 2 - b.top}; };
  const s = box("supervisor"), prev = log()[S.at - 1], from = on && (on === "supervisor" ? prev && idOf(prev.who) : on);
  let out = "", hot = "";
  for (const id of CREW.slice(0, 5)) {
    const c = box(id), y = (s.b + c.t) / 2, d = `M${s.x} ${s.b}V${y}H${c.x}V${c.t}`;
    out += `<path d="${d}"/>`;
    if (id === from && !(on === "investigator")) hot = `<path class="on" d="${d}"/><circle r="5"><animateMotion dur=".7s" fill="freeze" path="${on === "supervisor" ? `M${c.x} ${c.t}V${y}H${s.x}V${s.b}` : d}"/></circle>`;
  }
  const a = box("action"), i = box("investigator"), d = `M${a.r} ${a.m}H${i.l}`, back = `M${i.x} ${i.t}V${s.m}H${s.r}`;
  out += `<path d="${d}"/><path class="back" d="${back}"/>`;
  if (on === "investigator") hot = `<path class="on" d="${d}"/>`;
  $("#wires").innerHTML = out + hot;
}

/* ---------- centre: what is happening now ---------- */
function now() {
  const el = $("#now");
  if (!S.run) {
    const c = S.queue.find(c => c.id === S.pick);
    el.innerHTML = `<div class="said"><p><b>Ready.</b> ${c ? `The team will look into “${h(c.title)}”.` : "Choose a complaint."}</p><p class="why">Press Investigate to watch the agents work, or click any agent to see what it does and which model it uses.</p></div>`;
    return;
  }
  const l = step(), n = log().length, think = S.run.status === "working" && S.at >= last();
  let said;
  if (S.run.status === "failed") said = `<p><b>The investigation stopped.</b></p><p class="why">${h(S.run.error)}</p>`;
  else if (think) said = `<p><b>${TEAM[active()].name}</b> is thinking…</p><p class="why">${l ? h(l.did + ". " + l.why) : "Starting the case."}</p>`;
  else if (l) said = `<p><b>${h(l.who)}:</b> ${h(l.did)}</p>${byChip(l)}<p class="why">${h(l.why)}</p>`;
  else said = `<p><b>The agents have stopped.</b> ${S.run.holds.length ? `They propose holding ${money(S.run.holds.reduce((a, x) => a + x.amount, 0))}.` : "They propose no hold."}</p><span class="chip person">${icon("investigator")}Waiting for a person</span><p class="why">Nothing is held until a person decides. Use the decision panel.</p>`;
  const kind = x => x.by === "Claude" ? "c" : "";
  el.innerHTML = `<div class="said">${said}</div><div class="bar">
    <button class="ctl" id="prev" aria-label="Previous step" ${S.at <= 0 ? "disabled" : ""}>${PREV}</button>
    <button class="ctl main" id="play" aria-label="${S.playing ? "Pause" : "Play"}">${S.playing ? PAUSE : PLAY}</button>
    <button class="ctl" id="next" aria-label="Next step" ${S.at >= last() ? "disabled" : ""}>${NEXT}</button>
    <div class="ticks">${log().map((x, i) => `<button data-at="${i}" class="${i < S.at ? "past" : i === S.at ? "at" : ""} ${kind(x)}" aria-label="Step ${i + 1}: ${h(x.who)}" title="${h(x.who)}: ${h(x.did)}"></button>`).join("")}${waiting() ? `<button data-at="${n}" class="${S.at === n ? "at" : ""}" aria-label="Your decision" title="Your decision"></button>` : ""}</div>
    <button class="plain" id="end" ${S.at >= last() ? "disabled" : ""}>Show result</button></div>
    <p class="key"><span><i style="background:#d99477"></i>Claude decided</span><span><i style="background:#8ea6cb"></i>Code or a person</span>
    <span>${S.run.brain === "live" ? "Live run." : `The work took ${S.run.seconds < 1 ? "under a second" : S.run.seconds.toFixed(1) + " seconds"}. It is shown slowly so you can follow it.`}</span></p>`;
}

/* ---------- centre: money trail, report, accounts ---------- */
function below() {
  const ready = S.run && known().holds !== null && S.run.report;
  if (!ready && S.tab === "report") S.tab = "map";
  $("#tabs").innerHTML = [["map", "Money trail"], ["accounts", "Accounts"], ["report", "Evidence report"]].map(([k, t]) => `<button data-tab="${k}" class="${S.tab === k ? "on" : ""}" ${k !== "map" && !S.run || k === "report" && !ready ? "disabled" : ""}>${t}</button>`).join("");
  const el = $("#below");
  if (!S.run) {
    const c = S.queue.find(c => c.id === S.pick);
    el.innerHTML = c ? `<div class="empty"><strong>${money(c.loss, S.bank === "ibm" ? "$" : "₹")}</strong>${h(c.story)}<br>The money trail grows here as the Tracer follows it.</div>` : "";
    return;
  }
  const old = $(".map", el), x = old?.scrollLeft, y = old?.scrollTop, same = el.dataset.run === S.id;
  el.innerHTML = S.tab === "map" ? map() : S.tab === "report" ? report() : accounts();
  const m = $(".map", el);
  if (m) { m.scrollLeft = same && old ? x : 0; m.scrollTop = same && old ? y : m.dataset.y - 150; el.dataset.run = S.id; }      // a big map opens at the victims and stays where you scrolled it
}

let drawn = new Set();
function map() {
  const v = S.run, k = known(), links = v.links.filter(l => l.id in k.frame.links);
  if (!links.length) return `<div class="empty">The complaint is being read.</div>`;
  // victims on the left, then one column for each step away from them
  const many = v.victims.length > 3, nodes = {}, edges = [], cols = [];
  const put = (id, col, o) => { if (!nodes[id]) { nodes[id] = {id, col, ...o}; (cols[col] ||= []).push(nodes[id]); } return nodes[id]; };
  const full = {};                                         // places come from the finished trail, so boxes never jump
  for (const a of v.accounts) full[a.account] = a;
  for (const l of v.links) {
    const vi = v.victims.indexOf(l.id), src = vi < 0 ? l.src : many ? "V-" + l.dst : "V" + vi;
    if (vi >= 0) { const n = put(src, 0, {victim: true, n: 0, sum: 0, label: many ? "" : "Victim" + (v.victims.length > 1 ? " " + (vi + 1) : "")}); n.n++; n.sum += l.stolen; }
    put(l.dst, full[l.dst].hop, {a: full[l.dst]});
    const old = edges.find(e => e.src === src && e.dst === l.dst && vi >= 0 && many);
    if (old) { old.sum += k.frame.links[l.id] || 0; continue; }
    edges.push({src, dst: l.dst, id: l.id, sum: k.frame.links[l.id] || 0, on: l.id in k.frame.links});
  }
  const fan = {}; for (const e of edges) fan[e.src] = (fan[e.src] || 0) + 1;
  const wide = Math.max(...Object.values(fan)) > 4;             // many arrows from one account: write each amount at the arrow's end
  const W = 146, H = 60, GX = wide ? 150 : 82, GY = 26, tall = Math.max(...cols.map(c => c?.length || 0));
  cols.forEach((c, x) => {
    if (x) { c.forEach(n => { const p = edges.filter(e => e.dst === n.id).map(e => nodes[e.src].y).filter(y => y !== undefined); n.want = p.length ? p.reduce((a, b) => a + b, 0) / p.length : 0; }); c.sort((a, b) => a.want - b.want); }
    c.forEach((n, i) => { n.x = x * (W + GX) + 2; n.y = (tall - c.length) * (H + GY) / 2 + i * (H + GY) + 12; });
  });
  const width = cols.length * (W + GX) - GX + 12, height = tall * (H + GY) - GY + (edges.some(e => nodes[e.src].col >= nodes[e.dst].col) ? 50 : 18);
  const live = new Set(edges.filter(e => e.on).flatMap(e => [e.src, e.dst])), cls = id => drawn.has(S.id + id) ? "" : (drawn.add(S.id + id), "new");
  let amounts = "";
  const wire = edges.filter(e => e.on).map(e => {
    const a = nodes[e.src], b = nodes[e.dst], y1 = a.y + H / 2, y2 = b.y + H / 2; let d, tx, ty;
    if (b.col > a.col) { const x1 = a.x + W, x2 = b.x - 5, m = x1 + (b.x - x1) / 2; d = `M${x1} ${y1}C${m} ${y1} ${m} ${y2} ${x2} ${y2}`; tx = fan[e.src] > 4 ? b.x - 38 : m; ty = fan[e.src] > 4 ? y2 - 7 : (y1 + y2) / 2 + (Math.abs(y1 - y2) < 12 ? -8 : 5); }
    else { const x1 = a.x + W / 2, x2 = b.x + W / 2, y = height - 12; d = `M${x1} ${a.y + H}C${x1} ${y} ${x2} ${y} ${x2} ${b.y + H + 5}`; tx = (x1 + x2) / 2; ty = y - 8; }
    amounts += `<text x="${tx}" y="${ty}" text-anchor="middle" style="paint-order:stroke;stroke:#fff;stroke-width:5;pointer-events:none">${h(money(e.sum))}</text>`;
    return `<g class="e ${cls(e.id)}" ${String(e.src).startsWith("V-") ? "" : `data-pay="${h(e.id)}"`}><path d="${d}" marker-end="url(#arr)"/><path d="${d}" style="stroke:transparent;stroke-width:14"/></g>`;
  }).join("");
  const boxes = Object.values(nodes).filter(n => live.has(n.id)).map(n => {
    let fill = "#fff", line = "#9aa3b0", dash = "", one, two, ink = "", a = n.a, badge = "";
    if (n.victim) { fill = line = "#17335f"; ink = 'style="fill:#fff"'; one = n.label || `${n.n} reported payment${n.n > 1 ? "s" : ""}`; two = "Lost " + money(n.sum); }
    else if (a.cash) { fill = "#eceef1"; one = "Cash withdrawn"; two = a.code; }
    else {
      const left = k.frame.left[a.account] ?? 0, s = k.scores[a.code], vd = k.verdict[a.code]?.verdict, held = k.holds?.[a.code];
      one = `Account ${a.code}`;
      if (s) badge = `<g><title>Suspicion score ${Math.floor(s.score)} of 100</title><rect x="${n.x + W - 30}" y="${n.y - 9}" width="38" height="20" rx="10" style="fill:${s.score >= S.about.hold_score ? "#15181d" : "#747c88"};stroke:#fff"/><text x="${n.x + W - 11}" y="${n.y + 5.500}" text-anchor="middle" style="fill:#fff;font-size:12px;font-weight:700">${Math.floor(s.score)}</text></g>`;
      two = money(left) + " here";
      if (!k.opened.has(a.account)) { dash = 'stroke-dasharray="4 3"'; two = money(left) + ", not opened"; }
      else if (left <= 0.5) { fill = "#eceef1"; two = "Emptied"; }
      if (held) { fill = "#fcebe9"; line = "#b3261e"; two = (v.decision ? "Hold " : "Propose hold ") + money(held); }
      else if (vd === "cleared") { fill = "#e6f4ea"; line = "#1f7038"; two = "Defended, no hold"; }
      else if (vd === "need_history" && !k.holds) { line = "#17335f"; two = "Needs more evidence"; }
    }
    const seen = a && S.pinned?.type === "account" && S.pinned.id === a.account;
    return `<g class="n ${cls(n.id)} ${seen ? "seen" : ""}" ${a && !a.cash ? `data-acc="${h(a.account)}" tabindex="0" role="button" aria-label="Account ${h(a.code)}"` : 'style="cursor:default"'}><rect x="${n.x}" y="${n.y}" width="${W}" height="${H}" rx="9" fill="${fill}" stroke="${line}" ${dash}/>
      <text class="b" x="${n.x + W / 2}" y="${n.y + 26}" text-anchor="middle" ${ink}>${h(one)}</text><text class="s" x="${n.x + W / 2}" y="${n.y + 45}" text-anchor="middle" ${ink}>${h(two)}</text>${badge}</g>`;
  }).join("");
  return `<div class="map" data-y="${Math.min(...cols[0].map(n => n.y))}"><svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" ${width < 1100 ? 'style="max-width:100%;height:auto"' : ""} role="img" aria-label="Where the money went"><defs><marker id="arr" viewBox="0 0 8 8" refX="5" refY="4" markerWidth="5.500" markerHeight="5.500" orient="auto"><path d="M0 0 8 4 0 8z" style="fill:#8c96a5;stroke:none"/></marker></defs>${wire}${amounts}${boxes}</svg></div>
    <p class="key"><span>Click an account or payment to inspect it.</span><span><i style="background:#15181d"></i>Suspicion score</span><span><i style="background:#b3261e"></i>Proposed hold</span><span><i style="background:#1f7038"></i>Defended</span><span><i style="background:#c9ced6"></i>Emptied or cash</span></p>`;
}
const ids = (list, max = 9) => `<div class="ids">${[...new Set(list)].slice(0, max).map(i => `<button data-ev="${h(i)}">${h(i)}</button>`).join("")}${new Set(list).size > max ? `<span class="soft">and ${new Set(list).size - max} more</span>` : ""}</div>`;
function report() {
  const r = S.run.report;
  return `<p class="big">${h(r.summary)}</p><p class="soft">${r.by === "Claude" ? "Written by Claude from facts our code calculated." : "Written by rules from facts our code calculated."} Each claim lists its evidence. Click one to open it.</p>
    ${r.claims.map(c => `<div class="claim"><p>${h(c.text)}</p>${ids(c.evidence)}</div>`).join("")}${r.removed.map(c => `<div class="error">Removed by the claim checker: ${h(c.text)} ${h(c.why)}</div>`).join("")}`;
}
function accounts() {
  const k = known(), v = S.run;
  return `<div class="scroll"><table><thead><tr><th>Account</th><th>Holder</th><th class="num">Traced in</th><th class="num">Still there</th><th class="num">Score</th><th>Result</th></tr></thead><tbody>${v.accounts.filter(a => !a.cash && a.account in k.frame.left).map(a => {
    const s = k.scores[a.code], vd = k.verdict[a.code]?.verdict, held = k.holds?.[a.code], left = k.frame.left[a.account];
    return `<tr data-acc="${h(a.account)}" tabindex="0"><td><b>${h(a.code)}</b></td><td>${h(a.name || "Not published")}</td><td class="num">${money(a.received)}</td><td class="num">${money(left)}</td><td class="num">${s ? Math.floor(s.score) : ""}</td>
      <td>${held ? "Hold " + money(held) : vd === "cleared" ? "Defended" : !k.opened.has(a.account) ? "Not opened yet" : left <= 0.5 ? "Emptied" : k.holds ? "No hold" : ""}</td></tr>`; }).join("")}</tbody></table></div>`;
}

/* ---------- right: the inspector ---------- */
const head = (ic, title, sub, c = "") => `<div class="who"><span class="face ${c}">${icon(ic)}</span><div><h2>${h(title)}</h2><p>${h(sub)}</p></div></div>`;
const limit = t => `<h3>Limit set by code</h3><div class="limit">${icon("challenger")}<p>${h(t)}</p></div>`;
const powered = list => `<h3>Powered by</h3>${list.map(m => `<button class="power" data-model="${m}"><span class="ic ${m}">${icon(m)}</span><span><b>${MODELS[m].name}</b><span>${MODELS[m].line}</span></span></button>`).join("")}`;
function inspect() {
  const el = $("#inspector"), p = S.pinned, top = el.scrollTop, same = el.dataset.key;
  let id = p?.type === "agent" ? p.id : active();
  if (p?.type === "account") el.innerHTML = accountView(p.id);
  else if (p?.type === "evidence") el.innerHTML = p.html;
  else if (!id) el.innerHTML = intro();
  else el.innerHTML = agentView(id);
  el.dataset.key = JSON.stringify([p?.type, p?.id || id, S.id, p ? 0 : S.at]);
  el.scrollTop = same === el.dataset.key ? top : 0;
  if (p && same !== el.dataset.key && innerWidth <= 1060) el.scrollIntoView({behavior: "smooth"});      // on a phone the inspector is below
}
function intro() {
  return `<h2>How the team works</h2><div class="three">
    <div><span class="ic claude">${icon("claude")}</span><p><b>Claude chooses, argues and writes</b><span>It picks where to look, defends the account holders and writes the report.</span></p></div>
    <div><span class="ic">${icon("formula")}</span><p><b>Code calculates</b><span>Every amount and score comes from code, and code checks what Claude says.</span></p></div>
    <div><span class="ic">${icon("investigator")}</span><p><b>A person decides</b><span>The agents only propose. Nothing is held until an investigator approves.</span></p></div></div>
    <h3>Inspect an agent</h3>${["supervisor", ...CREW].map(id => `<button class="power" data-agent="${id}"><span class="ic">${icon(id)}</span><span><b>${TEAM[id].name}</b><span>${TEAM[id].role}</span></span></button>`).join("")}`;
}
function agentView(id) {
  const t = TEAM[id], mine = log().map((l, i) => [l, i]).filter(([l, i]) => idOf(l.who) === id && i <= S.at);
  const here = step() && idOf(step().who) === id ? [step(), S.at] : mine.at(-1);
  let body = "";
  if (id === "investigator" && S.run && finished() && S.run.status !== "failed") body = decision();
  else if (here) body = `<h3>${here[1] === S.at ? "This step" : "Its latest step"}</h3><div class="step"><p class="did">${h(here[0].did)}</p><p class="why">${h(here[0].why)}</p>${byChip(here[0])}${detail(here[0])}${prompt(here[0])}</div>`;
  else if (S.run) body = `<h3>In this case</h3><p class="soft">${id === "challenger" && !S.run.challenger ? "Switched off. Nobody argued for the account holders." : active() === id ? "Working now." : "Not called yet."}</p>`;
  const hist = mine.length > 1 ? `<h3>All its steps so far</h3><div class="hist">${mine.map(([l, i]) => `<button data-at="${i}" data-keep="${id}" class="${i === here?.[1] ? "at" : ""}"><span>${i + 1}</span>${h(l.did)}</button>`).join("")}</div>` : "";
  return head(id, t.name, t.role) + `<p class="does">${h(t.does)}</p>` + body + powered(power(id)) + limit(t.limit) + hist;
}
function scoreBar(s) {
  const a = account(s.code), n = Math.floor(s.score);
  return `<div class="score"><div class="row" style="padding:0"><button class="link" data-acc="${h(a?.account)}">Account ${h(s.code)}</button><b>${n}</b></div><div class="track"><i style="width:${n}%"></i><u title="70: the limit for a hold"></u></div><ul>${s.why.map(w => `<li>${h(w)}</li>`).join("")}</ul></div>`;
}
function detail(l) {
  if (l.options) return `<h3>Allowed next steps</h3>${l.options.map(o => `<div class="opt ${o === l.to ? "on" : ""}">${icon(o)}${TEAM[o].name}<span>${o === l.to ? "Chosen" : ""}</span></div>`).join("")}`;
  if (l.points !== undefined) return `<p class="sum" style="margin-top:8px">${money(l.loss)} halved ${(l.hours / 6).toFixed(2)} times<br><b>${Math.round(l.points).toLocaleString(S.run.currency === "$" ? "en-US" : "en-IN")}</b> urgency points</p>`;
  if (l.choices) return `<h3>Accounts it could open</h3>${l.choices.map(c => `<div class="opt ${l.picked.includes(c.code) ? "on" : ""}">Account ${h(c.code)}<span>${money(c.stolen)} stolen money${l.picked.includes(c.code) ? ", opened" : ""}</span></div>`).join("")}`;
  if (l.past) return l.past.map(p => `<h3>Account ${h(p.code)} before the stolen money</h3><div class="row"><span>Earlier payments in</span><b>${p.payments}</b></div><div class="row"><span>Different payers</span><b>${p.payers}</b></div><div class="row"><span>Sent on within an hour</span><b>${p.quick.length} time${p.quick.length === 1 ? "" : "s"}</b></div>${p.quick.length ? ids(p.quick.flat()) : ""}`).join("");
  if (l.scores) return `<p class="hint" style="margin-top:10px">The black line marks 70, the limit for a hold.</p>${l.scores.map(scoreBar).join("")}`;
  if (l.verdict) return `<h3>Facts for innocence</h3>${facts(l.good, "None found.")}<h3>Facts against</h3>${facts(l.bad, "None found yet.")}
    <div class="verdict ${l.verdict}">${icon("challenger")}${{cleared: "Defended: no hold", not_cleared: "No good defence", need_history: "Sent back for more evidence"}[l.verdict]}</div>`;
  if (l.holds) return `<h3>Proposed holds</h3>${l.holds.map(x => `<div class="opt">Account ${h(x.code)}<span>${money(x.amount)}</span></div>`).join("") || '<p class="soft">None.</p>'}
    <div class="row" style="margin-top:8px"><span>Claims kept</span><b>${l.kept}</b></div><div class="row"><span>Claims removed by the checker</span><b>${l.removed}</b></div><button class="link" data-tab="report">Open the evidence report</button>`;
  return "";
}
const facts = (list, none) => list.length ? `<ul class="facts">${list.map(f => `<li>${h(f.fact)}${ids([f.id, f.also].filter(Boolean))}</li>`).join("")}</ul>` : `<p class="soft">${none}</p>`;
const prompt = l => l.asked ? `<details><summary>What Claude saw and answered</summary><p>Claude gets codes only, never a name or account number.</p><h3>Question</h3><p>${h(l.asked.role)}</p><h3>Facts</h3><pre>${h(JSON.stringify(l.asked.facts, null, 1))}</pre><h3>Answer</h3><pre>${h(JSON.stringify(l.asked.answer, null, 1))}</pre></details>` : "";

function accountView(id) {
  const a = account(id), k = known(), v = S.run, s = k.scores[a.code], vd = k.verdict[a.code], held = k.holds?.[a.code], left = k.frame.left[a.account] ?? 0;
  const pays = v.links.filter(l => l.id in k.frame.links && (l.src === id || l.dst === id));
  return head("investigator", `Account ${a.code}`, a.name || "Holder not published", held ? "red" : vd?.verdict === "cleared" ? "green" : "grey") +
    `${held ? `<div class="verdict not_cleared">${v.decision ? "Hold" : "Proposed hold"}: ${money(held)}</div>` : vd ? `<div class="verdict ${vd.verdict}">${{cleared: "Defended: no hold", not_cleared: "No good defence", need_history: "Needs more evidence"}[vd.verdict]}</div>` : ""}
    <h3>Money</h3><div class="row"><span>Stolen money traced in</span><b>${money(Object.entries(k.frame.links).reduce((t, [i, x]) => t + (v.links.find(l => l.id === i).dst === id ? x : 0), 0))}</b></div><div class="row"><span>Stolen money still there</span><b>${money(left)}</b></div>
    ${a.balance !== null ? `<div class="row"><span>Whole balance</span><b>${money(a.balance)}</b></div>` : ""}${held && a.balance !== null ? `<div class="row"><span>Stays usable</span><b>${money(Math.max(0, a.balance - held))}</b></div>` : ""}
    ${s ? `<h3>Suspicion score</h3>${scoreBar(s).replace(/<button class="link"[^>]*>(.*?)<\/button>/, "<span>70 is the limit for a hold</span>")}` : ""}
    ${vd ? `<h3>What the Challenger said</h3><p>${h(vd.why)}</p><p style="margin-top:8px">${byChip(vd)}</p>${vd.cited.length ? `<div style="margin-top:8px">${ids(vd.cited)}</div>` : ""}` : ""}
    <h3>Payments on the trail</h3>${pays.map(l => `<div class="row"><button class="link" data-ev="${h(l.id)}">${h(l.id)}</button><span>${l.dst === id ? "In" : "Out"}: ${money(k.frame.links[l.id])} at ${h(String(l.time).slice(11, 16))}</span></div>`).join("")}
    ${a.name ? `<p class="hint" style="margin-top:16px">You see the name because you are the investigator. Claude sees only the letter ${h(a.code)}.</p>` : ""}`;
}
async function evidence(id) {
  try {
    const d = await call(`/runs/${S.id}/evidence/${encodeURIComponent(id)}`), kind = d.kind; delete d.kind;
    const back = S.pinned?.type === "evidence" ? S.pinned.back : S.pinned;
    S.pinned = {type: "evidence", id, back, html: head(kind === "Payment" ? "money" : kind === "Document" ? "action" : "investigator", `${kind} ${id}`, "Evidence in this case", "grey") +
      `<div style="margin-top:16px">${Object.entries(d).map(([k, v]) => `<div style="padding:9px 0;border-top:1px solid var(--line)"><div class="hint">${h(k)}</div>${h(v)}</div>`).join("")}</div><button class="plain" id="back" style="margin-top:16px">Back</button>`};
    pause(); draw();
  } catch (e) { fail(e); }
}

function decision() {
  const v = S.run, d = v.decision;
  if (d) {
    const total = d.holds.reduce((a, x) => a + x.amount, 0);
    return `<h3>Decision</h3><div class="step"><p class="did">${{approve: v.holds.length ? "Hold approved" : "Agreed: no hold", edit: "Hold edited and approved", reject: "Hold rejected"}[d.action]}</p>
      <p class="why">${total ? `Amount for the bank to hold: ${money(total)}.` : "No money is held."}${d.note ? ` Note: ${h(d.note)}` : ""}</p><span class="chip person">${icon("investigator")}Decided by a person</span></div>
      ${v.bank === "ibm" ? S.answer ? `<h3>The real answer</h3><p>The pattern was ${h(S.answer.kind.toLowerCase())}. The Tracer found ${S.answer.found} of ${S.answer.links} hidden links. Accounts that took part in laundering: ${h(S.answer.accounts.filter(a => a.laundering).map(a => a.code).join(", ") || "none")}.</p>` : '<button class="plain" id="answer" style="margin-top:12px">Show the real answer</button>' : ""}
      <div class="decide"><button class="plain" id="again">Start a new case</button></div>`;
  }
  return `<h3>Your decision</h3>${v.holds.map(x => `<label class="field">Hold on account ${h(x.code)}, ${h(account(x.account).name || "holder not published")}<input type="number" inputmode="decimal" min="0" max="${x.amount}" step="any" value="${x.amount}" id="hold-${h(x.code)}" data-hold="${h(x.account)}"></label><p class="hint">At most ${S.run.currency}${x.amount.toLocaleString(S.run.currency === "$" ? "en-US" : "en-IN")}, the stolen money still there.</p>`).join("") || "<p>The agents found no fair reason to hold any account.</p>"}
    <label class="field">Note for the record (optional)<input type="text" id="note" maxlength="300"></label>
    <div class="decide"><button class="go" id="approve">${v.holds.length ? "Approve hold" : "Agree: no hold"}</button>${v.holds.length ? '<button class="plain" id="reject">Reject hold</button>' : ""}</div>
    <details style="margin-top:10px"><summary>Ask for more evidence</summary><label class="field" style="margin-top:2px">Account<select id="which">${v.accounts.filter(a => !a.cash).map(a => `<option value="${h(a.account)}">${h(a.code)} ${h(a.name)}</option>`).join("")}</select></label><div class="decide"><button class="plain" id="more">Send back to the Tracer</button></div></details>${S.error ? `<div class="error">${h(S.error)}</div>` : ""}`;
}

/* ---------- pages: models and results ---------- */
async function pages() {
  S.results ||= await call("/results");
  const m = S.results.model, r = S.results.cases, x = MODELS[S.model], item = k => `<button class="power ${k === S.model ? "on" : ""}" data-model="${k}"><span class="ic ${k}">${icon(k)}</span><span><b>${MODELS[k].name}</b><span>${MODELS[k].line}</span></span></button>`;
  const nums = {lightgbm: [[m.trees, "decision trees"], [m.train_accounts.toLocaleString("en-IN"), "account records to learn from, 1 to 6 September"], [m.test_accounts.toLocaleString("en-IN"), "other records to test on, 7 to 10 September"], [`${m.pr_auc_model.toFixed(2)} vs ${m.pr_auc_rules.toFixed(2)}`, "ranking quality (PR-AUC), model vs simple rules. 1.00 is perfect"]],
    claude: [[4, "agents use it"], [0, "amounts calculated by it"], [0, "names it can see"]]}[S.model];
  const feats = S.model === "lightgbm" ? `<h2>What it looks at most</h2><p class="soft" style="margin-bottom:10px">Share of the model's total learning that came from each fact. The top six of 23.</p><div class="hb">${m.top_features.map(([n, g]) => `<span>${FEATURE[n] || n}</span><span class="b us" title="${(g * 100).toFixed(1)}%"><i style="width:${g / m.top_features[0][1] * 75}%"></i>${(g * 100).toFixed(0)}%</span>`).join("")}</div>` : "";
  $("#models").innerHTML = `<div class="list"><h2>Models</h2>${["claude", "lightgbm", "shap"].map(item).join("")}<h2>Rules and arithmetic</h2>${["money", "points", "formula", "rule"].map(item).join("")}<h2>Tools</h2>${["langgraph", "networkx", "duckdb"].map(item).join("")}</div>
    <div class="one">${head(S.model, x.name, `${x.kind}. ${x.by}.`, S.model === "claude" ? "claude" : "")}<p class="lead">${x.what}</p>${nums ? `<div class="nums">${nums.map(([a, b]) => `<div><b>${a}</b><span>${b}</span></div>`).join("")}</div>` : ""}
    ${x.list ? `<h2>The points</h2><ul>${x.list.map(t => `<li>${t}</li>`).join("")}</ul>` : ""}<h2>Where it works</h2>${x.jobs.map(([a, t]) => `<button class="power" data-agent="${a}"><span class="ic">${icon(a)}</span><span><b>${TEAM[a].name}</b><span>${t}</span></span></button>`).join("")}${feats}
    ${x.never.length ? `<h2>Limits</h2><ul>${x.never.map(t => `<li>${t}</li>`).join("")}</ul>` : ""}${x.fall ? `<h2>If it goes wrong</h2><p>${x.fall}</p>` : ""}</div>`;
  const arms = [["Hold everyone the money reached", "hold_everyone"], ["Score of 70 or more", "without_challenger"], ["Score and Challenger", "with_challenger"]];
  const bars = key => `<div class="hb">${arms.map(([n, k]) => `<span>${n}</span><span class="b ${k === "with_challenger" ? "us" : ""}" title="${n}: ${r[k][key]}"><i style="width:${r[k][key] / 212 * 80}%"></i>${r[k][key]}</span>`).join("")}</div>`;
  const ok = (t, good) => `<span class="${good ? "hit" : "miss"}">${good ? "Met" : "Missed"}</span>`;
  $("#results").innerHTML = `<div><h1>The Challenger cut innocent holds from ${r.without_challenger.innocent_held} to ${r.with_challenger.innocent_held}</h1>
    <p class="lead">Measured on ${r.cases} laundering cases from 7 to 10 September 2022 in IBM's synthetic data, using the written rules. The model learned only from 1 to 6 September. These are not real bank accounts.</p>
    <div class="duo"><div><h2>Innocent accounts held</h2><p class="soft">Fewer is better</p>${bars("innocent_held")}</div><div><h2>Laundering accounts held</h2><p class="soft">More is better</p>${bars("guilty_held")}</div></div>
    <h2>Our targets</h2><div class="scroll"><table><thead><tr><th>Measure</th><th>Target</th><th>Result</th><th></th></tr></thead><tbody>
    <tr><td>Hidden laundering links found</td><td>80%</td><td>${Math.round(r.link_recall * 100)}% (${r.links_found} of ${r.links})</td><td>${ok("", r.link_recall >= .8)}</td></tr>
    <tr><td>Ranking suspicious accounts (PR-AUC)</td><td>Better than rules (${m.pr_auc_rules.toFixed(2)})</td><td>${m.pr_auc_model.toFixed(2)}</td><td>${ok("", m.pr_auc_model > m.pr_auc_rules)}</td></tr>
    <tr><td>Holds above the traced amount</td><td>0</td><td>${r.holds_above_traced}</td><td>${ok("", r.holds_above_traced === 0)}</td></tr>
    <tr><td>Slowest case, without Claude</td><td>Under 2 minutes</td><td>${Math.round(r.max_seconds)} seconds</td><td>${ok("", r.max_seconds < 120)}</td></tr></tbody></table></div>
    <p class="hint" style="margin-top:14px">An account counts as laundering if any of its payments carries IBM's laundering label.</p></div>`;
}
function show(page) {
  S.page = page;
  for (const p of ["case", "models", "results"]) $("#" + p).hidden = p !== page;
  $$("nav button").forEach(b => b.classList.toggle("on", b.dataset.page === page));
  if (page === "case") draw(); else { pause(); pages().catch(fail); }
}

/* ---------- playing the steps ---------- */
function draw() { board(); now(); below(); inspect(); }
function pause() { S.playing = false; clearTimeout(timer); }
function go(i, keep) { S.at = Math.max(0, Math.min(i, last())); if (!keep) S.pinned = null; draw(); }
function play() {
  clearTimeout(timer);
  if (!S.playing) return;
  if (S.at >= last()) { if (S.run.status !== "working") { S.playing = false; draw(); } return; }
  const l = step(), pace = !l ? 900 : l.who === "Supervisor" ? (l.by === "Claude" ? 3200 : 1300) : Math.min(1900 + l.why.length * 14, 5200);
  timer = setTimeout(() => { S.at++; draw(); play(); }, pace);
}
async function refresh(my) {
  const v = await call("/runs/" + S.id);
  if (my !== token) return;
  const was = S.run; S.run = v;
  const grew = !was || was.log.length !== v.log.length || was.status !== v.status;
  if (v.status === "working") poll = setTimeout(() => refresh(my).catch(fail), 700);
  if (grew) { draw(); if (S.playing) play(); }
}
async function open(id, at, playing) {
  clearTimeout(poll); pause(); token++;
  S.id = id; S.run = null; S.pinned = null; S.answer = null; S.error = ""; S.tab = "map"; S.at = at;
  history.replaceState(null, "", id.startsWith("r-") ? "#" + id : location.pathname);
  await refresh(token);
  if (at === Infinity) S.at = last();
  S.playing = playing; S.busy = false; desk(); draw(); play();
}
async function investigate() {
  S.busy = true; desk();
  try { await open((await call("/runs", {bank: S.bank, case: S.pick, challenger: S.challenger, brain: S.brain})).run, 0, true); if (innerWidth <= 1060) $("#stage").scrollIntoView({behavior: "smooth"}); }
  catch (e) { fail(e); }
}
async function decide(d) {
  if (S.busy) return;
  S.busy = true;
  const from = log().length;
  d.note = $("#note")?.value || "";
  try { await open((await call(`/runs/${S.id}/decide`, d)).run, d.action === "more" ? from : Infinity, d.action === "more"); } catch (e) { fail(e); }
}
function fail(e) {
  S.busy = false; S.playing = false; desk();
  $("#now").innerHTML = `<div class="error" style="margin:0">${h(e.message)}</div>`;
}
function reset() { clearTimeout(poll); pause(); token++; S.run = S.id = S.pinned = null; S.tab = "map"; S.at = 0; history.replaceState(null, "", location.pathname); desk(); draw(); }
async function loadQueue() {
  S.queue = await call("/cases?source=" + S.bank);
  if (!S.queue.some(c => c.id === S.pick)) S.pick = S.queue[0]?.id;
  desk(); addForm().catch(() => {});
}

document.addEventListener("click", async e => {
  const t = e.target.closest("button,[data-acc],[data-pay],#home"); if (!t) return;
  const d = t.dataset;
  if (d.page) return show(d.page);
  if (t.id === "home") { e.preventDefault(); show("case"); return reset(); }
  if (d.case) { S.pick = d.case; return reset(); }
  if (d.seg) { S[d.seg] = d.v; if (d.seg === "bank") { S.brain = d.v === "ibm" ? "rules" : "recorded"; S.pick = null; $("#queue").innerHTML = '<p class="soft">Loading…</p>'; try { await loadQueue(); } catch (x) { return fail(x); } } return reset(); }
  if (d.at !== undefined) { pause(); S.pinned = d.keep ? {type: "agent", id: d.keep} : null; return go(+d.at, true); }
  if (d.agent) { pause(); S.pinned = {type: "agent", id: d.agent}; return S.page === "case" ? draw() : show("case"); }
  if (d.model) { S.model = d.model; return show("models"); }
  if (d.ev || d.pay) return evidence(d.ev || d.pay);
  if (d.acc) { pause(); S.pinned = {type: "account", id: d.acc}; return draw(); }
  if (d.tab) { S.tab = d.tab; return draw(); }
  switch (t.id) {
    case "chal": S.challenger = !S.challenger; return reset();
    case "go": return investigate();
    case "play": if (S.playing) pause(); else { S.pinned = null; if (S.at >= last() && S.run.status !== "working") S.at = 0; S.playing = true; } draw(); return play();
    case "prev": pause(); return go(S.at - 1);
    case "next": pause(); return go(S.at + 1);
    case "end": pause(); return go(Infinity);
    case "back": S.pinned = S.pinned.back || null; return draw();
    case "again": return reset();
    case "answer": try { S.answer = await call(`/runs/${S.id}/answer`); } catch (x) { return fail(x); } return draw();
    case "approve": { const a = Object.fromEntries($$("[data-hold]").map(i => [i.dataset.hold, Math.max(0, +i.value || 0)])); return decide({action: S.run.holds.some(x => Math.abs(a[x.account] - x.amount) > .005) ? "edit" : "approve", amounts: a}); }
    case "reject": return decide({action: "reject"});
    case "more": return decide({action: "more", account: $("#which").value});
    case "addcase": { const p = $$("#add input:checked").map(i => i.value); if (!p.length) return; try { S.pick = (await call("/cases", {transactions: p})).id; await loadQueue(); S.brain = "rules"; } catch (x) { return fail(x); } return reset(); }
  }
});
document.addEventListener("input", e => { if (e.target.dataset.hold !== undefined) $("#approve").textContent = S.run.holds.some(x => Math.abs(+$(`[data-hold="${CSS.escape(x.account)}"]`).value - x.amount) > .005) ? "Approve edited hold" : "Approve hold"; });
document.addEventListener("keydown", e => {
  if (e.target.matches("input,select,textarea") || S.page !== "case" || e.metaKey || e.ctrlKey || e.altKey) return;
  if ((e.key === "Enter" || e.key === " ") && e.target.dataset?.acc) { e.preventDefault(); pause(); S.pinned = {type: "account", id: e.target.dataset.acc}; return draw(); }
  if (!S.run) return;
  if (e.key === "ArrowRight") { pause(); go(S.at + 1); } else if (e.key === "ArrowLeft") { pause(); go(S.at - 1); }
  else if (e.key === " " && !e.target.closest("button,summary,a")) { e.preventDefault(); $("#play").click(); }
});
new ResizeObserver(() => { if (S.page === "case" && $(".agent")) wires(active()); }).observe($("#board"));

(async () => {
  try {
    S.about = await call("/about");
    if (!S.about.recorded) S.brain = "rules";
    if (S.about.public) $("#demo-note").textContent = "Online demo. Every person, account and payment is made up.";
    await loadQueue();
    const id = location.hash.slice(1);
    if (id.startsWith("r-")) {
      try { await open(id, Infinity, false); S.pick = S.run.case; S.challenger = S.run.challenger; S.brain = S.run.brain; desk(); return; } catch { S.run = S.id = null; }
    }
    desk(); draw();
  } catch (e) { fail(e); }
})();
