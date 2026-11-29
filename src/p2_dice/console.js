"use strict";
const data = JSON.parse(document.getElementById("case").textContent);
const el = (id) => document.getElementById(id);
function node(tag, text, cls) {
	const n = document.createElement(tag);
	if (text != null) n.textContent = text;
	if (cls) n.className = cls;
	return n;
}
function add(parent, tag, text, cls) {
	const n = node(tag, text, cls);
	parent.append(n);
	return n;
}
function link(parent, label, url) {
	const a = add(parent, "a", label, "chip");
	a.href = url;
	a.target = "_blank";
	a.rel = "noopener noreferrer";
	return a;
}
function group(parent, label) {
	const g = add(parent, "div", null, "section");
	add(g, "h3", label);
	return g;
}
function bullets(parent, values) {
	const u = add(parent, "ul");
	for (const value of values) add(u, "li", value);
}
function metric(title, value) {
	const m = node("div", null, "measure");
	add(m, "span", title);
	add(m, "b", value);
	return m;
}
function table(parent, headers, rows) {
	const t = add(parent, "table");
	const h = add(add(t, "thead"), "tr");
	for (const label of headers) add(h, "th", label);
	const b = add(t, "tbody");
	for (const row of rows) {
		const tr = add(b, "tr");
		for (const v of row) add(tr, "td", v);
	}
}
function safeURL(url) {
	try {
		return new URL(url).protocol === "https:";
	} catch {
		return false;
	}
}
const modules = data.modules,
	wiring = data.wiring,
	parts = wiring?.components ?? [],
	captures = data.captures,
	sessions = data.sessions;
const views = ["Electrical index", "Controllers", "Diagnostic records"];
let view = parts.length ? 0 : 1,
	selected = 0;
for (const [count, label] of [
	[parts.length, "Indexed components"],
	[modules.length, "Catalog controllers"],
	[sessions.length + captures.length, "Saved records"],
]) {
	const s = add(el("stats"), "div", null, "stat");
	add(s, "strong", count);
	add(s, "span", label);
}
for (const [i, name] of views.entries()) {
	const b = add(el("nav"), "button", name);
	b.onclick = () => switchView(i);
}
for (const system of ["All systems", ...new Set(modules.map((m) => m.system))])
	add(el("system"), "option", system);
function switchView(i, q = "") {
	view = i;
	selected = 0;
	el("query").value = q;
	el("system").selectedIndex = 0;
	el("system").hidden = i !== 1;
	el("query").placeholder = [
		"Search designation or component name",
		"Search controller, reading or function",
		"Search saved diagnostic records",
	][i];
	Array.from(el("nav").children).forEach((b, j) =>
		b.setAttribute("aria-pressed", String(i === j)),
	);
	render();
}
function sourceSection(parent, source) {
	if (!safeURL(source)) return;
	const g = group(parent, "Reference");
	link(g, "Open technical source", source);
}
function previewDrawing(parent, source, pages) {
	if (!source.local_url || !pages.length) return;
	const wrap = group(parent, "Drawing viewer");
	const button = add(wrap, "button", "Preview PDF page " + pages[0], "action");
	button.onclick = () => {
		button.remove();
		const frame = add(wrap, "iframe");
		frame.title = "Factory drawing, PDF page " + pages[0];
		frame.src = source.local_url + "#page=" + pages[0] + "&view=FitH";
		frame.style.cssText =
			"width:100%;height:52vh;border:1px solid var(--line);margin-top:9px";
	};
}
function renderPart(d, p) {
	add(d, "div", p.designation, "kicker");
	add(d, "h2", p.description);
	add(d, "span", "Factory electrical reference", "badge");
	const g = group(d, "Drawing references");
	const bar = add(g, "div", null, "pages");
	for (const page of p.pages) {
		const url = (wiring.source.local_url ?? wiring.source.url).split("#")[0];
		link(bar, "PDF page " + page, url + "#page=" + page);
	}
	add(g, "p", wiring.source.title, "sub");
	add(
		g,
		"p",
		"The manual covers multiple models and equipment variants. Check the heading on each drawing for applicability.",
		"sub",
	);
	previewDrawing(d, wiring.source, p.pages);
	const f = group(d, "Source file");
	add(f, "p", wiring.source.page_count + " PDF pages");
	add(f, "p", "SHA-256 " + wiring.source.sha256, "meta");
}
function renderModule(d, m) {
	add(d, "div", m.code + " / " + m.system, "kicker");
	add(d, "h2", m.name);
	const matches = captures.filter((c) => c.module === m.code);
	add(
		d,
		"span",
		matches.length
			? "Evidence in supplied trace"
			: "Model reference · installed identity unverified",
		"badge",
	);
	add(group(d, "Applicability"), "p", m.qualification);
	bullets(group(d, "Inputs and readings"), m.reads);
	bullets(group(d, "Functions controlled by this module"), m.controls);
	if (matches.length) {
		const g = group(d, "Captured diagnostic evidence");
		matches.forEach((c) => renderEvidence(g, c));
	}
	if (m.code === "CCM") {
		const g = group(d, "Owner setting · recirculation timer");
		add(
			g,
			"p",
			"On an electronic climate panel without the multifilter/air-quality sensor, hold the recirculation button for more than three seconds. Five seconds of flashing confirms the timer is enabled. Repeat to disable it; the lamp stays steady for five seconds. The setting is operated on the panel.",
		);
		link(
			g,
			"Owner’s manual · page 51",
			"https://ldgsvccassets.blob.core.windows.net/pdfs/12b67f5a1e8e699a4eb59335ae8c8f2d8aa7df8e/V70_XC70_owners_manual_MY04_EN_tp6726.pdf#page=54",
		);
	}
	const g = group(d, "Electrical drawings");
	const term = [m.code, m.name].find((t) =>
		parts.some((p) =>
			(p.designation + " " + p.description)
				.toLowerCase()
				.includes(t.toLowerCase()),
		),
	);
	if (term) {
		const b = add(g, "button", "Find matching drawing references", "action");
		b.onclick = () => switchView(0, term);
	} else add(g, "p", "No direct name match in the loaded wiring index.", "sub");
	sourceSection(d, m.source);
}
function renderEvidence(d, c) {
	if (c.identification?.hardware_part_number)
		add(
			d,
			"p",
			"Hardware part number " + c.identification.hardware_part_number,
		);
	if (Array.isArray(c.dtcs))
		add(
			d,
			"p",
			"Reported fault codes: " + (c.dtcs.join(", ") || "none in reply"),
		);
	add(
		d,
		"p",
		"Source " + (c.response_can_id ?? "unreported") + " · " + c.status,
	);
	add(d, "p", "Trace SHA-256 " + c.trace_sha256, "meta");
}
function sessionName(s, i) {
	return s.data.time
		? new Date(s.data.time).toLocaleString()
		: "Snapshot " + (i + 1);
}
function renderSession(d, s, i) {
	const r = s.data;
	add(d, "div", "Saved emissions snapshot", "kicker");
	add(d, "h2", sessionName(s, i));
	add(d, "span", r.status, "badge");
	if (r.error) add(d, "p", r.error);
	for (const [key, label] of [
		["stored", "Stored codes"],
		["pending", "Pending codes"],
	]) {
		const item = r[key];
		const rows = (item.responses ?? []).map((x) => [
			x.source_address,
			x.status,
			Array.isArray(x.dtcs) ? x.dtcs.join(", ") || "None reported" : "—",
		]);
		const g = group(d, label);
		if (rows.length) table(g, ["Source", "Reply", "Codes"], rows);
		else add(g, "p", item.status ?? "Unavailable");
	}
	for (const x of r.readiness.responses ?? []) {
		if (!x.monitors) continue;
		const g = group(d, "Monitor readiness · " + x.source_address);
		add(
			g,
			"p",
			"Check-engine light request " +
				(x.mil_on ? "on" : "off") +
				" · reported count " +
				x.dtc_count,
		);
		table(
			g,
			["Monitor", "State"],
			Object.entries(x.monitors)
				.filter((v) => v[1] !== "unsupported")
				.map((v) => [v[0].replaceAll("_", " "), v[1]]),
		);
	}
	const triggers = r.freeze_frame?.pids?.["02"]?.responses ?? [];
	for (const t of triggers.filter((x) => x.trigger_dtc)) {
		const g = group(d, "Freeze frame · " + t.trigger_dtc);
		const pairs = add(g, "div", null, "pair");
		for (const [pid, label, convert] of [
			["05", "Coolant", (n) => n - 40 + " °C"],
			["0C", "Engine speed", (n) => n / 4 + " rpm"],
			["0D", "Road speed", (n) => n + " km/h"],
			[
				"06",
				"Short fuel trim",
				(n) => (((n - 128) * 100) / 128).toFixed(1) + "%",
			],
			[
				"07",
				"Long fuel trim",
				(n) => (((n - 128) * 100) / 128).toFixed(1) + "%",
			],
		]) {
			const reading = r.freeze_frame.pids[pid]?.responses?.find(
				(x) => x.source_address === t.source_address,
			);
			const hex = reading?.data_hex?.replaceAll(" ", "");
			if (
				hex &&
				new RegExp(pid === "0C" ? "^[a-f0-9]{4}$" : "^[a-f0-9]{2}$", "i").test(
					hex,
				)
			)
				pairs.append(metric(label, convert(parseInt(hex, 16))));
		}
	}
	const g = group(d, "Source file");
	add(g, "p", s.name);
	add(g, "p", "SHA-256 " + s.sha256, "meta");
}
function render() {
	const q = el("query").value.trim().toLowerCase(),
		system = el("system").value;
	let records;
	if (view === 0) records = parts.map((p) => [p.designation, p.description, p]);
	if (view === 1)
		records = modules
			.filter((m) => system === "All systems" || system === m.system)
			.map((m) => [m.code, m.name, m]);
	if (view === 2)
		records = [
			...captures.map((c) => [c.module, "Imported Volvo diagnostic trace", c]),
			...sessions.map((s, i) => ["OBD", sessionName(s, i), s]),
		];
	records = records.filter(([code, label, o]) =>
		[
			code,
			label,
			...(o.reads ?? []),
			...(o.controls ?? []),
			...(o.dtcs ?? []),
			...(o.data?.stored?.responses ?? []).flatMap((x) => x.dtcs ?? []),
			...(o.data?.pending?.responses ?? []).flatMap((x) => x.dtcs ?? []),
		]
			.join(" ")
			.toLowerCase()
			.includes(q),
	);
	const rows = el("rows"),
		d = el("detail");
	rows.replaceChildren();
	d.replaceChildren();
	el("count").textContent =
		records.length +
		" " +
		["component references", "controller references", "diagnostic records"][
			view
		];
	const choose = (i) => {
		selected = i;
		Array.from(rows.children).forEach((b, j) =>
			b.setAttribute("aria-pressed", String(i === j)),
		);
		d.replaceChildren();
		const o = records[i][2];
		if (view === 0) renderPart(d, o);
		else if (view === 1) renderModule(d, o);
		else if (o.data) renderSession(d, o, sessions.indexOf(o));
		else {
			add(d, "div", "Imported diagnostic trace", "kicker");
			add(d, "h2", o.module);
			renderEvidence(d, o);
		}
	};
	records.forEach(([code, name], i) => {
		const b = add(rows, "button", null, "item");
		add(b, "span", code, "code");
		add(b, "span", name, "desc");
		b.onclick = () => choose(i);
	});
	if (records.length) choose(Math.min(selected, records.length - 1));
	else
		add(
			d,
			"p",
			q
				? "No records match this search."
				: view === 0
					? "Supply a local wiring index to browse drawings."
					: "No records supplied.",
			"empty",
		);
	el("foot").textContent = [
		"Electrical designations and drawings come from the selected factory manual.",
		"Catalog functions describe the module. Installed identity requires diagnostic evidence from the vehicle.",
		"Saved captures are historical. An emissions reply address alone does not identify a Volvo controller.",
	][view];
}
el("query").oninput = el("system").onchange = () => {
	selected = 0;
	render();
};
switchView(view);
