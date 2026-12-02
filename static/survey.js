"use strict";

const element = id => document.getElementById(id);
const state = { workspaces: [], captures: [], survey: null, current: null, spots: [], tools: {}, points: [], pixel: null, results: [], visibleResults: null, active: null, tab: "measure", batch: null };
const labels = {
  minimum_cover:"Required coverage", min_coverage:"Required scale support",
  minimum_support:"Required image support", blue_trace_threshold:"Blue trace-cue threshold",
  half_width_mm:"Sample half-width (mm)", spacing_mm:"Station spacing (mm)",
  min_change:"Minimum crossing contrast", shift_x:"Horizontal shift (px)", shift_y:"Vertical shift (px)",
  second_shift_x:"Second photo horizontal shift (px)", second_shift_y:"Second photo vertical shift (px)",
  overlap_difference:"Overlap light difference", dark_limit:"Maximum groove light",
  datum_span_mm:"Datum span (mm)", level_tolerance_mm:"Allowed repeat difference (mm)",
  read_tolerance_mm:"Native reading uncertainty (mm)", rear_coordinates:"Corrected rear coordinates",
  front_intercept_mm:"Apparent position on the front ruler (mm)", rear_x_mm:"Corrected rear x (mm)",
  ruler_tick_step_mm:"Marked ruler interval (mm)",
  hole_floor:"Opening light floor", pressure_dark:"Dark contact code", min_contact_px:"Minimum contact (px)",
  code_delta:"Reportable code difference", minimum_pair_support:"Minimum common support",
  gap_ceiling:"Dark gap light threshold",
  cell_px:"Section cell size (px)", rim_px:"Optical border width (px)", minimum_light:"Minimum original light",
  descriptor:"Image cue", radius:"Sampling radius (px)", gain_limit:"Maximum channel gain",
  max_conflict:"Maximum luminance difference", delta_light:"Luminance change limit",
  footprint_px:"Search footprint (px)", minimum_pixels:"Minimum pixels", reference_area_mm2:"Known area (mm²)",
  magenta_floor:"Copper tone colour cue", cyan_floor:"Cyan contrast", threshold_margin:"Cue ambiguity",
  minimum_clearance_mm:"Minimum image margin (mm)", maximum_blue_trace_cue:"Maximum blue trace cue",
};
const palettes = {
  relief:"linear-gradient(90deg,#1a2632,#315856,#769071,#d2bd83,#fcf0ca)",
  icefire:"linear-gradient(90deg,#0a2953,#61b4de,#f5f6f1,#bb3a45,#5b0a21)",
  gray:"linear-gradient(90deg,#161719,#f8f8f8)",
  moss:"linear-gradient(90deg,#0a181a,#167053,#abc069,#f9efa7)",
};
const tabs = ["measure", "results", "exchange"];
const mirrorSteps = {
  "paper-register": {role:"sheet", description:"Check the printed ruler against a held-out original tick."},
  "mirror-footprint": {role:"gauge", description:"Read the outside mirror base from its photographed gauge."},
  "ray-walk": {role:"target", description:"Mark two artwork points to see where the reflected rays reach paper."},
  "layout-coverage": {role:"target", description:"See which artwork has an unobstructed optical path onto the sheet."},
  "press-sheet": {role:"target", description:"Generate the 1:1 paper artwork for this stationary camera and mirror."},
  "mirror-proof": {role:"target", description:"Preview the reflected appearance of the printed design."},
  "print-provenance": {role:"target", description:"Resolve sheet positions to the actual artwork pixels used for printing."},
  "native-reflection": {role:"mirror", description:"Click the mirror photograph to read its RGB and reflected paper point."},
  "reflection-receipt": {role:"return", description:"Compare actual reflected camera pixels with the registered print design."},
  "reflection-review": {role:"mirror", description:"Compare two native camera originals on one real sheet grid."},
};
const artifactNames = {
  "print.png":"Print PNG", "print.pdf":"Actual-size PDF", "reflection.png":"Reflected preview PNG",
  "receipt.png":"Observed proof PNG", "paper-comparison.png":"Paper comparison PNG",
};
let previewURL = null;
const modelFields = [
  ["mirror", "radius_mm", "Mirror radius (mm)", 30], ["mirror", "height_mm", "Mirror height (mm)",80],
  ["mirror", "center_x_mm", "Mirror centre X (mm)",0], ["mirror", "center_y_mm", "Mirror centre Y (mm)",0],
  ["sheet", "left_mm", "Paper left (mm)",-122.25], ["sheet", "top_mm", "Paper top (mm)",-201.25],
  ["sheet", "width_mm", "Paper width (mm)",244.5], ["sheet", "height_mm", "Paper height (mm)",206.5],
  ["design_camera", "focal_mm", "Design focal length (mm)",134.3317],
  ["design_camera", "image_width_mm", "Design field width (mm)",29],
  ["design_camera", "image_height_mm", "Design field height (mm)",26],
];


const fetchJSON = async (url, opts = {}) => {
  const response = await fetch(url, opts);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The request did not complete.");
  return data;
};
const json = (body, method = "POST") => ({ method, headers: {"Content-Type":"application/json"}, body: JSON.stringify(body) });
const capURL = (id, suffix) => "/api/captures/" + id + "/" + suffix;
const resURL = (id, suffix = "") => "/api/results/" + id + (suffix ? "/" + suffix : "");
const surveyURL = (suffix = "") => "/api/workspaces/" + state.survey.id + (suffix ? "/" + suffix : "");
const operation = () => element("operation").value;
const op = () => state.tools[operation()];
const make = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
};
const itemLabel = (key) => labels[key] || key.replaceAll("_", " ");
const valueLabel = value => value === null || value === undefined ? "—" : typeof value === "boolean" ? (value ? "Yes" : "No") : typeof value === "object" ? JSON.stringify(value) : String(value);
const err = error => notice(error.message, true);

function notice(value, error = false) {
  element("notice").textContent = value;
  element("notice").classList.toggle("error", error);
}
function longDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? String(value) : date.toLocaleString([], {hour12:false});
}
function option(value, title) {
  const item = make("option", title);
  item.value = value;
  return item;
}
function settings(values) {
  return new URLSearchParams(values).toString();
}
function setTools(tools) {
  state.tools = tools;
  const groups = new Map();
  const options = [];
  for (const [id, tool] of Object.entries(tools)) {
    if (!groups.has(tool.group)) {
      const group = make("optgroup");
      group.label = tool.group;
      groups.set(tool.group, group);
      options.push(group);
    }
    groups.get(tool.group).append(option(id, tool.title));
  }
  const selector = element("operation");
  selector.replaceChildren(...options);
  selector.value = "press-sheet";
}
async function listSurveys() {
  const data = await fetchJSON("/api/workspaces");
  state.workspaces = data.workspaces;
  const picker = element("survey-select");
  picker.replaceChildren(option("", "Choose a studio"), ...data.workspaces.map(item => option(item.id, item.title)));
  if (state.survey) picker.value = state.survey.id;
}
async function loadSurvey(id, selected) {
  const data = await fetchJSON("/api/workspaces/" + id);
  state.survey = data.workspace;
  state.captures = data.captures;
  state.current = null;
  state.active = null;
  state.visibleResults = null;
  state.results = [];
  state.spots = [];
  element("findings-filter").reset();
  element("filter-count").hidden = true;
  element("capture-history").open = false;
  element("capture-history-list").replaceChildren();
  element("survey-select").value = id;
  element("survey-title").textContent = data.workspace.title;
  element("survey-location").textContent = data.workspace.location || "Local mirror studio";
  element("upload-capture").disabled = false;
  element("saved-detail").hidden = true;
  resetMarks();
  paintCaptures();
  if (state.captures.length) {
    await selectCapture(state.captures.find(item => item.id === selected) || state.captures[0]);
  } else {
    element("download-native-photo").hidden = true;
    element("download-native-mask").hidden = true;
    element("figure").hidden = true;
    element("empty-view").hidden = false;
    element("capture-name").textContent = "Original artwork or camera image";
    element("capture-info").textContent = "Import an artwork or camera original.";
    updateFields();
  }
  await listFindings();
  updateFields();
  remember();
}
function remember() {
  if (state.survey) localStorage.setItem("mirrordesk-last", JSON.stringify({survey:state.survey.id,capture:state.current?.id}));
}
function paintCaptures() {
  const current = state.current?.id;
  const list = state.captures.map(item => {
    const button = make("button", undefined, "capture-button");
    button.type = "button";
    button.setAttribute("aria-pressed", String(item.id === current));
    const preview = make("img");
    preview.alt = "";
    preview.loading = "lazy";
    preview.src = capURL(item.id, "view.png") + "?view=original";
    const desc = make("span");
    const name = make("strong", item.measurement.name);
    const timestamp = make("small", item.measurement.captured_at.substring(11,16) + " UTC · " + item.width + "×" + item.height);
    desc.append(name, timestamp);
    button.append(preview, desc);
    button.addEventListener("click", () => selectCapture(item).catch(err));
    return button;
  });
  element("capture-list").replaceChildren(...list);
}
async function selectCapture(item) {
  state.current = item;
  resetMarks();
  paintCaptures();
  element("capture-name").textContent = item.measurement.name;
  const stock = item.measurement.specimen_kind === "unrecorded" ? "" : " · " + item.measurement.specimen_kind;
  const light = (item.measurement.light_mode === "unrecorded" ? "" : " · " + item.measurement.light_mode) + stock;
  element("capture-info").textContent = longDate(item.measurement.captured_at) + light + " · " + item.measurement.mm_per_pixel + " mm/px · " + Math.round(item.valid_fraction * 100) + "% valid" + (item.measurement.synthetic ? " · Synthetic exercise" : "");

  element("empty-view").hidden = true;
  element("figure").hidden = false;
  updateFields();
  showTab("measure");
  await Promise.all([paintView(), listSpots()]);
  remember();
}
async function paintView() {
  const item = state.current;
  if (!item) return;
  element("download-native-photo").href = capURL(item.id,"original");
  element("download-native-mask").href = capURL(item.id,"original?kind=mask");
  element("download-native-mask").hidden = !item.measurement.support_sha256;
  element("download-native-photo").hidden = false;
  const view = element("view-style").value;
  const palette = element("palette").value;
  const response = await fetch(capURL(item.id,"view.png") + "?" + settings({view,palette}));
  if (!response.ok) throw new Error("The selected frame could not be displayed.");
  const blob = await response.blob();
  if (state.current?.id !== item.id || view !== element("view-style").value || palette !== element("palette").value) return;
  const image = element("capture-image");
  const fresh = URL.createObjectURL(blob);
  if (image.dataset.blob) URL.revokeObjectURL(image.dataset.blob);
  image.dataset.blob = fresh;
  image.src = fresh;
  const lower = response.headers.get("X-Display-Lower"), upper = response.headers.get("X-Display-Upper");
  element("scale-left").textContent = lower === null ? (view === "support" ? "Detector support" : "Original image") : lower + " luminance";
  element("scale-right").textContent = upper === null ? "" : upper;
  element("gradient").hidden = lower === null;
  element("gradient").style.background = palettes[palette];
  drawOverlay();
}
function resetMarks() {
  state.points = [];
  state.pixel = null;
  element("clear-marks").disabled = true;
  element("save-spot").disabled = true;
  element("point-reading").textContent = "";
  element("marks-status").textContent = "";
  drawOverlay();
}
function drawOverlay() {
  const canvas = element("overlay");
  const active = state.current;
  if (!active) return;
  canvas.width = active.width;
  canvas.height = active.height;
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (!state.points.length) return;
  const coords = state.points;
  context.strokeStyle = "#ecf4c2";
  context.fillStyle = "#e9d48d55";
  context.lineWidth = Math.max(1, canvas.width / 450);
  context.beginPath();
  context.moveTo(coords[0][0], coords[0][1]);
  for (const [x,y] of coords.slice(1)) context.lineTo(x,y);
  if (op()?.drawing === "polygon" && coords.length >= 3) {
    context.closePath();
    context.fill();
  }
  context.stroke();
  for (const [x,y] of coords) {
    context.fillStyle = "#faeec7";
    context.beginPath();
    context.arc(x,y,Math.max(2,canvas.width / 200),0,2*Math.PI);
    context.fill();
  }
}
function pointer(event) {
  const bounds = element("overlay").getBoundingClientRect();
  const item = state.current;
  if (!item || !bounds.width || !bounds.height) return null;
  const x = Math.max(0, Math.min(item.width - 1, Math.floor((event.clientX - bounds.left) * item.width / bounds.width)));
  const y = Math.max(0, Math.min(item.height - 1, Math.floor((event.clientY - bounds.top) * item.height / bounds.height)));
  return [x,y];
}
async function pick(event) {
  const item = state.current;
  const mark = pointer(event);
  if (!mark || !item) return;
  state.pixel = mark;
  if (op().drawing !== "none") {
    if ((op().drawing === "pair" && state.points.length === 2) || op().drawing === "point") state.points = [];
    if (state.points.length < 24) state.points.push(mark);
    element("clear-marks").disabled = !state.points.length;
    element("marks-status").textContent = state.points.length + (state.points.length === 1 ? " mark" : " marks");
    drawOverlay();
  }
  await readNativePoint(item,mark);
}
async function readNativePoint(item,mark) {
  const observed = await fetchJSON(capURL(item.id,"read") + "?" + settings({x:mark[0],y:mark[1]}));
  if (state.current?.id !== item.id || state.pixel !== mark) return;
  element("point-reading").textContent = "Pixel " + mark.join(", ") + " · " + (observed.centre_rgb === null ? "Unmeasured" : "RGB " + observed.centre_rgb.join(" / "));
  element("save-spot").disabled = !observed.valid;
}
async function listSpots() {
  const item = state.current;
  if (!item) {
    element("spots").replaceChildren();
    return;
  }
  const data = await fetchJSON(capURL(item.id,"spots"));
  if (state.current?.id !== item.id) return;
  state.spots = data.spots;
  const sheet = element("spot-contact");
  sheet.hidden = !state.spots.length;
  sheet.href = capURL(item.id,"spot-sheet.png");
  element("spots").replaceChildren(...data.spots.map(spot => {
    const marker = make("div", spot.title, "spot-item");
    marker.append(make("small", spot.x + ", " + spot.y + " · " + "RGB " + valueLabel(spot.observed.median_rgb)));
    return marker;
  }));
}
function configureField(key, initial) {
  const label = make("label", itemLabel(key), "field");
  const options = {descriptor:["blue_trace","copper_tone","shade"], model:["translation","rigid","affine"], palette:Object.keys(palettes)};
  const entry = options[key] ? make("select") : make("input");
  if (options[key]) entry.append(...options[key].map(value => option(value,value)));
  if (typeof initial === "number") {
    entry.type = "number";
    entry.step = "any";
  }
  entry.value = initial;
  entry.dataset.parameter = key;
  label.append(entry);
  return label;
}
function updateFields() {
  const tool = op();
  if (!tool) return;
  const instructions = {
    polygon:"Click three or more vertices to draw a measurement area. No marks selects the full frame.",
    line:"Click along the trace to add vertices. No marks uses the suggested line.",
    pair:"Click the two required locations on the image.",
    point:"Choose the measured source pixel.",
    none:"Click a pixel for a RGB reading.",
  };
  const step = mirrorSteps[operation()];
  element("drawing-instructions").textContent = step?.description || instructions[tool.drawing];
  element("model-controls").hidden = !step || ["paper-register","mirror-footprint"].includes(operation());
  if (!element("mirror-geometry").childElementCount) {
    for (const [section, key, title, placeholder] of modelFields) {
      const label = make("label", title);
      const entry = make("input");
      entry.type = "number";
      entry.step = "any";
      entry.placeholder = placeholder;
      entry.dataset.modelSection = section;
      entry.dataset.modelKey = key;
      label.append(entry);
      element("mirror-geometry").append(label);
    }
  }
  element("studio-preview").hidden = true;
  element("parameter-fields").replaceChildren(...Object.entries(tool.defaults).map(([field, value]) => configureField(field,value)));
  element("advanced").value = "";
  const examples = {
    "layout-coverage":{sheet:{left_mm:-93,width_mm:186}},
    "reflection-receipt":{observation_camera:{eye_mm:[9,-143,109]}, live_sheet:{dx_mm:2.5,dy_mm:-3}},
    "reflection-review":{reference_camera:{eye_mm:[0,-145,106]}, observation_camera:{eye_mm:[9,-143,109]}, live_sheet:{dx_mm:2.5,dy_mm:-3}},
  };
  element("advanced").placeholder = JSON.stringify(examples[operation()] || {});
  configureControlPatches(state.current?.measurement.synthetic && examples[operation()]);
  const others = state.captures.filter(item => item.id !== state.current?.id);
  const extra = element("other-captures");
  extra.replaceChildren();
  const roles = operation() === "reflection-review" ? [["Repeat photograph","return"],["Original artwork","target"]] :
                operation() === "reflection-receipt" ? [["Original artwork","target"]] : [["Second capture",null]];
  for (let k = 1; k < tool.maximum; k++) {
    const [name,role] = roles[k-1];
    const label = make("label",name);
    const choice = make("select");
    choice.className = "linked-capture";
    choice.id = k === 1 ? "secondary" : "third-capture";
    choice.append(option("","Choose a capture"), ...others.map(x => option(x.id,x.measurement.name)));
    const suggested = state.current?.measurement.synthetic ? others.find(x => x.measurement.specimen_kind === role) : null;
    if (suggested) choice.value = suggested.id;
    label.append(choice);
    extra.append(label);
  }
  element("preview").disabled = !state.current;
  element("save").disabled = !state.current;
  element("analysis-result").hidden = true;
}
function configureControlPatches(example) {
  const container = element("control-patches");
  container.replaceChildren();
  container.hidden = !example;
  if (!example) return;
  const demo = make("button", "Load exercise positions");
  demo.type = "button";
  demo.addEventListener("click", () => {
    element("advanced").value = JSON.stringify(example,null,2);
    element("clear-marks").click();
    notice("Exercise positions loaded.");
  });
  container.append(demo);
}

function inputForMeasurement(save) {
  const selected = state.current;
  const tool = op();
  if (!selected) throw new Error("Choose a capture first.");
  const captures = [selected.id];
  for (const picker of document.querySelectorAll(".linked-capture")) {
    if (picker.value) captures.push(picker.value);
  }
  const params = {};
  if (!element("model-controls").hidden) {
    for (const input of document.querySelectorAll("[data-model-section]")) {
      if (!input.value) continue;
      const section = params[input.dataset.modelSection] ||= {};
      section[input.dataset.modelKey] = Number(input.value);
    }
  }
  for (const input of document.querySelectorAll("[data-parameter]")) {
    if (!input.value) continue;
    params[input.dataset.parameter] = input.type === "number" ? Number(input.value) : input.value;
  }
  const custom = element("advanced").value.trim();
  if (custom) {
    const advanced = JSON.parse(custom || element("advanced").placeholder);
    if (!advanced || typeof advanced !== "object" || Array.isArray(advanced)) throw new Error("Advanced parameters must be a JSON object.");
    for (const [key,value] of Object.entries(advanced)) {
      params[key] = params[key] && value && typeof value === "object" && !Array.isArray(value) ? {...params[key],...value} : value;
    }
  }
  if (state.points.length) {
    if (tool.drawing === "pair" && state.points.length !== 2) throw new Error("Mark two locations on the image.");
    if (tool.drawing === "line" && state.points.length < 2) throw new Error("Mark at least two profile points.");
    if (tool.drawing === "polygon" && state.points.length < 3) throw new Error("Mark at least three polygon vertices.");
    if (tool.drawing === "pair") params.markers = state.points;
    else if (tool.drawing === "point" && operation() === "native-reflection") params.points = [state.points[0]];
    else if (tool.drawing === "point") [params.x,params.y] = state.points[0];
    else if (tool.drawing !== "none") params.points = state.points;
  }
  if (captures.length < tool.minimum) throw new Error("Select at least " + tool.minimum + " captures.");
  return { operation:operation(), captures, params, save };
}
function metrics(target, statistics) {
  const stats = make("div",undefined,"metrics");
  for (const [name,value] of Object.entries(statistics || {})) {
    const metric = make("div", undefined, "metric");
    metric.append(make("strong",valueLabel(value)), make("small",itemLabel(name)));
    stats.append(metric);
  }
  target.replaceChildren(stats);
}
function profileChart(item) {
  const values =  item.blue_trace_cue || item.reference_blue_trace_cue || item.luminance;
  if (!Array.isArray(values)) return null;
  const finite = values.filter(x => x !== null);
  if (!finite.length) return null;
  const canvas = make("canvas",undefined,"profile-chart");
  canvas.width = 360;
  canvas.height = 120;
  const draw = canvas.getContext("2d");
  const min = Math.min(...finite), max = Math.max(...finite);
  draw.strokeStyle = "#a9e5ae";
  draw.lineWidth = 1.7;
  draw.beginPath();
  let pen = false;
  for (const [index,value] of values.entries()) {
    if (value === null) {pen = false; continue;}
    const x = 8 + index / Math.max(1, values.length - 1) * 344;
    const y = 109 - (value - min) / Math.max(0.01,max - min) * 98;
    if (!pen) draw.moveTo(x,y);
    else draw.lineTo(x,y);
    pen = true;
  }
  draw.stroke();
  return canvas;
}
function reportData(target, report, showDecision = true) {
  const result = [];
  if (report.legend) result.push(make("p",report.legend));
  if (showDecision && report.decision?.reason) result.push(make("p",report.decision.reason));
  if (report.profile) {
    const profile = profileChart(report.profile);
    if (profile) result.push(profile);
  }
  for (const [key, rows] of Object.entries(report)) {
    if (key === "captures" || !Array.isArray(rows) || !rows.length || Array.isArray(rows[0]) || typeof rows[0] !== "object") continue;
    const detail = make("details",undefined,"data-block");
    detail.open = ["rays", "coordinates", "coverage", "ruler_marks", "base_edge"].includes(key);
    const summary = make("summary",itemLabel(key) + " · " + rows.length);
    const content = make("div",undefined,"table-scroll");
    const table = make("table");
    const header = make("tr");
    const cols = [...new Set(rows.flatMap(row => Object.keys(row)))];
    const coordinates = row => [[row.source_x, row.source_y], [row.read_x, row.read_y],
      [row.native_x, row.native_y], row.native_xy, row.point].find(value => Array.isArray(value) &&
        value.length === 2 && value.every(Number.isInteger));
    const paired = key === "paper_sites";
    const hasSource = paired || rows.some(row => Array.isArray(coordinates(row)) && coordinates(row).length === 2);
    header.append(...cols.map(name => make("th",itemLabel(name))));
    if (hasSource) header.append(make("th", paired ? "Original views" : "Source"));
    table.append(header);
    for (const row of rows.slice(0, 120)) {
      const tr = make("tr");
      tr.append(...cols.map(name => make("td",valueLabel(row[name]))));
      if (hasSource) {
        const td = make("td");
        const sources = paired ? [["First",row.first_original_xy,0],["Repeat",row.repeat_original_xy,1]] :
                        [["View pixel",coordinates(row),(row.capture_index || 1) - 1]];
        for (const [label,point,index] of sources) {
          const reference = report.captures?.[index];
          if (!point || !reference) continue;
          const link = make("button",label,"native-jump");
          link.type = "button";
          link.addEventListener("click", () => jumpToNative(reference.id, point).catch(err));
          td.append(link);
        }
        tr.append(td);
      }
      table.append(tr);
    }
    content.append(table);
    detail.append(summary,content);
    result.push(detail);
  }
  target.replaceChildren(...result);
}
async function jumpToNative(captureId, point) {
  const capture = state.captures.find(item => item.id === captureId);
  if (!capture) throw new Error("This source capture is not in the active batch.");
  await selectCapture(capture);
  state.points = [point];
  state.pixel = point;
  drawOverlay();
  await readNativePoint(capture, point);
  element("figure").scrollIntoView({block:"nearest"});
}
async function showProofArtifacts(report, body, savedId) {
  const preview = element("studio-preview");
  const previewFiles = element("studio-preview-files");
  preview.hidden = true;
  previewFiles.replaceChildren();
  const names = report.artifacts || [];
  if (!names.length) return;
  const load = name => savedId ? fetch(resURL(savedId,"artifacts/" + name)) : fetch(surveyURL("artifacts/" + name),json(body));
  const image = names.find(name => name.endsWith(".png"));
  const files = names.map(name => {
    const button = make("button",artifactNames[name]);
    button.type = "button";
    button.addEventListener("click", async () => {
      try {
        const response = await load(name);
        if (!response.ok) throw new Error((await response.json()).error);
        await saveDownload(response,"mirrordesk-" + name);
      } catch(error) { err(error); }
    });
    return button;
  });
  if (image) {
    const raw = await load(image);
    if (!raw.ok) throw new Error((await raw.json()).error);
    if (body.operation !== operation() || body.captures[0] !== state.current?.id) return;
    if (previewURL) URL.revokeObjectURL(previewURL);
    previewURL = URL.createObjectURL(await raw.blob());
    element("studio-preview-image").src = previewURL;
  }
  element("studio-preview-title").textContent = report.title;
  previewFiles.append(...files);
  preview.hidden = false;
}

async function measure(save) {
  const body = inputForMeasurement(save);
  notice(save ? "Saving finding…" : "Measuring…");
  element("save").disabled = element("preview").disabled = true;
  try {
    const response = await fetchJSON(surveyURL("measure"), json(body));
    const report = response.report;
    element("analysis-result").hidden = false;
    element("analysis-title").textContent = report.title;
    metrics(element("analysis-stats"), report.statistics);
    reportData(element("analysis-details"), report);
    if (!save) await showProofArtifacts(report,body);
    notice(save ? "Finding saved." : "Measurement complete.");
    if (save) {
      await listFindings();
      await showFinding(response.id);
      showTab("results");
    }
  } finally {
    element("save").disabled = element("preview").disabled = !state.current;
  }
}
function showTab(key) {
  state.tab = key;
  for (const tab of tabs) {
    element(tab + "-panel").hidden = tab !== key;
    if (tab === key) element(tab + "-tab").setAttribute("aria-current", "page");
    else element(tab + "-tab").removeAttribute("aria-current");
  }
}
async function captureHistory() {
  if (!state.survey || !element("capture-history").open) return;
  const batch = state.survey.id;
  const documentTrail = await fetchJSON(surveyURL("timeline"));
  if (state.survey?.id !== batch) return;
  const days = documentTrail.timeline.map(day => {
    const group = make("section", undefined, "date-group");
    group.append(make("h3", day.day), make("p", Math.round(day.valid_fraction * 100) + "% measured" +
      (day.synthetic_only ? " · Synthetic" : "")));
    for (const reading of day.items) {
      const linked = make("button", reading.name);
      linked.type = "button";
      linked.addEventListener("click", () => {
        const capture = state.captures.find(item => item.id === reading.capture_id);
        if (capture) selectCapture(capture).catch(err);
      });
      group.append(linked);
    }
    return group;
  });
  element("capture-history-list").replaceChildren(...days.length ? days : [make("p", "No captures in this batch.")]);
}
async function filterFindings() {
  if (!state.survey) return;
  const batch = state.survey.id;
  const form = element("findings-filter");
  const query = new URLSearchParams(new FormData(form));
  if (!query.get("query").trim() && query.get("review") === "any") {
    state.visibleResults = null;
    element("filter-count").hidden = true;
  } else {
    query.set("limit","96");
    const selection = await fetchJSON(surveyURL("findings") + "?" + query);
    if (state.survey?.id !== batch || !Array.from(new FormData(form)).every(([key,val]) => query.get(key) === val)) return;
    state.visibleResults = selection.items.map(item => item.id);
    element("filter-count").textContent = selection.count + " matching findings";
    element("filter-count").hidden = false;
  }
  paintFindings();
}
async function listFindings() {
  if (!state.survey) return;
  const data = await fetchJSON(surveyURL("results"));
  state.results = data.results;
  element("result-count").textContent = data.results.length || "";
  paintFindings();
  if (state.visibleResults !== null) await filterFindings();
}
function paintFindings() {
  const byId = new Map(state.results.map(item => [item.id,item]));
  const shown = state.visibleResults === null ? state.results : state.visibleResults.map(id => byId.get(id)).filter(Boolean);
  const choices = shown.map(item => {
    const button = make("button",item.title + (item.review ? " · " + item.review.status : ""));
    button.setAttribute("aria-pressed", String(item.id === state.active?.id));
    button.addEventListener("click", () => showFinding(item.id).catch(err));
    return button;
  });
  element("saved-list").replaceChildren(...choices.length ? choices : [make("p",
    state.visibleResults === null ? "No findings have been saved." : "No findings match the current filter.")]);
  element("exchange-items").replaceChildren(...state.results.map(item => {
    const label = make("label",undefined,"check exchange-choice");
    const checkbox = make("input");
    checkbox.type = "checkbox";
    checkbox.value = item.id;
    const title = make("strong",item.title);
    const lastSource = item.report.captures.at(-1)?.name;
    const review = item.review?.status || (item.report.decision?.usable === false ? "needs evidence" : "unreviewed");
    const detail = make("small",[lastSource,review,longDate(item.created_at)].filter(Boolean).join(" · "));
    const copy = make("span");
    copy.append(title,detail);
    label.append(checkbox,copy);
    return label;
  }));
}
async function showFinding(id) {
  const [data, layers] = await Promise.all([fetchJSON(resURL(id)),fetchJSON(resURL(id,"layers"))]);
  state.active = data;
  element("saved-detail").hidden = false;
  element("saved-title").textContent = data.report.title;
  element("saved-info").textContent = longDate(data.created_at) + " · " + data.report.unit + " · " + data.report.captures.map(cap => cap.name).join(", ");
  element("result-layer").replaceChildren(option("none","Measurements only"), ...layers.layers.map(layer => option(layer,itemLabel(layer))));
  if (layers.layers.includes(data.report.default_layer)) element("result-layer").value = data.report.default_layer;
  element("table-choice").replaceChildren(...data.tables.map(table => option(table,itemLabel(table))));
  element("eligible").textContent = data.review.eligibility.reason;
  element("verify-result").disabled = !data.review.eligibility.eligible;
  element("status-history").replaceChildren(...data.review.history.map(row => make("p",row.status + " · " + row.reviewer + " · " + longDate(row.recorded_at) + (row.note ? " · " + row.note : ""))));
  const decision = data.report.decision;
  const disposition = element("saved-disposition");
  disposition.hidden = !decision?.reason;
  if (decision?.reason) {
    disposition.textContent = decision.reason;
    disposition.classList.toggle("withheld",decision.usable === false);
  }
  metrics(element("saved-stats"), data.report.statistics);
  reportData(element("saved-data"), data.report, false);
  updateEvidenceLinks();
  paintFindings();
}
function updateEvidenceLinks() {
  const id = state.active?.id;
  if (!id) return;
  const layer = element("result-layer").value;
  const selected = {layer};
  element("saved-image").src = resURL(id,"view.png") + "?" + settings(selected);
  element("download-plate").href = resURL(id,"plate.png") + "?" + settings(selected);
  element("download-grid").href = resURL(id,"grid.csv");
  element("saved-artifacts").replaceChildren(...(state.active.report.artifacts || []).map(name => {
    const link = make("a",artifactNames[name]);
    link.href = resURL(id,"artifacts/" + name);
    return link;
  }));
  element("download-table").href = resURL(id,"table.csv") + "?" + settings({name:element("table-choice").value});
}
async function review(status) {
  const data = state.active;
  if (!data) return;
  const payload = {
    status, revision:data.review.decision?.revision || 0, reviewer:element("reviewer").value,
    note:element("review-note").value,
  };
  await fetchJSON(resURL(data.id,"review"),json(payload));
  await listFindings();
  await showFinding(data.id);
  notice("Inspection decision saved.");
}
async function saveBundle() {
  if (!state.survey) return;
  const ids = Array.from(element("exchange-items").querySelectorAll(":checked")).map(input => input.value);
  if (!ids.length) throw new Error("Mark the findings to include first.");
  const response = await fetch(surveyURL("exchange"), json({results:ids,include_captures:element("with-original").checked}));
  if (!response.ok) throw new Error((await response.json()).error);
  await saveDownload(response,"mirrordesk-evidence.zip");
}
async function saveDownload(response, name) {
  const anchor = make("a");
  const href = URL.createObjectURL(await response.blob());
  anchor.href = href;
  anchor.download = name;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(href),3000);
}
const on = (id,event,handler) => element(id).addEventListener(event,handler);
const click = (id,action) => on(id,"click",() => Promise.resolve().then(action).catch(err));
const submit = (id,action) => on(id,"submit",ev => {ev.preventDefault(); Promise.resolve().then(action).catch(err);});
on("overlay","pointermove",ev => {
  const point = pointer(ev);
  if (point) element("cursor-position").textContent = "x " + point[0] + " · y " + point[1];
});
on("overlay","click",ev => pick(ev).catch(err));
on("capture-image","load",event => {
  const {naturalWidth,naturalHeight} = event.currentTarget;
  if (naturalWidth && naturalHeight) element("figure").style.setProperty("--native-ratio",naturalWidth/naturalHeight);
  drawOverlay();
});
on("operation","change",() => {
  resetMarks();
  const role = mirrorSteps[operation()]?.role;
  const desired = role && state.current?.measurement.synthetic && state.captures.find(x => x.measurement.specimen_kind === role);
  if (desired && desired.id !== state.current.id) selectCapture(desired).catch(err);
  else updateFields();
});
on("survey-select","change",ev => {if (ev.target.value) loadSurvey(ev.target.value).catch(err);});
on("view-style","change",() => paintView().catch(err));
on("palette","change",() => paintView().catch(err));
on("result-layer","change",updateEvidenceLinks);
on("table-choice","change",updateEvidenceLinks);
click("clear-marks",resetMarks);
click("open-demo",async () => {
  notice("Loading original artwork, print and mirror photographs…");
  const survey = await fetchJSON("/api/workspaces/demo",json({}));
  await listSurveys();
  await loadSurvey(survey.id);
  notice("Ring Postcard studio is ready.");
});
click("new-survey",() => element("survey-dialog").showModal());
click("upload-capture",() => element("upload-dialog").showModal());
click("save-spot",() => element("spot-dialog").showModal());
for (const key of tabs) click(key + "-tab",() => showTab(key));
for (const button of document.querySelectorAll("[data-close]")) button.addEventListener("click",() => element(button.dataset.close).close());
click("preview",() => measure(false));
click("save",() => measure(true));
click("retake-result",() => review("retake"));
on("capture-history","toggle",() => captureHistory().catch(err));
submit("findings-filter",filterFindings);
click("clear-findings-filter",async () => {element("findings-filter").reset(); await filterFindings();});
click("reproduce-result",async () => {
  if (!state.active) return;
  const data = await fetchJSON(resURL(state.active.id,"reproduce"),json({}));
  notice(data.match ? "The rerun matches the saved report and all measurement planes." : "One or more saved measurements differ from a rerun.", !data.match);
});
click("export-exchange",saveBundle);
click("export-field-sheet",async () => {
  if (!state.survey) return;
  const ids = Array.from(element("exchange-items").querySelectorAll(":checked")).map(input => input.value);
  if (!ids.length) throw new Error("Mark the findings to include first.");
  const response = await fetch(surveyURL("field-sheet.pdf"),json({results:ids}));
  if (!response.ok) throw new Error((await response.json()).error);
  await saveDownload(response,"mirrordesk-field-sheet.pdf");
});
submit("batch-form",async () => {
  if (!state.survey) throw new Error("Open the target survey first.");
  const form = element("batch-form");
  const data = await fetchJSON(surveyURL("intake/preview"),{method:"POST",body:new FormData(form)});
  state.batch = {survey:state.survey.id, file:form.elements.bundle.files[0], checksum:data.checksum};
  element("batch-verification").replaceChildren(
    make("p",data.title + " · " + data.count + " capture(s)"),
    ...data.captures.map(item => make("p",item.name + " · " + item.measured_pixels + " measured pixels"))
  );
  element("batch-commit").disabled = false;
});
click("batch-commit",async () => {
  const form = element("batch-form");
  const batch = state.batch;
  if (!state.survey || !batch || batch.survey !== state.survey.id || batch.file !== form.elements.bundle.files[0]) {
    throw new Error("Preview the selected capture archive in this survey first.");
  }
  const body = new FormData(form);
  body.set("checksum",batch.checksum);
  const data = await fetchJSON(surveyURL("intake/commit"),{method:"POST",body});
  await loadSurvey(state.survey.id);
  element("batch-commit").disabled = true;
  notice(data.previously_imported ? "This capture archive was previously imported." : "Capture archive imported.");
});
submit("survey-form",async () => {
  const form = element("survey-form");
  const survey = await fetchJSON("/api/workspaces",json(Object.fromEntries(new FormData(form))));
  element("survey-dialog").close();
  form.reset();
  await listSurveys();
  await loadSurvey(survey.id);
});
submit("upload-form",async () => {
  if (!state.survey) return;
  const form = element("upload-form");
  const item = await fetchJSON(surveyURL("captures"),{method:"POST",body:new FormData(form)});
  element("upload-dialog").close();
  form.reset();
  await listSurveys();
  await loadSurvey(state.survey.id,item.id);
  notice("Capture saved.");
});
submit("spot-form",async () => {
  if (!state.current || !state.pixel) return;
  const form = element("spot-form");
  const body = Object.fromEntries(new FormData(form));
  [body.x,body.y] = state.pixel;
  await fetchJSON(capURL(state.current.id,"spots"),json(body));
  element("spot-dialog").close();
  form.reset();
  await listSpots();
});
submit("review-form",() => review("verified"));
submit("check-exchange",async () => {
  const form = element("check-exchange");
  const response = await fetchJSON("/api/exchange/verify",{method:"POST",body:new FormData(form)});
  element("restore-exchange").hidden = !response.originals.every(item => item.original_included);
  element("exchange-verification").replaceChildren(
    make("p",response.survey + " · " + response.results.length + " findings · all declared checksums verified."),
    ...response.originals.map(item => make("p",item.name + " · " + (item.original_included ? "Original plane checked" : "Reference only")))
  );
});
click("restore-exchange",async () => {
  const form = element("check-exchange");
  const data = await fetchJSON("/api/exchange/restore",{method:"POST",body:new FormData(form)});
  await listSurveys();
  await loadSurvey(data.survey.id);
  notice("Restored " + data.results + " findings for independent review.");
});
async function boot() {
  const toolData = await fetchJSON("/api/tools");
  setTools(toolData.tools);
  updateFields();
  await listSurveys();
  let recent = null;
  try { recent = JSON.parse(localStorage.getItem("mirrordesk-last")); } catch {}
  if (recent?.survey && state.workspaces.some(item => item.id === recent.survey)) await loadSurvey(recent.survey,recent.capture);
}
boot().catch(err);
