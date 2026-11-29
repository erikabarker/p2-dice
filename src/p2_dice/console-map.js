"use strict";
const mapModules = [
	["ECM", 13, 27, "High-speed CAN", "Right engine bay", 218],
	["TCM", 22, 39, "High-speed CAN", "Right engine bay · automatic", 217],
	["BCM", 16, 70, "High-speed CAN", "Left engine bay · brake hydraulic unit", 217],
	["CEM", 30, 75, "Gateway", "Under the left dashboard, beside the steering column", 218],
	["DIM", 37, 61, "Low-speed CAN", "Driver’s instrument cluster", 220],
	["CCM", 38, 42, "Low-speed CAN", "Center stack · climate panel", 215],
	["PDM", 45, 16, "Low-speed CAN", "Right front door switch pack", 215],
	["DDM", 46, 84, "Low-speed CAN", "Left front door switch pack", 215],
	["PSM", 51, 66, "Low-speed CAN", "Beneath the driver’s seat", 218],
	["DEM", 77, 50, "High-speed CAN", "Rear axle · AWD coupling", 219],
	["REM", 87, 73, "Low-speed CAN", "Left cargo quarter near the tailgate", 218],
];

function savedReplay() {
	const batch = data.scan_batches.at(-1);
	if (batch) return batch.data.transactions.map(t => ({
		tag: "Record " + t.request_record, code: t.result?.module,
		text: [t.result?.module, (t.operation ?? "Unknown request").replaceAll("_", " "), t.status].filter(Boolean).join(" · "),
	}));
	const snapshot = sessions.at(-1)?.data;
	if (!snapshot) return [];
	return ["stored", "pending", "readiness"].flatMap(key =>
		(snapshot[key]?.responses ?? []).map(row => ({
			tag: row.source_address,
			text: key + " · " + (Array.isArray(row.dtcs) ? (row.dtcs.join(", ") || "no codes in reply") : row.status),
		})));
}

function renderVehicleOverview(parent) {
	const board = add(parent, "div", null, "vehicle-board");
	const map = add(board, "section", null, "map-console");
	const top = add(map, "div", null, "map-bar");
	add(top, "h2", "Vehicle overview");
	const filter = add(top, "select");
	filter.setAttribute("aria-label", "Highlight network");
	for (const bus of ["All networks", "High-speed CAN", "Low-speed CAN"]) add(filter, "option", bus);
	const drawing = add(map, "div", null, "map-stage");
	add(drawing, "span", "← FRONT", "front-mark");
	const plan = add(drawing, "div", null, "car-plan");
	plan.append(el("plan-image").content.cloneNode(true));
	const ns = "http://www.w3.org/2000/svg";
	const paths = document.createElementNS(ns, "svg");
	paths.setAttribute("viewBox", "0 0 1000 400");
	paths.setAttribute("aria-hidden", "true");
	plan.append(paths);
	const lines = new Map();
	const pins = new Map();
	for (const [code, x, y, bus] of mapModules) {
		if (code !== "CEM") {
			const line = document.createElementNS(ns, "path");
			const trunk = bus === "High-speed CAN" ? 205 : 229;
			line.setAttribute("d", "M300 300 V" + trunk + " H" + (x * 10) + " V" + (y * 4));
			line.setAttribute("class", bus === "High-speed CAN" ? "fast-path" : "body-path");
			paths.append(line);
			lines.set(code, line);
		}
		const pin = add(plan, "button", code, "map-pin");
		const name = modules.find(m => m.code === code).name;
		pin.title = name;
		pin.setAttribute("aria-label", code + " · " + name);
		pin.style.left = x + "%";
		pin.style.top = y + "%";
		if (captures.some(c => c.module === code && c.dtcs?.length)) {
			pin.classList.add("archived-fault");
			pin.title += " · DTC in supplied trace";
		}
		pins.set(code, pin);
	}
	const legend = add(map, "div", null, "map-legend");
	add(legend, "span", "High-speed CAN", "fast-key");
	add(legend, "span", "Low-speed CAN", "body-key");
	add(legend, "small", "Approximate module positions · schematic links");
	const aside = add(board, "aside", null, "map-inspector");
	const detail = add(aside, "div", null, "pin-detail");
	const logHead = add(aside, "div", null, "log-head");
	add(logHead, "h3", "Diagnostic activity");
	const replay = add(logHead, "button", "Replay", "replay");
	const events = savedReplay();
	replay.disabled = !events.length;
	replay.title = events.length ? "Replay the last supplied readout" : "No saved readout to replay";
	const log = add(aside, "ol", null, "event-log");
	log.setAttribute("role", "log");
	log.setAttribute("aria-label", "Workbench events");
	function event(tag, message) {
		const entry = add(log, "li");
		add(entry, "b", tag);
		add(entry, "span", message);
		if (log.childElementCount > 35) log.firstElementChild.remove();
		log.scrollTop = log.scrollHeight;
	}
	function select(code, announce = true) {
		const [, , , bus, location, page] = mapModules.find(row => row[0] === code);
		const index = modules.findIndex(m => m.code === code);
		const module = modules[index];
		for (const [id, pin] of pins) pin.setAttribute("aria-pressed", String(id === code));
		for (const [id, line] of lines) line.classList.toggle("traced", id === code);
		detail.replaceChildren();
		const title = add(detail, "div", null, "pin-title");
		add(title, "strong", code);
		add(title, "span", bus);
		add(detail, "h3", module.name);
		add(detail, "p", location);
		const evidence = captures.filter(c => c.module === code);
		add(detail, "small", evidence.length ? "Recorded Volvo reply" : "Factory location · identity unverified");
		if (evidence.some(c => c.dtcs?.length)) add(detail, "small", "Fault code in saved trace", "fault-text");
		const actions = add(detail, "div", null, "pin-actions");
		const open = add(actions, "button", "Inspect module →");
		open.onclick = () => { switchView(1, "", index); el("detail").setAttribute("tabindex","-1"); el("detail").focus(); };
		if (wiring?.source?.sha256 === "71f682c85282e8e802e6f16638134b90b791503978912261d61daf853ecf8b12")
			link(actions, "Drawing " + page, (wiring.source.local_url ?? wiring.source.url).split("#")[0] + "#page=" + page);
		if (announce) event("VIEW", code + " · " + location);
	}
	for (const [code, pin] of pins) pin.onclick = () => select(code);
	filter.onchange = () => {
		for (const [code,,,bus] of mapModules) {
			const show = filter.value === "All networks" || bus === "Gateway" || bus === filter.value;
			pins.get(code).hidden = !show;
			lines.get(code)?.classList.toggle("filtered", !show);
		}
		const chosen = [...pins.values()].find(pin => pin.getAttribute("aria-pressed") === "true");
		if (chosen.hidden) select("CEM", false);
		event("FILTER", filter.value);
	};
	replay.onclick = () => {
		let index = 0;
		replay.disabled = true;
		event("REPLAY", "Saved readout · display playback");
		function step() {
			if (view !== 5 || !board.isConnected) return;
			const record = events[index++];
			event(record.tag, record.text);
			const pin = pins.get(record.code);
			if (pin && !pin.hidden) {
				pin.classList.add("replaying");
				setTimeout(() => pin.classList.remove("replaying"), 480);
			}
			if (index < events.length) setTimeout(step, 570);
			else { replay.disabled = false; event("END", "Playback complete"); }
		}
		step();
	};
	event("ARCHIVE", sessions.length + " emissions snapshots · " + data.scan_batches.length + " Volvo trace files");
	select("CEM", false);
}
