// The case desk around the investigation: dashboard, complaint form, reports, audit trail, guidelines.
// What the investigator does is kept in this browser only. The server stores no complaints and no decisions.
const KEY = "muletrace-desk-1", DAY = "2027-01-01";
const fresh = () => ({who: {name: "Demo investigator", role: "Investigator"}, cases: {}, reg: [], audit: [], n: 0});
let D = fresh();
try { D = {...fresh(), ...JSON.parse(localStorage.getItem(KEY) || "{}")}; } catch {}
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(D)); } catch { for (const c of Object.values(D.cases)) delete c.snap; try { localStorage.setItem(KEY, JSON.stringify(D)); } catch {} } };

const STATUS = {new: "New", progress: "In progress", review: "Waiting for decision", done: "Completed"};
const PRIORITY = {urgent: "Urgent", high: "High", normal: "Normal"};
const DID = {approve: "Approved the hold", edit: "Edited and approved the hold", reject: "Rejected the hold", more: "Asked for more evidence"};
const F = {status: "", source: "", priority: "", date: "", sort: "urgency", find: ""};
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const sum = list => list.reduce((a, x) => a + x.amount, 0);
const when = s => { const d = new Date(s); return d.toLocaleDateString("en-IN", {day: "numeric", month: "short", year: "numeric"}) + ", " + d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"}); };
const stamp = s => s ? new Date(s).toLocaleString("en-IN", {day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, timeZoneName: "short"}) : "Not recorded in this browser";
const allCases = () => S.bank === "demo" ? [...S.queue, ...D.reg] : S.queue;
const current = () => allCases().find(c => c.id === S.pick);
const record = id => D.cases[id] || {};
const statusOf = id => record(id).status || "new";
const priorityOf = c => c.urgency.points >= 75000 ? "urgent" : c.urgency.points >= 30000 ? "high" : "normal";
const badge = s => `<span class="badge ${s}">${STATUS[s]}</span>`;
const sign = c => (c ? c.id.startsWith("IBM-") : S.bank === "ibm") ? "$" : "₹";
const holdText = list => list.length ? list.map(x => `${x.code} ${money(x.amount)}`).join(", ") : "No hold";

function audit(action, more = {}) {
  D.audit.unshift({at: new Date().toISOString(), who: D.who.name, role: D.who.role, case: S.pick, run: S.run?.version || "", action, ...more});
  D.audit.length = Math.min(D.audit.length, 400);
  save();
}
/* Keeps the dashboard in step with the investigation on the screen. */
function track(v) {
  const c = D.cases[v.case] ||= {};
  c.status = {working: "progress", waiting: "review", done: "done"}[v.status] || "new";
  Object.assign(c, {run: S.id, version: v.version, hold: v.decision ? sum(v.decision.holds) : 0, proposed: sum(v.holds || []), action: v.decision?.action,
    defended: v.accounts.filter(a => a.verdict === "cleared").length});
  if (!S.id.startsWith("r-") && v.status !== "working") { const {frames, log, ...rest} = v; c.snap = {...rest, log: log.map(({asked, ...l}) => l)}; }
  if (v.complaint && !allCases().some(x => x.id === v.case)) D.reg.push({id: v.case, title: v.title, loss: v.loss, count: v.victims.length, victims: v.victims, now: v.received, first: v.first, urgency: v.urgency,
    type: "fraud", source: "customer", reason: v.complaint.reason || "other", complaint: v.complaint, story: "Opened from a shared link."});
  save();
}

/* ---------- the agents ---------- */
function agentsPage() {
  const card = id => { const t = TEAM[id], human = id === "investigator";
    return `<article class="crew ${id === "supervisor" ? "lead" : ""} ${human ? "human" : ""}"><div class="head"><span class="face">${icon(id)}</span><div><h2>${t.name}</h2><p class="soft">${t.role}</p></div></div>
      <p class="what">${t.does}</p><div class="eg"><b>In the example</b>${t.example}</div><p class="lim">${icon("challenger")}${t.limit}</p>
      <div class="uses">${human ? `<span class="chip person">${icon("investigator")}A person, not AI</span>` : t.uses.map(m => `<button class="chip ${m}" data-model="${m}">${icon(m)}${MODELS[m].name}</button>`).join("")}</div></article>`; };
  $("#agents").innerHTML = `<div class="wide"><div class="top"><div><h1>Agents</h1><p class="soft">One supervisor and five specialists investigate each complaint. They only propose. A person decides.</p></div>
      <span class="acts"><button class="plain" data-page="cases">See all cases</button><button class="go" id="watch">Watch them work</button></span></div>
    ${card("supervisor")}<div class="team">${CREW.map(card).join("")}</div>
    <p class="hint foot">The examples come from one demo case: a customer lost ₹1,00,000 to a fake KYC call. “Watch them work” runs it.</p></div>`;
}

/* ---------- dashboard ---------- */
function casesPage() {
  const all = allCases(), done = all.filter(c => statusOf(c.id) === "done"), open = all.filter(c => statusOf(c.id) !== "done"), s = sign();
  const review = all.filter(c => statusOf(c.id) === "review"), secured = done.reduce((a, c) => a + record(c.id).hold, 0), defended = all.reduce((a, c) => a + (record(c.id).defended || 0), 0);
  const kpi = (ic, name, n, line, c = "") => `<div class="kpi ${c}"><p>${icon(ic)}${name}</p><b>${n}</b><span>${line}</span></div>`;
  const pick = (k, name, o) => `<label>${name}<select data-f="${k}">${o.map(([v, t]) => `<option value="${v}" ${F[k] === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>`;
  const dates = [...new Set(all.map(c => String(c.now).slice(0, 10)))].sort();
  $("#cases").innerHTML = `<div class="wide"><div class="top"><div><h1>Cases</h1><p class="soft">${S.bank === "ibm" ? "Alerts from IBM's synthetic test data, 7 to 10 September 2022." : "Complaints, alerts and referrals waiting for an investigator."}</p></div>
      <div class="bank">${seg("bank", {demo: "Demo bank", ibm: "IBM data"}, S.bank)}</div><button class="go" data-page="register">${icon("plus")}Register complaint</button></div>
    <div class="kpis">${kpi("check", "Cases solved", `${done.length} <small>of ${all.length}</small>`, done.length ? "Decided by an investigator" : "None decided yet", "main")}
      ${kpi("money", "Money secured", money(secured, s), "Approved, ready for recovery", "main")}
      ${kpi("alert", "Reported loss", money(all.reduce((a, c) => a + c.loss, 0), s), `Across ${plural(all.length, "case")}`)}
      ${kpi("investigator", "Waiting for you", review.length, review.length ? "The agents have finished" : "No decision is waiting")}
      ${kpi("card", "Disputed payments", open.reduce((a, c) => a + c.count, 0), `To check in ${plural(open.length, "open case")}`)}
      ${kpi("challenger", "Accounts defended", defended, "Cleared by the Challenger")}</div>
    <div class="filters"><label class="find">Search<input type="search" id="find" placeholder="Case ID or title" value="${h(F.find)}"></label>
      ${pick("status", "Status", [["", "All"], ...Object.entries(STATUS)])}${pick("source", "Source", [["", "All"], ...Object.entries(S.about.sources)])}${pick("priority", "Priority", [["", "All"], ...Object.entries(PRIORITY)])}
      ${dates.length > 1 ? pick("date", "Received", [["", "Any date"], ...dates.map(d => [d, when(d + "T00:00").split(",")[0]])]) : ""}${pick("sort", "Sort by", [["urgency", "Most urgent"], ["loss", "Largest loss"], ["new", "Newest"]])}</div>
    <div id="rows"></div></div>`;
  rows();
}
function rows() {
  const q = F.find.trim().toLowerCase(), list = allCases().filter(c => (!F.status || statusOf(c.id) === F.status) && (!F.source || c.source === F.source) && (!F.priority || priorityOf(c) === F.priority) &&
    (!F.date || String(c.now).startsWith(F.date)) && (!q || (c.id + " " + c.title).toLowerCase().includes(q)));
  list.sort({urgency: (a, b) => b.urgency.points - a.urgency.points, loss: (a, b) => b.loss - a.loss, new: (a, b) => String(b.now).localeCompare(String(a.now))}[F.sort]);
  const act = c => { const s = statusOf(c.id); return s === "new" ? `<button class="plain fill" data-start="${h(c.id)}">Start investigation</button>` : s === "done" ? `<button class="plain" data-report="${h(c.id)}">View report</button>` : `<button class="plain" data-case="${h(c.id)}">${s === "review" ? "Review and decide" : "Open"}</button>`; };
  $("#rows").innerHTML = list.length ? `<div class="scroll"><table class="list"><thead><tr><th>Case</th><th>Type and source</th><th class="num">Reported loss</th><th class="num">Payments</th><th>Received</th><th>Priority</th><th>Status</th><th><span class="sr">Action</span></th></tr></thead><tbody>
    ${list.map(c => `<tr data-case="${h(c.id)}"><td><button class="name" data-case="${h(c.id)}">${h(c.title)}</button><span>${h(c.id)}</span></td><td>${h(S.about.types[c.type])}<span>${h(S.about.sources[c.source])}</span></td><td class="num"><b>${money(c.loss, sign())}</b></td><td class="num" data-l="Disputed payments:">${c.count}</td>
      <td>${when(c.now)}<span>${hours(c.urgency.hours)} after payment</span></td><td><span class="pri ${priorityOf(c)}">${PRIORITY[priorityOf(c)]}</span></td><td>${badge(statusOf(c.id))}${statusOf(c.id) === "done" ? `<span>${record(c.id).hold ? money(record(c.id).hold, sign()) + " to hold" : "No hold"}</span>` : ""}</td><td class="act">${act(c)}</td></tr>`).join("")}</tbody></table></div>`
    : `<div class="empty"><strong>No case matches</strong>Change or clear the filters to see more cases.<br><button class="plain" id="clear" style="margin-top:14px">Clear filters</button></div>`;
}
const hours = x => x < 1 ? `${Math.round(x * 60)} min` : `${x.toFixed(1)} hours`;

/* ---------- the case file, shown above and beside the investigation ---------- */
function fileStrip() {
  const c = current(), v = S.run, k = v && known(), end = finished() && v.status !== "failed";
  const state = !v ? "new" : !end ? "progress" : v.decision ? "done" : "review", hold = !v || !k.holds ? "–" : Object.values(k.holds).reduce((a, b) => a + b, 0);
  const fact = (n, t) => `<div><dt>${n}</dt><dd>${t}</dd></div>`;
  $("#file").innerHTML = `<div class="name"><button class="link" data-page="cases">All cases</button> <span class="hint">${h(S.pick)}</span><h1>${h(c?.title || v?.title || "Case")}</h1></div>${badge(state)}
    <dl>${fact("Reported loss", money(c?.loss ?? v?.loss ?? 0))}${fact("Disputed payments", c?.count ?? v?.victims?.length ?? "–")}${fact("Accounts traced", v ? Object.keys(k.frame.left).filter(a => !a.startsWith("CASH:")).length : "–")}
      ${fact("Trail payments", v ? Object.keys(k.frame.links).length : "–")}${fact(v?.decision && end ? "Decided hold" : "Proposed hold", hold === "–" ? hold : hold ? money(hold) : "None")}</dl>
    ${end ? `<span class="acts"><button class="plain" id="again">Run again</button></span>` : ""}`;
  $("#case").style.setProperty("--strip", $("#file").offsetHeight + "px");
}
function startCard() {
  const c = current(); if (!c) return '<p>Choose a case from the list.</p>';
  const brains = {...(S.bank === "demo" && S.about.recorded ? {recorded: S.about.live ? "Saved AI" : "AI"} : {}), ...((S.bank === "ibm" ? S.about.ibm_live : S.about.live) ? {live: "Live AI"} : {}), rules: "Rules only"};
  if (!brains[S.brain]) S.brain = Object.keys(brains)[0];
  const day = S.about.recorded && new Date(S.about.recorded + "T00:00").toLocaleDateString("en-IN", {day: "numeric", month: "long", year: "numeric"});
  const hint = {recorded: `Real answers from a large language model, saved on ${day}. Code checks them again each time.${c.complaint ? " A question with no saved answer is decided by the written rule." : ""}`, live: "Asks the language model now. Usually takes under a minute and needs internet.", rules: "No AI. Each agent follows its written rule." + (S.bank === "ibm" ? " The scores come from the LightGBM model." : "")}[S.brain];
  return `<div class="ready"><div><p class="big">Ready to investigate</p><p class="soft">${h(c.story || "")}</p><button class="go" id="go" ${S.busy ? "disabled" : ""}>${S.busy ? "Working…" : "Start investigation"}</button></div>
    <div><p class="label">How the agents think</p>${Object.keys(brains).length > 1 ? seg("brain", brains, S.brain) : ""}<p class="hint">${hint}</p><button class="switch" role="switch" aria-checked="${S.challenger}" id="chal">Challenger agent<i></i></button>
    <p class="hint">${S.challenger ? "Every suspicious account gets a defence." : "Off: see who would be held without a defence."}</p></div></div>`;
}
function caseFile() {
  const c = current() || {}, notes = record(S.pick).notes || [], pay = c.victims || S.run?.victims || [];
  const row = (n, t) => t ? `<div class="row"><span>${n}</span><b>${t}</b></div>` : "";
  return `<div class="two"><div>${row("Case type", h(S.about.types[c.type]))}${row("Source", h(S.about.sources[c.source]))}${row("Reason", h(S.about.reasons[c.reason]))}${row("Customer", c.customer ? `Account ending ${h(c.customer)}` : "")}
      ${row("Received", c.now ? when(c.now) : "")}${row("First payment", c.first ? when(c.first) : "")}${row("Disputed payments", h(pay.slice(0, 6).join(", ") + (pay.length > 6 ? ` and ${pay.length - 6} more` : "")))}${c.claimed && Math.abs(c.claimed - c.loss) > 0.5 ? row("Amount the customer stated", money(c.claimed)) : ""}
      ${row("Data source", S.bank === "ibm" ? "IBM synthetic data" : "Demo bank")}${row("Scope", "Linked accounts followed, up to 40")}${row("Watchlist match", c.watch ? "Reported, check by hand" : "")}${row("Documents named", h(c.docs))}</div>
    <div><p class="label" style="margin-top:0">Investigator notes</p>${notes.map(n => `<div class="note"><p>${h(n.text)}</p><span class="hint">${h(n.who)}, ${stamp(n.at)}</span></div>`).join("") || '<p class="hint">No notes yet.</p>'}
      <label class="field">Add a note<textarea id="newnote" maxlength="400" rows="2"></textarea></label><button class="plain" id="savenote" style="margin-top:8px">Save note</button></div></div>`;
}

/* ---------- register a complaint ---------- */
const blank = () => ({type: "fraud", source: "", reason: "", claimed: "", received: DAY + "T18:00", pays: [], who: "", from: "", to: "", id: "", docs: "", notes: "", watch: false});
let N = blank(), PAYS = null, tried = false;
const need = () => [[!N.source, "source", "Choose where the complaint came from."], [!N.reason, "reason", "Choose the reason."], [!(+N.claimed > 0), "claimed", "Enter the amount the customer lost."], [!N.received, "received", "Enter when the complaint was received."],
  [!N.pays.length, "pid", "Tick at least one disputed payment."], [N.received && N.pays.some(i => pay(i).time > N.received), "received", "The complaint cannot be received before the payment was made."]].filter(x => x[0]);
const pay = i => PAYS.find(p => p.id === i);
async function registerPage() {
  PAYS ||= await call("/payments");
  const opt = (o, v, none) => `${none ? `<option value="">${none}</option>` : ""}${Object.entries(o).map(([k, t]) => `<option value="${k}" ${v === k ? "selected" : ""}>${h(t)}</option>`).join("")}`;
  const senders = Object.fromEntries([...new Set(PAYS.map(p => p.from))].sort().map(x => [x, "Ending " + x]));
  $("#register").innerHTML = `<div class="wide"><div class="top"><div><button class="link" data-page="cases">All cases</button><h1>Register a complaint</h1><p class="soft">Fill in what the customer reported. The agents investigate only the payments you tick.</p></div><button class="plain" id="example">Fill in an example</button></div>
    <div class="split wider"><form id="form" novalidate>
      <fieldset><legend>The complaint</legend><div class="grid">
        <label class="field">Case type<select name="type">${opt(S.about.types, N.type)}</select></label>
        <label class="field">Source<select name="source">${opt(S.about.sources, N.source, "Choose")}</select></label>
        <label class="field">Reason<select name="reason">${opt(S.about.reasons, N.reason, "Choose")}</select></label>
        <label class="field">Amount lost (₹)<input name="claimed" type="number" inputmode="decimal" min="1" step="any" value="${h(N.claimed)}"></label>
        <label class="field">Complaint received<input name="received" type="datetime-local" value="${h(N.received)}"></label></div></fieldset>
      <fieldset><legend>The disputed payments</legend><p class="hint">Find them by the customer's account, the time or the transaction ID. Only the last four digits of an account are shown.</p><div class="grid four">
        <label class="field">Customer's account<select name="who">${opt(senders, N.who, "Any")}</select></label>
        <label class="field">From time<input name="from" type="time" value="${h(N.from)}"></label><label class="field">To time<input name="to" type="time" value="${h(N.to)}"></label>
        <label class="field">Transaction ID<input name="id" id="pid" type="text" autocomplete="off" placeholder="T701" value="${h(N.id)}"></label></div><div id="pays"></div></fieldset>
      <fieldset><legend>Extra information (optional)</legend><div class="grid">
        <label class="field">Supporting documents<input name="docs" type="text" maxlength="120" placeholder="For example: bank statement, screenshots" value="${h(N.docs)}"></label>
        <label class="field span">Investigator notes<textarea name="notes" rows="2" maxlength="400">${h(N.notes)}</textarea></label></div>
        <label class="tick"><input name="watch" type="checkbox" ${N.watch ? "checked" : ""}>The customer or receiver was reported as a watchlist or sanctions match</label>
        <p class="hint">These stay with the case for people to read. The agents do not use them.</p></fieldset></form>
    <aside id="preview" aria-live="polite"></aside></div></div>`;
  found(); preview();
}
function found() {
  const q = N.id.trim().toUpperCase(), list = PAYS.filter(p => N.pays.includes(p.id) || (!N.who || p.from === N.who) && (!N.from || p.time.slice(11, 16) >= N.from) && (!N.to || p.time.slice(11, 16) <= N.to) && (!q || p.id.includes(q)));
  $("#pays").innerHTML = list.length ? `<div class="scroll"><table><thead><tr><th></th><th>ID</th><th>Time</th><th>From</th><th>To</th><th class="num">Amount</th><th>Type</th><th></th></tr></thead><tbody>${list.map(p => { const c = p.case || D.reg.find(r => r.victims.includes(p.id))?.id;
    return `<tr><td><input type="checkbox" data-pick="${h(p.id)}" aria-label="Disputed payment ${h(p.id)}" ${N.pays.includes(p.id) ? "checked" : ""} ${!N.pays.includes(p.id) && N.pays.length > 9 ? "disabled" : ""}></td><td>${h(p.id)}</td><td>${p.time.slice(11, 16)}</td><td>${h(p.from)}</td><td>${h(p.to)}</td><td class="num">${money(p.amount, "₹")}</td><td>${h(p.mode)}</td><td class="soft">${c ? "Already in " + h(c) : ""}</td></tr>`; }).join("")}</tbody></table></div>`
    : `<p class="hint" style="padding:14px 0">No payment matches. Change the account, the times or the ID.</p>`;
}
function preview() {
  const total = N.pays.reduce((a, i) => a + pay(i).amount, 0), miss = need(), from = [...new Set(N.pays.map(i => pay(i).from))], warn = [];
  if (N.pays.length && +N.claimed > 0 && Math.abs(total - N.claimed) > 0.5) warn.push(`The customer says ${money(+N.claimed, "₹")}, but the ticked payments add up to ${money(total, "₹")}. The agents use the payments.`);
  if (from.length > 1 && N.type === "fraud") warn.push("The ticked payments come from different customers.");
  const again = N.pays.filter(i => pay(i).case || D.reg.some(r => r.victims.includes(i)));
  if (again.length) warn.push(`${again.join(", ")} ${again.length > 1 ? "are" : "is"} already in another case.`);
  const row = (n, t) => `<div class="row"><span>${n}</span><b>${t || '<span class="soft">Not filled in</span>'}</b></div>`;
  $("#preview").innerHTML = `<h2>Case summary</h2>${row("Type", h(S.about.types[N.type]))}${row("Source", h(S.about.sources[N.source]))}${row("Reason", h(S.about.reasons[N.reason]))}${row("Customer", from.length ? from.map(x => "Ending " + h(x)).join(", ") : "")}
    ${row("Disputed payments", h(N.pays.join(", ")))}${row("Amount in those payments", total ? money(total, "₹") : "")}${row("Received", N.received ? when(N.received) : "")}${row("Data source", "Demo bank")}${row("Scope", "Linked accounts followed, up to 40")}
    ${warn.map(w => `<div class="warn">${h(w)}</div>`).join("")}
    ${miss.length ? `<div class="${tried ? "error" : "warn"}"><b>Still needed</b><ul>${miss.map(m => `<li>${h(m[2])}</li>`).join("")}</ul></div>` : `<div class="verdict cleared">${icon("check")}Everything needed is filled in</div>`}
    <div class="decide"><button class="go" id="regstart">Register and investigate</button><button class="plain" id="regonly">Register only</button></div>`;
  for (const el of $$("#form [name]")) el.toggleAttribute("aria-invalid", tried && miss.some(m => m[1] === el.name || m[1] === el.id));
}
async function register(start) {
  const miss = need(); tried = true;
  if (miss.length) { preview(); const el = $(`#form [name=${miss[0][1] === "pid" ? "id" : miss[0][1]}]`); el.focus(); el.scrollIntoView({block: "center"}); return; }
  const id = `REG-${D.n + 1}`, complaint = {payments: N.pays, received: N.received, reason: N.reason};
  const c = await call("/check", {case: id, complaint});
  D.n++;
  D.reg.push({...c, story: `${S.about.reasons[N.reason]}. ${plural(N.pays.length, "disputed payment")} from the account ending ${pay(N.pays[0]).from}.`, type: N.type, source: N.source, reason: N.reason, customer: [...new Set(N.pays.map(i => pay(i).from))].join(", "), claimed: +N.claimed, docs: N.docs.trim(), watch: N.watch, complaint});
  if (N.notes.trim()) D.cases[id] = {notes: [{at: new Date().toISOString(), who: D.who.name, text: N.notes.trim()}]};
  S.bank = "demo"; S.pick = id; S.run = null; S.brain = S.about.recorded ? "recorded" : "rules";
  audit("Registered the case", {note: N.notes.trim()});
  N = blank(); tried = false;
  return openCase(id, start);
}

/* ---------- reports ---------- */
let REP = null;
async function reportsPage() {
  await loadQueue("ibm").catch(() => {});
  const el = $("#reports"), all = [...Q.demo, ...D.reg, ...(Q.ibm || [])], list = all.filter(c => ["review", "done"].includes(statusOf(c.id)));
  if (!REP) {
    el.innerHTML = `<div class="wide"><div class="top"><div><h1>Reports</h1><p class="soft">One report for every investigated case. It always shows the latest decision.</p></div></div>${list.length ? `<div class="scroll"><table class="list"><thead><tr><th>Case</th><th>Status</th><th class="num">Reported loss</th><th class="num">Hold</th><th>Decided</th><th></th></tr></thead><tbody>
      ${list.map(c => { const r = record(c.id), done = r.status === "done"; return `<tr data-report="${h(c.id)}"><td><button class="name" data-report="${h(c.id)}">${h(c.title)}</button><span>${h(c.id)}, run ${h(r.version)}</span></td><td>${badge(r.status)}</td><td class="num">${money(c.loss, sign(c))}</td><td class="num"><b>${done ? r.hold ? money(r.hold, sign(c)) : "None" : money(r.proposed, sign(c))}</b><span>${done ? "Decided" : "Proposed"}</span></td><td>${done ? stamp(r.decidedAt) : ""}</td><td class="act"><button class="plain" data-report="${h(c.id)}">View report</button></td></tr>`; }).join("")}</tbody></table></div>`
      : `<div class="empty"><strong>No reports yet</strong>A report appears here when the agents finish a case.<br><button class="plain" data-page="cases" style="margin-top:14px">Go to the cases</button></div>`}</div>`;
    return;
  }
  const r = record(REP), c = all.find(x => x.id === REP) || {};
  const v = r.run?.startsWith("r-") ? await call("/runs/" + r.run) : r.snap || await call("/runs/" + r.run);
  const cur = v.currency, m = x => money(x, cur), code = a => a.startsWith("CASH:") ? "Cash, " + a.slice(5) : v.accounts.find(x => x.account === a)?.code, hide = a => a.startsWith("CASH:") ? "" : "ending " + a.slice(-4);
  const fin = v.decision, final = fin ? fin.holds : v.holds, people = v.accounts.filter(a => !a.cash), result = a => { const x = final.find(y => y.code === a.code); return x ? (fin ? "Hold " : "Proposed hold ") + m(x.amount) : a.verdict === "cleared" ? "Defended, no hold" : a.left <= 0.5 ? "Emptied" : "No hold"; };
  const doc = {case: REP, title: v.title, type: S.about.types[c.type], source: S.about.sources[c.source], received: v.received, reported_loss: v.loss, currency: cur, disputed_payments: v.victims, status: fin ? "Final" : "Draft, waiting for decision",
    findings: v.report.claims.map(x => ({text: x.text, evidence: x.evidence})), money_trail: v.links.map(l => ({payment: l.id, time: l.time, from: v.victims.includes(l.id) ? "Victim" : code(l.src), to: code(l.dst), stolen_amount: l.stolen})),
    accounts: people.map(a => ({code: a.code, account: hide(a.account), traced_in: a.received, still_there: a.left, score: Math.floor(a.score ?? 0), reasons: a.why, defence: a.argument || "", result: result(a)})),
    proposed_holds: v.holds.map(x => ({account: x.code, amount: x.amount})), final_holds: fin ? fin.holds.map(x => ({account: x.code, amount: x.amount})) : null, decision: fin ? {action: DID[fin.action], by: r.by || "", at: r.decidedAt || "", note: fin.note} : null,
    run: {version: v.version, started: r.ranAt || "", thinking: {recorded: "Saved AI answers", live: "Live AI", rules: "Written rules"}[v.brain], challenger: v.challenger}, notes: r.notes || [], limits: "Synthetic demo data. MuleTrace only recommends. It does not hold money."};
  el.doc = doc;
  const row = (n, t) => `<div class="row"><span>${n}</span><b>${t}</b></div>`;
  el.innerHTML = `<div class="wide"><div class="top noprint"><button class="link" id="allreports">All reports</button><span class="acts"><button class="plain" data-case="${h(REP)}">Open the investigation</button><button class="plain" data-export="json">Download JSON</button><button class="plain" data-export="csv">Download CSV</button><button class="go" data-export="pdf">Save as PDF</button></span></div>
    <article id="doc"><h1>${h(v.title)}</h1><p class="soft">Investigation report for ${h(REP)}. ${fin ? `<b class="hit">Final.</b>` : `<b>Draft.</b> An investigator has not decided yet.`}</p>
    <div class="two">${`<div>${row("Case type", h(doc.type || "Registered complaint"))}${row("Source", h(doc.source || "–"))}${row("Received", when(v.received))}${row("Reported loss", m(v.loss))}${row("Disputed payments", v.victims.length)}</div>`}
      <div>${row(fin ? "Decision" : "Status", fin ? (fin.action === "approve" && !v.holds.length ? "Agreed: no hold" : DID[fin.action]) : "Waiting for decision")}${row("Decided by", fin ? h(r.by || "Not recorded in this browser") : "–")}${row("Decided at", fin ? stamp(r.decidedAt) : "–")}${row("Investigation started", stamp(r.ranAt))}${row("Run version", h(v.version))}</div></div>
    <h2>${fin ? "Final hold" : "Proposed hold"}</h2>${final.length ? `<table><thead><tr><th>Account</th><th>Holder</th><th class="num">Proposed</th>${fin ? '<th class="num">Decided</th>' : ""}</tr></thead><tbody>${v.holds.map(x => { const a = people.find(y => y.code === x.code), d = fin?.holds.find(y => y.code === x.code); return `<tr><td><b>${h(x.code)}</b>, ${hide(a.account)}</td><td>${h(a.name || "Not published")}</td><td class="num">${m(x.amount)}</td>${fin ? `<td class="num"><b>${d ? m(d.amount) : "None"}</b></td>` : ""}</tr>`; }).join("")}</tbody></table>` : `<p>No money is to be held.${fin && v.holds.length ? ` The agents had proposed ${m(sum(v.holds))}.` : ""}</p>`}${fin?.note ? `<p style="margin-top:8px">Note: ${h(fin.note)}</p>` : ""}
    <h2>Findings</h2><p style="margin-bottom:12px">${h(v.report.summary)}</p>${v.report.claims.map(x => `<div class="claim"><p>${h(x.text)}</p><p class="soft">Evidence: ${h([...new Set(x.evidence)].slice(0, 9).join(", "))}${new Set(x.evidence).size > 9 ? ` and ${new Set(x.evidence).size - 9} more` : ""}</p></div>`).join("")}
    <h2>Accounts</h2><div class="scroll"><table><thead><tr><th>Account</th><th>Holder</th><th class="num">Traced in</th><th class="num">Still there</th><th class="num">Score</th><th>Result</th></tr></thead><tbody>${people.map(a => `<tr><td><b>${h(a.code)}</b>, ${hide(a.account)}</td><td>${h(a.name || "Not published")}</td><td class="num">${m(a.received)}</td><td class="num">${m(a.left)}</td><td class="num">${Math.floor(a.score ?? 0)}</td><td>${result(a)}${a.argument ? `<span class="soft" style="display:block">${h(a.argument)}</span>` : ""}</td></tr>`).join("")}</tbody></table></div>
    <h2>Money trail</h2><div class="scroll"><table><thead><tr><th>Payment</th><th>Time</th><th>From</th><th>To</th><th class="num">Stolen money in it</th></tr></thead><tbody>${doc.money_trail.slice(0, 60).map(l => `<tr><td>${h(l.payment)}</td><td>${when(l.time)}</td><td>${h(l.from)}</td><td>${h(l.to)}</td><td class="num">${m(l.stolen_amount)}</td></tr>`).join("")}</tbody></table></div>${doc.money_trail.length > 60 ? `<p class="hint">The first 60 of ${doc.money_trail.length} payments. The JSON and CSV files have all of them.</p>` : ""}
    ${doc.notes.length ? `<h2>Investigator notes</h2>${doc.notes.map(n => `<p>${h(n.text)} <span class="soft">${h(n.who)}, ${stamp(n.at)}</span></p>`).join("")}` : ""}
    <p class="hint" style="margin-top:28px">Synthetic demo data. MuleTrace only recommends: the bank must check this report and place any hold in its own system. ${v.brain === "rules" ? "Written by rules, without AI." : "Parts of this report were written by AI and checked by code."}</p></article></div>`;
}
const cell = x => { let t = String(x ?? ""); if (/^[=+\-@\t]/.test(t)) t = "'" + t; return `"${t.replace(/"/g, '""')}"`; };      // a leading = could run as a formula in Excel
function download(name, text, type) { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], {type})); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); }
function exportReport(kind) {
  const d = $("#reports").doc; S.pick = d.case;
  D.audit.unshift({at: new Date().toISOString(), who: D.who.name, role: D.who.role, case: d.case, run: d.run.version, action: `Exported the report (${kind.toUpperCase()})`}); save();
  if (kind === "pdf") return print();
  if (kind === "json") return download(`${d.case}-report.json`, JSON.stringify(d, null, 2), "application/json");
  const line = (...x) => x.map(cell).join(",");
  download(`${d.case}-report.csv`, "\ufeff" + [line("Case", d.case), line("Status", d.status), line("Reported loss", d.reported_loss), line("Run version", d.run.version), line("Decision", d.decision?.action || "Waiting"), "", line("Account", "Number", "Traced in", "Still there", "Score", "Result"),
    ...d.accounts.map(a => line(a.code, a.account, a.traced_in, a.still_there, a.score, a.result)), "", line("Payment", "Time", "From", "To", "Stolen amount"), ...d.money_trail.map(l => line(l.payment, l.time, l.from, l.to, l.stolen_amount)), "", line("Finding", "Evidence"), ...d.findings.map(f => line(f.text, f.evidence.join(" ")))].join("\r\n"), "text/csv");
}

/* ---------- audit trail and guidelines ---------- */
let auditCase = "";
function auditPage() {
  const ids = [...new Set(D.audit.map(a => a.case))], list = D.audit.filter(a => !auditCase || a.case === auditCase);
  $("#audit").innerHTML = `<div class="wide"><div class="top"><div><h1>Audit trail</h1><p class="soft">Who did what, and when. In this demo it is kept in this browser only.</p></div>${D.audit.length ? `<span class="acts"><label class="inline">Case <select id="auditcase"><option value="">All</option>${ids.map(i => `<option ${i === auditCase ? "selected" : ""}>${h(i)}</option>`).join("")}</select></label><button class="plain" id="auditcsv">Download CSV</button></span>` : ""}</div>
    ${list.length ? `<div class="scroll"><table class="list"><thead><tr><th>Time</th><th>Case</th><th>Run</th><th>Who</th><th>Action</th><th>Hold before</th><th>Hold after</th><th>Note</th></tr></thead><tbody>${list.map(a => `<tr><td>${stamp(a.at)}</td><td style="white-space:nowrap">${h(a.case)}</td><td>${h(a.run || "–")}</td><td>${h(a.who)}<span>${h(a.role)}</span></td><td><b>${h(a.action)}</b></td><td>${h(a.before || "")}</td><td>${h(a.after || "")}</td><td>${h(a.note || "")}</td></tr>`).join("")}</tbody></table></div>`
      : `<div class="empty"><strong>Nothing recorded yet</strong>Registering, investigating, deciding and exporting a case are all written here.</div>`}</div>`;
}
function guidelinesPage() {
  const block = (ic, t, list) => `<section><h2>${icon(ic)}${t}</h2><ul>${list.map(x => `<li>${x}</li>`).join("")}</ul></section>`;
  $("#guidelines").innerHTML = `<div class="wide"><div class="top"><div><h1>Guidelines</h1><p class="soft">How to read what the agents propose, and what you must check yourself.</p></div></div><div class="guide">
    ${block("action", "What counts as evidence", ["A payment in the bank's records, such as T107.", "An account profile, such as PRF-D: its age, type, and whether it shares a phone with another account.", "A document linked to one exact payment, such as a shop bill.", "An account's earlier payments, before the stolen money arrived.", "A suspicion score is a reason to look closer. It is not evidence."])}
    ${block("money", "Limits on a hold", ["At most the stolen money that is still in the account. The holder's own money stays usable.", `Only accounts scoring ${S.about.hold_score} or more can be proposed.`, "No hold is proposed before the Challenger has looked for an innocent explanation.", "Stolen money is counted as leaving first, and mixed money is divided between victims in proportion, as in the home ministry's SOP of 2 January 2026, Annexure V."])}
    ${block("investigator", "What you must check by hand", ["That the customer and the disputed payments are the right ones.", "That each document is genuine. The agents only see that it exists.", "That the report's wording is fair. Code checks the amounts and the evidence IDs, not every sentence.", "Any watchlist or sanctions match. The agents do not use it."])}
    ${block("alert", "When to ask a senior colleague", ["The money moved to another bank, or was taken out in cash.", "The account belongs to a business, a hospital or someone who depends on it every day.", "You want to decide against the evidence, in either direction.", "The same account appears in several cases. These are suggestions for the demo. Your bank's own policy comes first."])}
    ${block("points", "How priority is set", ["The money lost, halved for every 6 hours before the complaint came in.", "75,000 points or more is urgent. 30,000 or more is high.", "No AI is used to rank a victim's complaint."])}
    ${block("duckdb", "Limits of this demo", ["Every person, account and payment is made up. Results on real accounts are unknown.", "MuleTrace only recommends. It cannot hold or freeze money.", "It sees one bank. Following money across banks needs the national system, CFCFRMS.", "Registered cases, decisions and the audit trail stay in this browser. A real bank would keep them on its own server."])}</div></div>`;
}

/* ---------- light and dark ---------- */
function theme() {
  const dark = document.documentElement.dataset.theme === "dark", b = $("#theme"), t = `Switch to ${dark ? "light" : "dark"} mode`;
  b.innerHTML = icon(dark ? "sun" : "moon"); b.title = t; b.setAttribute("aria-label", t);
}
theme();

/* ---------- who is working ---------- */
function me() {
  const w = D.who, ini = w.name.split(/\s+/).map(x => x[0]).slice(0, 2).join("").toUpperCase();
  $("#me").innerHTML = w.out ? "" : `<details><summary aria-label="Your profile"><span class="ini">${h(ini)}</span><span class="nm">${h(w.name)}<small>${h(w.role)}</small></span></summary><div class="pop"><p class="hint">This demo has no password. The name is only used in the audit trail.</p><button class="plain" id="signout">Sign out</button><button class="plain" id="wipe">Clear demo data</button></div></details>`;
}
function signinPage() {
  $("#signin").innerHTML = `<form class="card" id="signform"><h1>Who is investigating?</h1><p class="soft">This demo has no password. Your name is written in the audit trail and stays in this browser.</p><label class="field">Name<input id="myname" maxlength="40" required autocomplete="off"></label><label class="field">Role<select id="myrole"><option>Investigator</option><option>Senior investigator</option><option>Auditor</option></select></label><button class="go">Continue</button></form>`;
  $("#myname").focus();
}

/* ---------- moving between pages ---------- */
const PAGES = ["agents", "cases", "register", "case", "reports", "audit", "guidelines", "models", "signin"];
function show(page, push = true) {
  if (D.who.out) page = "signin";
  S.page = page; $("#oops").hidden = true; S.pinned = null;
  for (const p of PAGES) $("#" + p).hidden = p !== page;
  const tab = {register: "cases", case: "cases"}[page] || page;
  $$("nav button").forEach(b => { b.classList.toggle("on", b.dataset.page === tab); b.toggleAttribute("aria-current", b.dataset.page === tab); });
  $("nav").hidden = page === "signin";
  if (push && page !== "signin") address("#" + (page === "case" ? "case/" + S.pick : page === "reports" && REP ? "reports/" + REP : page), true);
  if (page !== "case") pause();
  const work = {agents: agentsPage, cases: casesPage, register: registerPage, case: draw, reports: reportsPage, audit: auditPage, guidelines: guidelinesPage, models: pages, signin: signinPage}[page]();
  $("#" + page).scrollTop = 0;
  me();
  return Promise.resolve(work).catch(fail);
}
function address(hash, push) { if (location.hash !== hash) history[push ? "pushState" : "replaceState"](null, "", hash); }
async function openCase(id, start) {
  const b = id.startsWith("IBM-") ? "ibm" : "demo", run = record(id).run;
  quiet();
  if (b !== S.bank) try { await useBank(b); } catch (e) { return fail(e); }
  S.pick = id; show("case");
  if (start) return investigate();
  if (run) try { await open(run, Infinity, false); } catch { reset(); $("#now").insertAdjacentHTML("afterbegin", `<div class="warn" style="margin:0 0 12px">The server no longer has this run. ${record(id).snap ? "Its report is still on the Reports page. " : ""}You can run the case again.</div>`); }
}
async function route() {
  const [a, ...b] = location.hash.slice(1).split("/"), id = decodeURIComponent(b.join("/"));
  if (a.startsWith("r-")) {
    try { S.page = "case"; await open(a, Infinity, false); return show("case", false); } catch { quiet(); address("#cases"); }
  } else if (a === "case" && id.startsWith("IBM-")) return openCase(id);
  else if (a === "case" && allCases().some(c => c.id === id)) { S.pick = id; quiet(); await show("case", false); if (record(id).run) return openCase(id); return; }
  REP = a === "reports" && record(id).run ? id : null;
  return show(PAGES.includes(a) && !["case", "signin"].includes(a) ? a : a.startsWith("r-") || a === "case" ? "cases" : "agents", false);
}
function fail(e) {
  S.busy = false; S.playing = false;
  if (S.page === "case") { $("#now").innerHTML = `<div class="error" style="margin:0">${h(e.message)}</div>`; return; }
  $("#oops").textContent = e.message; $("#oops").hidden = false;
}

document.addEventListener("click", e => {
  const t = e.target.closest("button,tr[data-case],tr[data-report]"), pop = $("#me details");
  if (pop?.open && !e.target.closest("#me")) pop.open = false;
  if (!t) return;
  const d = t.dataset;
  if (t.tagName === "TR" && d.case) return openCase(d.case);
  if (d.start) return openCase(d.start, true);
  if (d.report) { REP = d.report; return show("reports"); }
  if (d.export) return exportReport(d.export);
  switch (t.id) {
    case "watch": return openCase("CASE-1", true);
    case "theme": { const dark = document.documentElement.dataset.theme !== "dark"; document.documentElement.dataset.theme = dark ? "dark" : "light"; try { localStorage.setItem("muletrace-theme", dark ? "dark" : "light"); } catch {} return theme(); }
    case "allreports": REP = null; return show("reports");
    case "clear": Object.assign(F, {status: "", source: "", priority: "", date: "", find: ""}); return casesPage();
    case "example": N = {...blank(), source: "customer", reason: "takeover", claimed: "120000", who: "0306", pays: ["T701", "T702"], docs: "Police complaint about the stolen phone", notes: "The customer's phone was stolen at 08:50."}; tried = false; return registerPage();
    case "regstart": case "regonly": return register(t.id === "regstart").catch(x => { $("#preview").insertAdjacentHTML("beforeend", `<div class="error">${h(x.message)}</div>`); });
    case "savenote": { const x = $("#newnote").value.trim(); if (!x) return $("#newnote").focus(); ((D.cases[S.pick] ||= {}).notes ||= []).push({at: new Date().toISOString(), who: D.who.name, text: x}); audit("Added a note", {note: x}); $("#newnote").value = ""; return below(); }
    case "auditcsv": return download("audit-trail.csv", "\ufeff" + [["Time", "Case", "Run", "Who", "Role", "Action", "Hold before", "Hold after", "Note"], ...D.audit.filter(a => !auditCase || a.case === auditCase).map(a => [a.at, a.case, a.run, a.who, a.role, a.action, a.before, a.after, a.note])].map(r => r.map(cell).join(",")).join("\r\n"), "text/csv");
    case "signout": D.who.out = true; save(); return show("signin");
    case "wipe": if (!t.dataset.sure) { t.dataset.sure = 1; t.textContent = "Press again to clear everything"; return; } D = {...fresh(), who: D.who}; save(); quiet(); REP = null; return show("cases");
  }
});
document.addEventListener("submit", e => { e.preventDefault(); if (e.target.id !== "signform") return; const n = $("#myname").value.trim(); if (!n) return; D.who = {name: n, role: $("#myrole").value}; save(); route(); });
document.addEventListener("input", e => {
  const t = e.target;
  if (t.id === "find") { F.find = t.value; return rows(); }
  if (t.dataset.f) { F[t.dataset.f] = t.value; return rows(); }
  if (t.id === "auditcase") { auditCase = t.value; return auditPage(); }
  if (t.dataset.pick) { N.pays = t.checked ? [...N.pays, t.dataset.pick] : N.pays.filter(i => i !== t.dataset.pick); if (N.pays.length > 8) found(); return preview(); }
  if (t.closest("#form")) { N[t.name] = t.type === "checkbox" ? t.checked : t.value; if (["who", "from", "to", "id"].includes(t.name)) found(); preview(); }
});
addEventListener("popstate", () => route());

(async () => {
  try {
    S.about = await call("/about");
    await loadQueue();
    await route();
    loadQueue("ibm").catch(() => {});                       // ready before anyone opens it
  } catch (e) { S.page = ""; fail(e); }
})();
