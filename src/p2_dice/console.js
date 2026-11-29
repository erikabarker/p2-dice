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
const views = [
	"Electrical index",
	"Controllers",
	"Diagnostic records",
	"Drawing sheets",
	"Repair findings",
	"Vehicle network",
	"Trip efficiency",
];
let view = 1,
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
for (const i of [5, 6, 1, 0, 3, 2, 4]) {
	const b = add(el("nav"), "button", views[i]);
	b.dataset.view = String(i);
	b.onclick = () => switchView(i);
}
for (const system of ["All systems", ...new Set(modules.map((m) => m.system))])
	add(el("system"), "option", system);
function switchView(i, q = "", initialSelection = 0) {
	view = i;
	selected = initialSelection;
	el("query").value = q;
	el("system").selectedIndex = 0;
	el("system").hidden = i !== 1;
	el("query").placeholder = [
		"Search designation or component name",
		"Search controller, reading or function",
		"Search saved diagnostic records",
		"Search drawing title or PDF page",
		"Search fault code or reporting source",
	][i];
	Array.from(el("nav").children).forEach((b) =>
		b.setAttribute("aria-pressed", String(i) === b.dataset.view),
	);
	const overview = i === 5 || i === 6;
	el("network").hidden = !overview;
	document.querySelector(".controls").hidden = overview;
	document.querySelector(".split").hidden = overview;
	if (overview) {
		el("network").setAttribute("aria-label", views[i]);
		if (i === 5) renderNetwork();
		else renderTrips();
		return;
	}
	render();
}
function renderNetwork() {
	const panel = el("network");
	panel.replaceChildren();
	renderVehicleOverview(panel);
	const count = new Set(captures.map((record) => record.module)).size;
	add(panel, "h2", "Saved vehicle evidence");
	add(panel, "p", count + " controllers with Volvo-specific replies in the supplied traces.", "sub");
	if (captures.length) table(panel, ["Controller", "Hardware number", "Decoded fault codes"], captures.map(record =>
		[record.module, record.identification?.hardware_part_number ?? "Not read",
			Array.isArray(record.dtcs) ? record.dtcs.join(", ") || "None reported" : "Not read"]));
	const observed = new Set(sessions.flatMap(({data: s}) =>
		["stored", "pending", "readiness"].flatMap(key => (s[key]?.responses ?? [])
			.filter(row => row.status === "replied").map(row => row.source_address))));
	if (observed.size)
		add(panel, "p", "Emissions responders in archived scans: " + [...observed].sort().join(", ") + ". Their Volvo module identities are unverified.", "sub");
	for (const capture of data.discoveries.toReversed()) {
		const section = group(panel, "Parked OBD capability check");
		add(section, "p", "Recorded " + capture.data.time + " · " + capture.data.status);
		const labels = {advertised: "Advertised", not_advertised: "Not advertised", unknown: "Unknown"};
		table(section, ["Source", ...Object.values(data.signal_names)], capture.data.sources.map(row =>
			[row.source_address, ...Object.keys(data.signal_names).map(key => labels[row.signals[key]])]));
		if (capture.data.error) add(section, "p", capture.data.error);
		add(section, "p", "An advertised signal still needs a successful measurement.", "sub");
		link(section, "Open original report", capture.source_uri);
	}
	for (const scan of data.scan_batches) {
		const section = group(panel, "Recorded Volvo readout · " + scan.name);
		const rows = scan.data.transactions.map(t => [
			t.request_record, t.operation ?? "Unrecognized request", t.status, t.result?.module ?? "—",
		]);
		if (rows.length) table(section, ["Record", "Operation", "Outcome", "Module"], rows);
		else add(section, "p", "No diagnostic request in this excerpt.");
		link(section, "Open source trace", scan.source_uri);
	}
	add(panel, "h2", "Factory network reference", "catalog-heading");
	add(panel, "p", "2004 V70/XC70 · equipment varies by configuration", "sub");
	const lanes = [
		["Network gateway", ["CEM"]],
		["High-speed CAN", ["ECM", "TCM", "BCM", "DEM", "SAS"]],
		["Low-speed CAN", ["UEM", "CCM", "DIM", "REM", "SWM", "SRS", "DDM", "PDM", "PSM", "AUM", "PHM", "AEM", "RTI"]],
		["Local signals", ["GSM", "LSM", "SRM"]],
	];
	const notes = {
		CEM: "Connects both CAN networks", TCM: "Automatic", DEM: "AWD", SAS: "DSTC",
		GSM: "To transmission module", LSM: "To central module", SRM: "To upper module",
	};
	for (const [title, codes] of lanes) {
		const lane = add(panel, "section", null, "network-lane");
		add(lane, "h3", title);
		const nodes = add(lane, "div", null, "network-nodes");
		for (const code of codes) {
			const index = modules.findIndex((module) => module.code === code);
			const module = modules[index];
			const button = add(nodes, "button", null, "network-node");
			add(button, "strong", code);
			add(button, "span", module.name);
			if (notes[code]) add(button, "small", notes[code]);
			if (captures.some((record) => record.module === code))
				add(button, "small", "Reply in supplied trace", "observed");
			button.onclick = () => {
				switchView(1, "", index);
				el("detail").setAttribute("tabindex", "-1");
				el("detail").focus();
			};
		}
	}
	el("foot").textContent = "Volvo TP 3971202 · V70/XC70 communication sheets, PDF pages 47 and 96. Equipment varies by vehicle. Select a controller for its functions and sources.";
	if (wiring?.source?.sha256 === "71f682c85282e8e802e6f16638134b90b791503978912261d61daf853ecf8b12") {
		const pages = add(panel, "div", null, "pages");
		const manual = wiring.source.local_url ?? wiring.source.url;
		for (const page of [47, 96]) link(pages, "Network drawing · " + page, manual.split("#")[0] + "#page=" + page);
	}
}
function renderTrips() {
	const panel = el("network");
	panel.replaceChildren();
	add(panel, "h2", "Trip efficiency");
	const tripSection = group(panel, "Driving logs");
	if (data.trips.length) {
		const format = (value, digits) =>
			Number.isFinite(value) ? value.toFixed(digits) : "Unavailable";
		table(tripSection, ["Log", "Recorded mi", "Observed fuel (L)", "Fuel coverage¹", "US MPG", "Stopped min", "Fuel while stopped (L)", "Skipped s"],
			data.trips.map(({name, summary: s}) => [
				name, format(s.distance_km == null ? null : s.distance_km / 1.609344, 2),
				format(s.fuel_l, 3), format(100 * s.fuel_covered_s / (s.covered_s + s.skipped_s), 0) + "%", format(s.us_mpg, 1),
				format(s.idle_s == null ? null : s.idle_s / 60, 1), format(s.idle_fuel_l, 3), format(s.skipped_s, 1),
			]));
		add(tripSection, "p", "¹ Share of logged time with paired speed and fuel data. Incomplete recordings have no trip MPG.", "sub");
	} else add(tripSection, "p", "No driving logs in this archive. Add a telemetry CSV with --trip.");
	const receipts = group(panel, "Fuel receipts");
	if (data.fills.length) {
		table(receipts, ["From mile", "To mile", "US gal", "US MPG"],
			data.fills.map((f) => [f.start_mi, f.end_mi, f.us_gallons.toFixed(3), f.us_mpg.toFixed(1)]));
	} else add(receipts, "p", "Two full fills with every intervening purchase recorded establish the first measured interval. Import receipts with --fills.");
	el("foot").textContent = "Driving logs cover recorded intervals. Fuel receipts cover all travel between full fills, including city driving.";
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
	add(d, "h2", p.description || "Component " + p.designation);
	add(d, "span", "Factory electrical reference", "badge");
	const g = group(d, "Manual references");
	const descriptions = new Map(
		(wiring.page_catalog ?? []).map((row) => [row.page, row]),
	);
	const href = (wiring.source.local_url ?? wiring.source.url).split("#")[0];
	const bar = add(g, "div", null, "pages");
	const order = [
		...new Set([
			...(p.schematic_pages ?? []),
			...(p.location_pages ?? []),
			...p.pages,
		]),
	];
	for (const page of order) {
		const row = descriptions.get(page);
		const kind =
			{
				schematic: "Schematic",
				component_location: "Location",
				reference: "Reference",
			}[row?.kind] ?? "PDF";
		const a = link(bar, kind + " · " + page, href + "#page=" + page);
		if (row?.title) a.title = row.title;
	}
	add(g, "p", wiring.source.title, "sub");
	add(
		g,
		"p",
		"The manual covers multiple models and equipment variants. Check the heading on each drawing for applicability.",
		"sub",
	);
	previewDrawing(d, wiring.source, order);
	const f = group(d, "Source file");
	add(f, "p", wiring.source.page_count + " PDF pages");
	add(f, "p", "SHA-256 " + wiring.source.sha256, "meta");
}
function renderSheet(d, p) {
	add(d, "div", "PDF page " + p.page, "kicker");
	add(d, "h2", p.title || "Factory drawing");
	const href = (wiring.source.local_url ?? wiring.source.url).split("#")[0];
	link(d, "Open PDF page " + p.page, href + "#page=" + p.page);
	const matches = parts.filter((c) => c.pages.includes(p.page));
	if (matches.length) {
		const g = group(d, "Component callouts on this sheet"),
			bar = add(g, "div", null, "pages");
		for (const c of matches) {
			const btn = add(
				bar,
				"button",
				c.designation + (c.description ? " · " + c.description : ""),
				"action",
			);
			btn.onclick = () => switchView(0, c.designation);
		}
	}
	previewDrawing(d, wiring.source, [p.page]);
}
function moduleDrawings(parent, module) {
	if (
		wiring?.source?.sha256 !==
		"71f682c85282e8e802e6f16638134b90b791503978912261d61daf853ecf8b12"
	)
		return;
	const matches = parts.filter((part) =>
		part.xc70_legend_codes?.includes(module.code) ?? part.descriptions?.some(
			(definition) =>
				definition.pages.includes(40) &&
				definition.text
					.toUpperCase()
					.split(/[^A-Z0-9]+/)
					.includes(module.code),
		),
	);
	const g = group(parent, "Factory circuit references");
	if (!matches.length) {
		add(
			g,
			"p",
			"No matching designation in the V70/XC70 controller legend.",
			"sub",
		);
		return;
	}
	const href = (wiring.source.local_url ?? wiring.source.url).split("#")[0];
	const bar = add(g, "div", null, "pages");
	for (const part of matches) {
		const b = add(bar, "button", "Component " + part.designation, "action");
		b.onclick = () => switchView(0, part.designation);
	}
	const schematic = new Set(matches.flatMap((p) => p.schematic_pages));
	const dedicated = {
		CEM: 43,
		REM: 45,
		DEM: 124,
		BCM: 125,
		CCM: 139,
		TCM: 121,
	}[module.code];
	if (dedicated && schematic.has(dedicated))
		link(bar, "Circuit · " + dedicated, href + "#page=" + dedicated);
	for (const page of [47, 96])
		if (schematic.has(page))
			link(bar, "Data communication · " + page, href + "#page=" + page);
	link(bar, "Controller legend · 40", href + "#page=40");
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
	moduleDrawings(d, m);
	add(group(d, "Applicability"), "p", m.qualification);
	const cap = m.capability;
	const available = group(d, "Available in this Mac app");
	if (cap.app_reads.length) bullets(available, cap.app_reads);
	else add(available, "p", "A named diagnostic read for this controller has yet to be implemented.");
	for (const [key, title] of [["owner_preferences", "Documented settings"], ["experiments", "Efficiency experiments"], ["maintenance", "Maintenance checks"]]) {
		if (!cap[key].length) continue;
		const section = group(d, title);
		for (const item of cap[key]) {
			add(section, "h4", item.title);
			add(section, "p", item.detail);
			if (safeURL(item.source)) link(section, "Technical reference", item.source);
		}
	}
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
function compareMonitors(d, earlier, current) {
	const changed = [];
	for (const now of current.readiness.responses ?? []) {
		const old = earlier.readiness.responses.find(
			(x) => x.source_address === now.source_address && x.monitors,
		);
		if (!old?.monitors || !now.monitors) continue;
		for (const [name, after] of Object.entries(now.monitors)) {
			const before = old.monitors[name];
			if (before && before !== after)
				changed.push([
					now.source_address,
					name.replaceAll("_", " "),
					before,
					after,
				]);
		}
	}
	if (changed.length)
		table(
			group(d, "Monitor changes since preceding supplied snapshot"),
			["Source", "Monitor", "Earlier", "Selected"],
			changed,
		);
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
				(x) => x.source_address === t.source_address && x.data_hex,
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
	if (i > 0) compareMonitors(d, sessions[i - 1].data, r);
	const g = group(d, "Source file");
	link(g, s.name, s.source_uri);
	add(g, "p", "SHA-256 " + s.sha256, "meta");
}
function renderEvap(d, finding) {
	add(d, "div", "P0456 · Source " + finding.source, "kicker");
	add(d, "h2", "Small fuel-vapor leak");
	const last = finding.history.at(-1);
	const bothAbsent = last.stored === "absent" && last.pending === "absent";
	let headline = "Evidence is incomplete";
	let next = "Read stored codes, pending codes and EVAP readiness from this source again.";
	if (last.stored === "present" || last.pending === "present") {
		headline = "P0456 reported";
		next = "Inspect the cap sealing surface and accessible vapor-hose connections. If the cause is unclear, an EVAP smoke test can pinpoint an escaping seal or hose before a part is ordered.";
	} else if (bothAbsent && last.readiness === "incomplete") {
		headline = "Waiting for the EVAP self-test";
		next = "Read again after ordinary driving and parking. A documented recurring leak or persistent refueling symptom can be investigated while the monitor is incomplete.";
	} else if (bothAbsent && last.readiness === "complete") {
		headline = "EVAP monitor complete · P0456 absent";
		next = "Record this check and watch for recurrence. A completed monitor is one observation of an intermittent leak.";
	}
	add(d, "h3", headline);
	add(d, "p", next);
	const records = group(d, "Evidence in supplied order");
	table(records, ["Record", "Stored P0456", "Pending P0456", "EVAP monitor"],
		finding.history.map((r) => [sessionName(sessions[r.session], r.session), r.stored, r.pending, r.readiness]));
	const explanation = group(d, "What the car measures");
	add(explanation, "p", "Volvo describes an electric air pump that checks the fuel-vapor system after shutdown. The engine controller compares pump current against a reference. A small leak can trigger this code without identifying the leaking part.");
	add(explanation, "p", "The leak-detection air pump and the pump supplying fuel to the engine do different jobs. A fuel-delivery diagnosis needs its own pressure or electrical evidence.");
	link(explanation, "Volvo monitor description · pages 9–13", "https://cdn.volvotechinfo.com/resources/mode06/MY04-05B5254TB5244TB6294TS-S60VXC70XC90.pdf#page=9");
	const inspection = add(d, "details");
	add(inspection, "summary", "What would justify a repair?");
	bullets(inspection, [
		"Visible grit on the cap’s sealing surface: wipe it away with a clean lint-free cloth, refit the cap and check the next completed monitor.",
		"Visible smoke escaping at a vapor-line connection during an EVAP leak test: repair the identified joint, then repeat the leak test.",
		"A suspected fuel-delivery fault: compare measured fuel pressure with the engine specification before choosing a fuel pump or sensor.",
	]);
}
function render() {
	const q = el("query").value.trim().toLowerCase(),
		system = el("system").value;
	let records;
	if (view === 0)
		records = parts.map((p) => [
			p.designation,
			p.description || "Unnamed drawing callout",
			p,
		]);
	if (view === 1)
		records = modules
			.filter((m) => system === "All systems" || system === m.system)
			.map((m) => [m.code, m.name, m]);
	if (view === 2)
		records = [
			...captures.map((c) => [c.module, "Imported Volvo diagnostic trace", c]),
			...sessions.map((s, i) => ["OBD", sessionName(s, i), s]),
		];
	if (view === 3)
		records = (wiring?.page_catalog ?? [])
			.filter((p) => p.kind === "schematic" || p.kind === "component_location")
			.map((p) => [String(p.page), p.title || "Untitled sheet", p]);
	if (view === 4)
		records = data.evap_followup.map((f) => ["P0456", "Fuel-vapor leak · " + f.source, f]);
	records = records.filter(([code, label, o]) =>
		[
			code,
			label,
			...(o.descriptions ?? []).map((r) => r.text),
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
		[
			"component references",
			"controller references",
			"diagnostic records",
			"drawing sheets",
			"repair findings",
		][view];
	const choose = (i) => {
		selected = i;
		Array.from(rows.children).forEach((b, j) =>
			b.setAttribute("aria-pressed", String(i === j)),
		);
		d.replaceChildren();
		const o = records[i][2];
		if (view === 0) renderPart(d, o);
		else if (view === 1) renderModule(d, o);
		else if (view === 3) renderSheet(d, o);
		else if (view === 4) renderEvap(d, o);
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
					: view === 4
						? "No P0456 finding in the supplied stored or pending replies."
					: "No records supplied.",
			"empty",
		);
	el("foot").textContent = [
		"Electrical designations and drawings come from the selected factory manual.",
		"Catalog functions describe the module. Installed identity requires diagnostic evidence from the vehicle.",
		"Saved captures are historical. An emissions reply address alone does not identify a Volvo controller.",
		"Page numbers follow the PDF viewer. Model and equipment headings on each sheet determine applicability.",
		"Findings follow the reporting controller through the supplied snapshots. Unknown means the record lacks a consistent answer.",
	][view];
}
el("query").oninput = el("system").onchange = () => {
	selected = 0;
	render();
};
switchView(location.hash === "#repair" ? 4 : location.hash === "#trips" ? 6 : 5);
