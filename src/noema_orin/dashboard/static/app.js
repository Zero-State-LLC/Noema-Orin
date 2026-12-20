// NOEMA-ORIN Always-On Mission Control UI (D4/#184)
// Strictly DOM-constructed via createElement/textContent per VISUAL-DESIGN.md.

const SVG_NS = "http://www.w3.org/2000/svg";
const ROLE_COLORS = {
  founder: "#C4A882",
  quartermaster: "#C6FF3D",
  custodian: "#3DDCFF",
  archivist: "#9B6DFF",
  speaker: "#FFB020",
  surveyor: "#7BF1A8",
};

const KIOSK = new URLSearchParams(window.location.search).get("kiosk") === "1";
const FEED_CAP = 200;
const FEED_SHOW = KIOSK ? 9 : 40;
const ROTATE_SECONDS = 25;
const KIOSK_SLIDES = [
  { tab: "feed", title: "LIVE ACTIVITY · RECENT ROLE ACTIONS" },
  { tab: "economy", title: "ECONOMY, CLAIMS & DAMAGED INFRA" },
  { tab: "digest", title: "PLANNING & AGENCY DIGEST (FLEET ROLLUP)" },
  { tab: "operator", title: "OPERATOR HUB · HOSTED LINKS & HEALTH" },
];
const OPERATOR_REFRESH_MS = 60000;
const HEALTH_TONE = { ok: "pill-active", pending: "pill-mono", http_error: "pill-crit", unreachable: "pill-crit",
  timeout: "pill-warn", too_large: "pill-warn", invalid_json: "pill-warn" };

const state = {
  snapshot: null,
  turns: [],
  filter: "all",
  rolesOnly: KIOSK,
  selectedMember: null,
  token: localStorage.getItem("noema_dash_token") || "",
  lastEventTs: Date.now(),
  es: null,
  retryMs: 1500,
  map: null,
  mapSig: null,
  mapDrawnKey: null,
  cards: new Map(),
  feedDirty: false,
  rotIdx: 0,
  rotRemaining: ROTATE_SECONDS,
};
if (KIOSK) document.documentElement.classList.add("kiosk");

function fmtSource(src) {
  const s = String(src || "").toLowerCase();
  if (s === "planner") return "Rules";
  if (s === "local_s1" || s === "model") return "Local AI";
  if (s === "workers_ai") return "Cloud AI";
  if (s === "fallback") return "Fallback";
  if (s === "idle_skip") return "Idle";
  if (s === "pending_wait") return "Waiting";
  if (s === "loop_break") return "Unstick";
  if (s === "recovery") return "Recovery";
  return src ? String(src).replaceAll("_", " ") : "—";
}

function srcChipClass(src) {
  const s = String(src || "").toLowerCase();
  if (s === "local_s1" || s === "model") return "src-chip src-local";
  if (s === "workers_ai") return "src-chip src-cloud";
  if (s === "fallback") return "src-chip src-fallback";
  return "src-chip";
}

function fmtAge(sec) {
  if (typeof sec !== "number" || !Number.isFinite(sec) || sec < 0) return "";
  const s = Math.round(sec);
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.round(s / 60)}m`;
  return `${Math.round(s / 3600)}h`;
}

function fmtVerb(action) {
  if (!action) return "—";
  const words = String(action).toLowerCase().replaceAll("_", " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "—";
}

function fmtTarget(target) {
  if (!target) return "";
  return String(target)
    .replace(/^(room|obj|infra|item|entity)\./, "")
    .replace(/\.[0-9a-f]{5,}$/i, "")
    .replaceAll(".", " ")
    .replaceAll("-", " ")
    .trim();
}

function fmtUnitLabel(uname) {
  if (uname === "noema-maint-patrol") return "Maint Patrol";
  if (uname === "noema-llama-server") return "Local AI (Qwen)";
  if (uname === "noema-embed-server") return "Mem Search (BGE)";
  return uname.replace(/^noema-/, "");
}

function el(tag, attrs = {}, text = null) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "style") node.setAttribute("style", v);
    else if (k.startsWith("data-")) node.setAttribute(k, String(v));
    else node[k] = v;
  }
  if (text !== null && text !== undefined) node.textContent = String(text);
  return node;
}

function svgEl(tag, attrs = {}, text = null) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  if (text !== null && text !== undefined) node.textContent = String(text);
  return node;
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function toast(msg) {
  const box = document.getElementById("toast");
  box.textContent = msg;
  box.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => box.classList.add("hidden"), 3200);
}

function authHeaders(extra = {}) {
  const h = { ...extra };
  if (state.token) h["Authorization"] = "Bearer " + state.token;
  return h;
}

async function apiGet(path) {
  const res = await fetch(path, { headers: authHeaders() });
  if (res.status === 401) throw new Error("Unauthorized (click AUTH to set token)");
  if (!res.ok) throw new Error("HTTP " + res.status);
  return res.json();
}

async function apiPost(path, body) {
  const res = await fetch(path, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body || {}),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "HTTP " + res.status);
  return data;
}

function showModal({ title, msg, danger = true, input = false, onConfirm }) {
  const bd = document.getElementById("modal-backdrop");
  const mTitle = document.getElementById("modal-title");
  const mMsg = document.getElementById("modal-msg");
  const mIn = document.getElementById("modal-input");
  const mOk = document.getElementById("modal-confirm");
  const mCancel = document.getElementById("modal-cancel");

  mTitle.textContent = title;
  mMsg.textContent = msg;
  mIn.value = input ? state.token : "";
  mIn.classList.toggle("hidden", !input);
  mOk.className = danger ? "btn btn-danger" : "btn btn-cyan";
  bd.classList.remove("hidden");

  const close = () => bd.classList.add("hidden");
  mCancel.onclick = close;
  mOk.onclick = async () => {
    const val = mIn.value;
    close();
    await onConfirm(val);
  };
}

function fmtVal(v, suffix = "") {
  if (v === null || v === undefined || v === "NOT_COMPUTABLE") return "N/C";
  return String(v) + suffix;
}

function retainedUnresolved(agency) {
  const counts = [agency.pending_unknown_count, agency.retained_unknown_count];
  return counts.every(Number.isSafeInteger) ? counts[0] + counts[1] : null;
}

function storedGaugeTitle(label, timestamp) {
  const time = new Date(Number.isFinite(timestamp) ? timestamp * 1000 : NaN);
  return Number.isFinite(time.getTime()) ? `Stored ${label} · ${time.toISOString()}` : `Stored ${label}`;
}

function renderTopbar(snap) {
  const orgRaw = snap.home_org || "";
  const orgName = orgRaw.startsWith("org.")
    ? orgRaw.slice(4).replace(/\.[0-9a-f]{6,}$/, "").split("-").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ")
    : (orgRaw || "Reach Compact");
  const orgEl = document.getElementById("org-label");
  orgEl.textContent = orgName + " · Perihelion Reach";
  orgEl.title = orgRaw;
  const seqVal = snap.world_seq;
  document.getElementById("seq-pill").textContent = typeof seqVal === "number" ? "TICK #" + seqVal.toLocaleString() : "TICK —";

  const agents = snap.agents || [];
  const totalAgents = agents.length;
  const downAgents = agents.filter((a) => a.unit_state !== "active" && a.unit_state !== "unknown").length;
  const staleAgents = agents.filter((a) => a.unit_state === "active" && (a.freshness || {}).status === "stale").length;
  const playingAgents = Math.max(0, totalAgents - downAgents - staleAgents);
  const fleetPill = document.getElementById("fleet-pill");
  if (downAgents > 0) {
    fleetPill.textContent = `FLEET ${playingAgents}/${totalAgents} · ${downAgents} DOWN`;
    fleetPill.className = "pill pill-crit";
  } else if (staleAgents > 0) {
    fleetPill.textContent = `FLEET ${playingAgents}/${totalAgents} · ${staleAgents} STALE`;
    fleetPill.className = "pill pill-warn";
  } else {
    fleetPill.textContent = `FLEET ${playingAgents}/${totalAgents} PLAYING`;
    fleetPill.className = "pill pill-eco";
  }

  const hw = snap.hw || {};
  document.getElementById("hw-gpu").textContent = fmtVal(hw.gpu_load_pct, "%");
  const gpuBar = document.getElementById("hw-gpu-bar");
  if (gpuBar && typeof hw.gpu_load_pct === "number") {
    gpuBar.style.width = Math.max(3, Math.min(100, hw.gpu_load_pct)) + "%";
  }
  const maxTemp = Math.max(
    typeof hw.cpu_temp_c === "number" ? hw.cpu_temp_c : 0,
    typeof hw.gpu_temp_c === "number" ? hw.gpu_temp_c : 0,
  );
  document.getElementById("hw-temp").textContent = hw.gpu_temp_c && hw.gpu_temp_c !== "NOT_COMPUTABLE"
    ? `${hw.cpu_temp_c}/${hw.gpu_temp_c}°C`
    : fmtVal(hw.cpu_temp_c, "°C");
  const tempBar = document.getElementById("hw-temp-bar");
  const tempChip = document.getElementById("chip-temp");
  if (tempBar && maxTemp > 0) {
    tempBar.style.width = Math.max(5, Math.min(100, (maxTemp / 85) * 100)) + "%";
    if (tempChip) {
      tempChip.classList.toggle("warn", maxTemp >= 62 && maxTemp < 75);
      tempChip.classList.toggle("crit", maxTemp >= 75);
    }
  }
  const pwrW = typeof hw.vdd_in_mw === "number" ? hw.vdd_in_mw / 1000 : null;
  document.getElementById("hw-pwr").textContent = pwrW !== null ? pwrW.toFixed(1) + " W" : "N/C";
  const pwrBar = document.getElementById("hw-pwr-bar");
  if (pwrBar && pwrW !== null) {
    pwrBar.style.width = Math.max(4, Math.min(100, (pwrW / 25) * 100)) + "%";
  }
  const memMib = typeof hw.mem_avail_mib === "number" ? hw.mem_avail_mib : null;
  document.getElementById("hw-ram").textContent = memMib !== null ? (memMib / 1024).toFixed(1) + " GB" : "N/C";
  const ramBar = document.getElementById("hw-ram-bar");
  const ramChip = document.getElementById("chip-ram");
  if (memMib !== null) {
    // Bar scale: 0..3 GiB available. Warn under 1 GiB, critical under 512 MiB.
    ramBar.style.width = Math.max(3, Math.min(100, (memMib / 3072) * 100)) + "%";
    ramChip.classList.toggle("warn", memMib < 1024 && memMib >= 512);
    ramChip.classList.toggle("crit", memMib < 512);
  }
  const decode = hw.decode || {};
  const decodeNode = document.getElementById("hw-tps");
  const decodeValid = Number.isFinite(decode.rate) && decode.rate >= 0 && ["live", "stored"].includes(decode.source);
  decodeNode.textContent = decodeValid ? `${decode.rate} t/s${decode.source === "stored" ? " stored" : ""}` : "N/C";
  decodeNode.title = decode.source === "stored" && decodeValid ? storedGaugeTitle("decode rate", decode.sample_ts)
    : decodeValid ? "Live model decode rate" : "Decode rate unavailable";
  const kv = hw.kv_cache || {};
  const kvValue = Number.isFinite(kv.ratio) && kv.ratio >= 0 && kv.ratio <= 1;
  const kvPercent = kvValue ? `${Math.round(kv.ratio * 1000) / 10}%` : "N/C";
  const kvStored = kvValue && kv.source === "stored";
  const kvOutput = document.getElementById("hw-kv");
  if (kvOutput) kvOutput.textContent = kvStored ? `${kvPercent} stored` : kvPercent;
  const kvChip = document.getElementById("chip-kv");
  if (kvChip) {
    kvChip.title = kvStored ? storedGaugeTitle("KV cache occupancy", kv.sample_ts)
      : kvValue ? "Live local model KV cache occupancy" : "KV cache occupancy unavailable";
  }
  const scheduler = hw.scheduler || {};
  document.getElementById("hw-s1rate").textContent = fmtVal(scheduler.chat_enqueued_60s, " /m");
  document.getElementById("hw-embrate").textContent = fmtVal(scheduler.embed_recorded_60s, " /m");
  const queue = [scheduler.waiting, scheduler.held, scheduler.running];
  document.getElementById("hw-sched-queue").textContent = queue.every(Number.isInteger) ? queue.join(" / ") : "N/C";

  const toks = snap.tokens || [];
  const minDays = toks.reduce((acc, r) => (typeof r.days_left === "number" ? Math.min(acc, r.days_left) : acc), Infinity);
  const tokEl = document.getElementById("tok-min");
  tokEl.textContent = minDays === Infinity ? "N/C" : `${minDays} days`;
  tokEl.style.color = minDays <= 3 ? "var(--crit)" : minDays <= 7 ? "var(--warn)" : "var(--eco)";

  const inf = snap.inference_totals || {};
  const tot = Math.max(1, (inf.planner || 0) + (inf.local_s1 || 0) + (inf.workers_ai || 0) + (inf.idle_skip || 0) + (inf.fallback || 0));
  const pPct = Math.round(((inf.planner || 0) * 100) / tot);
  const s1Pct = Math.round(((inf.local_s1 || 0) * 100) / tot);
  const s2Pct = Math.round(((inf.workers_ai || 0) * 100) / tot);
  const iPct = Math.max(0, 100 - pPct - s1Pct - s2Pct);
  const bar = document.getElementById("inference-bar");
  bar.children[0].style.width = pPct + "%";
  bar.children[1].style.width = s1Pct + "%";
  bar.children[2].style.width = s2Pct + "%";
  bar.children[3].style.width = iPct + "%";
  document.getElementById("inference-legend").textContent = `Rules ${pPct}% · Local ${s1Pct}% · Cloud ${s2Pct}%`;

  const ov = snap.runtime_overrides || {};
  const nLocal = (snap.agents || []).filter((a) => a.inference_mode === "local_first").length;
  const nAll = (snap.agents || []).length;
  const modeTxt = nLocal === 0 ? "cloud_first" : nLocal === nAll ? "local_first" : `local_first ${nLocal}/${nAll}`;
  document.getElementById("mode-pill").textContent = `MODE: ${modeTxt}`;
  document.getElementById("sel-inf-mode").value = ov.NOEMA_INFERENCE_MODE || "cloud_first";

  const banner = document.getElementById("alert-banner");
  const muted = document.getElementById("alert-muted");
  const items = snap.alert_items || (snap.alerts || []).map((t) => ({ level: "warn", text: t }));
  const loud = items.filter((a) => a.level !== "expected");
  const quiet = items.filter((a) => a.level === "expected");
  if (loud.length) {
    banner.textContent = "ALERTS (" + loud.length + "): " + loud.slice(0, 4).map((a) => a.text).join("  |  ");
    banner.classList.remove("hidden");
    banner.classList.toggle("crit", loud.some((a) => a.level === "crit"));
  } else {
    banner.classList.add("hidden");
  }
  if (quiet.length && !KIOSK) {
    muted.textContent = "expected: " + quiet.map((a) => a.text).join(" · ");
    muted.classList.remove("hidden");
  } else {
    muted.classList.add("hidden");
  }
}

function makeMeter(label) {
  const wrap = el("div", { class: "b-meter" });
  const head = el("div", { class: "b-head" });
  const val = el("span", {}, "—");
  head.append(el("span", {}, label), val);
  const track = el("div", { class: "b-track" });
  const fill = el("div", { class: "b-fill" });
  track.append(fill);
  wrap.append(head, track);
  return { wrap, val, fill };
}

function setMeter(m, value, maxVal, tone = "") {
  const txt = value === undefined || value === null ? "—" : String(value);
  if (m.val.textContent !== txt) m.val.textContent = txt;
  const pct = typeof value === "number" ? Math.max(0, Math.min(100, (value / maxVal) * 100)) : 0;
  m.fill.style.width = pct + "%";
  const cls = "b-fill" + (tone ? " " + tone : "");
  if (m.fill.className !== cls) m.fill.className = cls;
}

function setText(node, txt) {
  const s = txt === null || txt === undefined ? "" : String(txt);
  if (node.textContent !== s) node.textContent = s;
}

function heartbeatPath(spark, w, h, flatline = false) {
  // ECG-style heartbeat waveform across recent turns:
  // - Role turn (1): sharp QRS pulse spike above baseline
  // - Non-role turn (0): gentle resting pulse tick (alive & breathing)
  // - Stale / down / empty: flatline along baseline
  // Returns both the SVG path `d` and `(x, y)` polyline vertices so the EKG cursor dot rides the spikes.
  const base = Math.round(h * 0.68);
  const s = h / 34;
  if (flatline || !spark || !spark.length) {
    return {
      d: `M3 ${base} L${w - 4} ${base}`,
      pts: [[3, base], [w - 4, base]],
      base,
    };
  }
  const maxSlots = 20;
  let beats = [];
  if (spark.length <= maxSlots) {
    beats = spark.slice();
  } else {
    for (let i = 0; i < maxSlots; i++) {
      const a = Math.floor((i * spark.length) / maxSlots);
      const b = Math.max(a + 1, Math.floor(((i + 1) * spark.length) / maxSlots));
      let hasRole = 0;
      for (let j = a; j < b; j++) {
        if (spark[j]) { hasRole = 1; break; }
      }
      beats.push(hasRole);
    }
  }
  const n = beats.length;
  const padL = 4;
  const padR = 8;
  const span = Math.max(10, w - padL - padR);
  const step = span / n;
  const pts = [[padL, base]];
  for (let i = 0; i < n; i++) {
    const x0 = padL + i * step;
    const x1 = x0 + step;
    if (beats[i]) {
      pts.push(
        [x0 + step * 0.16, base],
        [x0 + step * 0.26, base + 3.2 * s],
        [x0 + step * 0.40, base - 18.0 * s],
        [x0 + step * 0.54, base + 5.8 * s],
        [x0 + step * 0.68, base],
        [x0 + step * 0.80, base - 3.2 * s],
        [x1, base],
      );
    } else {
      pts.push(
        [x0 + step * 0.35, base],
        [x0 + step * 0.48, base - 3.4 * s],
        [x0 + step * 0.60, base + 1.5 * s],
        [x0 + step * 0.72, base],
        [x1, base],
      );
    }
  }
  const d = "M" + pts.map((p) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(" L");
  return { d, pts, base };
}

function sampleHeartbeatY(pts, x, fallbackY) {
  if (!pts || pts.length < 2) return fallbackY;
  if (x <= pts[0][0]) return pts[0][1];
  const last = pts[pts.length - 1];
  if (x >= last[0]) return last[1];
  for (let i = 1; i < pts.length; i++) {
    const [x0, y0] = pts[i - 1];
    const [x1, y1] = pts[i];
    if (x <= x1) {
      const t = x1 === x0 ? 0 : (x - x0) / (x1 - x0);
      return y0 + (y1 - y0) * t;
    }
  }
  return fallbackY;
}

const HB_W = 240;
const HB_H = 52;

function renderHeartbeatOffscreen(c) {
  const ctx = c.hbOffCtx;
  if (!ctx) return;
  ctx.clearRect(0, 0, HB_W, HB_H);
  ctx.fillStyle = "#0A0C0E";
  ctx.fillRect(0, 0, HB_W, HB_H);

  // Subtle oscilloscope gridlines
  ctx.strokeStyle = "#182028";
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (const gy of [17, 34]) {
    ctx.moveTo(0, gy);
    ctx.lineTo(HB_W, gy);
  }
  for (const gx of [60, 120, 180]) {
    ctx.moveTo(gx, 0);
    ctx.lineTo(gx, HB_H);
  }
  ctx.stroke();

  // Dashed baseline
  ctx.save();
  ctx.strokeStyle = "#2A333C";
  ctx.setLineDash([3, 6]);
  ctx.beginPath();
  ctx.moveTo(3, c.hbBase);
  ctx.lineTo(HB_W - 3, c.hbBase);
  ctx.stroke();
  ctx.restore();

  const pts = c.hbPts;
  if (!pts || pts.length < 2) return;
  const trace = () => {
    ctx.beginPath();
    ctx.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
    ctx.stroke();
  };

  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.strokeStyle = c.hbCol;
  // Two-pass phosphor glow (zero blur filter overhead)
  ctx.save();
  ctx.globalAlpha = 0.2;
  ctx.lineWidth = 6.5;
  trace();
  ctx.restore();

  ctx.lineWidth = 2.4;
  trace();
}

function drawHeartbeatFrame(c) {
  const ctx = c.hbCtx;
  if (!ctx || !c.hbOff) return;
  ctx.drawImage(c.hbOff, 0, 0);
  const sx = 4 + (c.hbPhase % (HB_W - 12));
  const sy = sampleHeartbeatY(c.hbPts, sx, c.hbBase);

  // Hospital-EKG eraser bar sweeping ahead of live cursor
  ctx.fillStyle = "#0A0C0E";
  ctx.fillRect(sx + 2, 1, 18, HB_H - 2);

  // Double-ring live beacon riding the QRS spikes
  ctx.save();
  ctx.fillStyle = c.hbCol;
  ctx.globalAlpha = 0.26;
  ctx.beginPath();
  ctx.arc(sx, sy, 7.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.globalAlpha = 1;
  ctx.beginPath();
  ctx.arc(sx, sy, 3.6, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

function buildCard(a) {
  const roleCol = ROLE_COLORS[a.role] || "#3DDCFF";
  const card = el("article", { class: "agent-card", "data-member": a.member });
  card.style.setProperty("--role-accent", roleCol);
  if (!KIOSK) card.onclick = () => openDrawer(a.member);
  const top = el("div", { class: "card-top" });
  const idCol = el("div");
  const handleRow = el("div", { class: "handle-row" });
  const roleDot = el("span", { class: "role-dot", style: `background:${roleCol}` });
  const handle = el("div", { class: "card-handle" });
  handleRow.append(roleDot, handle);
  const roleLine = el("div", { class: "card-role" });
  idCol.append(handleRow, roleLine);
  const badges = el("div", { class: "card-badges" });
  top.append(idCol, badges);

  const health = el("div", { class: "card-health" });
  const pct = el("div", { class: "role-pct" });
  const pctLbl = el("div", { class: "role-pct-lbl" }, "ROLE SHARE");
  const pctCol = el("div", { class: "role-pct-col" });
  pctCol.append(pct, pctLbl);

  const canvas = el("canvas", { class: "spark", width: HB_W, height: HB_H });
  const hbCtx = canvas.getContext("2d", { alpha: false });
  const hbOff = document.createElement("canvas");
  hbOff.width = HB_W;
  hbOff.height = HB_H;
  const hbOffCtx = hbOff.getContext("2d", { alpha: false });

  const since = el("div", { class: "role-since" });
  health.append(pctCol, canvas, since);

  const room = el("div", { class: "card-room" });
  const roomName = el("span");
  const rates = el("span");
  room.append(roomName, rates);

  const actBox = el("div", { class: "card-act-box" });
  const actLeft = el("div", { class: "card-act-left" });
  const actRoom = el("span", { class: "card-act-room" });
  const actLine = el("span");
  actLeft.append(actRoom, actLine);
  const srcChip = el("span", { class: "src-chip" }, "—");
  actBox.append(actLeft, srcChip);

  // C4 (#199): shadow-mode accuracy of the consequence model. Read-only, hidden in kiosk (rolled into Planning Digest).
  const agency = el("div", { class: "card-action card-agency", title: "Controller-local telemetry, not canonical world evidence. Useful outcomes require verified settled canonical receipts." });
  const depth = el("div", { class: "card-action card-agency-depth", title: "Bounded retained Controller telemetry. No private identities, world authority or activation controls." });
  const shadow = el("div", { class: "card-action card-shadow", title: "Consequence model, shadow mode, last 24h. INFERRED estimates; they do not change what the agent does." });
  shadow.hidden = true;

  const budgets = el("div", { class: "budgets-row" });
  const meters = { eng: makeMeter("Energy"), att: makeMeter("Attn"), cmp: makeMeter("Compute"), crg: makeMeter("Cargo") };
  budgets.append(meters.eng.wrap, meters.att.wrap, meters.cmp.wrap, meters.crg.wrap);

  const foot = el("div", { class: "card-foot" });
  const tracks = el("div", { class: "tracks-row" });
  const rstBtn = el("button", { type: "button", class: "btn btn-xs ctl" }, "RESTART");
  rstBtn.onclick = (ev) => {
    ev.stopPropagation();
    controlUnit(a.unit, "restart");
  };
  foot.append(tracks, rstBtn);
  card.append(top, health, room, actBox, agency, depth, shadow, budgets, foot);
  return { card, handle, roleLine, badges, pct, hbCtx, hbOff, hbOffCtx, hbPts: null, hbBase: Math.round(HB_H * 0.66), hbCol: roleCol, hbKey: "", hbPhase: Math.random() * (HB_W - 12), hbFlatline: false, since, roomName, rates, actRoom, actLine, srcChip, agency, depth, shadow, meters, tracks, badgeKey: "", trackKey: "" };
}

function updateCard(c, a, pulsed) {
  const b = a.budgets || {};
  const lowE = typeof b.energy === "number" && b.energy <= 1;
  const isDown = a.unit_state !== "active" && a.unit_state !== "unknown";
  const freshness = a.freshness || { status: "unknown" };
  const isStale = freshness.status === "stale";
  const isWarn = isStale || a.rsi_status.startsWith("CANARY");
  const cls = "agent-card" + (pulsed ? " pulse" : "") + (isDown || lowE ? " state-crit" : isWarn ? " state-warn" : "");
  if (c.card.className !== cls) c.card.className = cls;
  setText(c.handle, a.handle);
  setText(c.roleLine, `${a.member} · ${a.role} · v${a.persona_version}`);

  const ageTxt = fmtAge(freshness.age_seconds);
  const badgeKey = KIOSK
    ? [a.unit_state, freshness.status, ageTxt].join("|")
    : [a.unit_state, a.rsi_status, a.inference_mode, a.semantic_memory].join("|");
  if (badgeKey !== c.badgeKey) {
    c.badgeKey = badgeKey;
    clear(c.badges);
    if (KIOSK) {
      let lbl = "IDLE";
      let pCls = "pill pill-mono";
      if (isDown) { lbl = "DOWN"; pCls = "pill pill-crit"; }
      else if (freshness.status === "current") { lbl = ageTxt ? `PLAYING · ${ageTxt}` : "PLAYING"; pCls = "pill pill-active"; }
      else if (isStale) { lbl = ageTxt ? `STALE · ${ageTxt}` : "STALE"; pCls = "pill pill-warn"; }
      else if (a.unit_state === "active" && a.last_action) { lbl = "ACTIVE"; pCls = "pill pill-active"; }
      c.badges.append(el("span", { class: pCls }, lbl));
    } else {
      c.badges.append(
        el("span", { class: a.unit_state === "active" ? "pill pill-active" : "pill pill-warn" }, "PROCESS " + a.unit_state.toUpperCase()),
        el("span", { class: a.rsi_status.startsWith("CANARY") ? "pill pill-warn" : "pill pill-violet" }, a.rsi_status),
      );
      if (a.inference_mode === "local_first") c.badges.append(el("span", { class: "pill pill-eco", title: "System-1 on local llama-server" }, "LOCAL"));
      if (a.semantic_memory) c.badges.append(el("span", { class: "pill pill-eco", title: "bge-small semantic recall" }, "EMB"));
    }
  }

  const rr = typeof a.role_rate_recent === "number" && Number.isFinite(a.role_rate_recent) ? a.role_rate_recent : null;
  setText(c.pct, rr === null ? "N/C" : Math.round(rr * 100) + "%");
  c.pct.title = "Observed role-verb share, not accepted work. Turn freshness: " + freshness.status;
  const tone = rr === null ? "" : rr >= 0.3 ? "good" : rr >= 0.1 ? "mid" : "low";
  const pctCls = "role-pct " + tone;
  if (c.pct.className !== pctCls) c.pct.className = pctCls;

  const flatline = isDown || isStale;
  const hbCol = isDown ? "#FF4D2E" : isStale ? "#FFB020" : (ROLE_COLORS[a.role] || "#3DDCFF");
  const hbKey = `${flatline ? 1 : 0}|${hbCol}|${(a.role_spark || []).join("")}`;
  if (hbKey !== c.hbKey) {
    c.hbKey = hbKey;
    const hb = heartbeatPath(a.role_spark, HB_W, HB_H, flatline);
    c.hbPts = hb.pts;
    c.hbBase = hb.base;
    c.hbCol = hbCol;
    c.hbFlatline = flatline;
    renderHeartbeatOffscreen(c);
    drawHeartbeatFrame(c);
  }

  const n = a.turns_since_role;
  const lastRoleParts = String(a.last_role_action || "").trim().split(/\s+/);
  const lastRoleClean = lastRoleParts.length > 1
    ? `${fmtVerb(lastRoleParts[0])} ${fmtTarget(lastRoleParts.slice(1).join(" "))}`
    : fmtVerb(a.last_role_action);
  setText(c.since, n === null || n === undefined ? "No role action in recent window" : n === 0 ? `${lastRoleClean} · last turn` : `${lastRoleClean} · ${n} turns ago`);

  const cleanRoom = (a.room_id || "unknown").replace(/^room\./, "").replaceAll("-", " ");
  setText(c.roomName, cleanRoom);
  const pct = (v) => typeof v === "number" && Number.isFinite(v) ? Math.round(v * 100) + "%" : "N/C";
  setText(c.rates, `24h ROLE ${pct(a.role_action_rate)} · STALE ${pct(a.stale_head_rate)} · historical telemetry`);

  setText(c.actRoom, `@ ${cleanRoom}`);
  if (KIOSK) {
    const verb = fmtVerb(a.last_action);
    const tgt = fmtTarget(a.last_target);
    setText(c.actLine, tgt ? `${verb} ${tgt}` : verb);
  } else {
    const stepTxt = a.active_step ? ` · goal:${a.active_step.goal_kind}` : "";
    setText(c.actLine, `TURNS ${freshness.status.toUpperCase()}${ageTxt ? ` · age ${ageTxt}` : ""} · ${fmtVerb(a.last_action)} ${fmtTarget(a.last_target)}${stepTxt}`);
  }
  setText(c.srcChip, fmtSource(a.last_source));
  const scCls = srcChipClass(a.last_source);
  if (c.srcChip.className !== scCls) c.srcChip.className = scCls;

  const ag = a.agency || {};
  const goals = (ag.goals || []).map((g) => `${g.goal_kind}:${g.status} evidence ${g.evidence_count || 0}`).join(", ");
  const uo = ag.useful_outcomes || {};
  const uoTxt = uo.status === "OBSERVED" && Number.isSafeInteger(uo.numerator) && uo.denominator > 0
    ? `OBSERVED ${uo.numerator}/${uo.denominator}` : "NOT_COMPUTABLE";
  const agendaKnown = ag.agenda_state && ag.agenda_state !== "unknown";
  const goalTxt = agendaKnown ? (goals || "no retained goals") : "goals N/C";
  const agendaCounts = agendaKnown ? `pending ${fmtVal(ag.pending_count)} blocked ${fmtVal(ag.blocked_count)}` : "pending N/C blocked N/C";
  const unresolved = retainedUnresolved(ag);
  const unresolvedTxt = unresolved === 0 && ag.settlement !== "idle" ? "N/C" : fmtVal(unresolved);
  setText(c.agency, `AGENCY TELEMETRY · activation UNSUPPORTED · retained agenda ${ag.agenda_state || "unknown"} · ${agendaCounts}\n${goalTxt}\nsettlement ${ag.settlement || "unknown"} · retained unresolved ${unresolvedTxt} · verified seq ${fmtVal(ag.last_verified_sequence)}\ncharter ${(ag.charter || {}).status || "not_configured"} · accepted work UNSUPPORTED · useful outcomes ${uoTxt}`);
  const phase2 = ag.phase2 || {};
  const plan = phase2.planning || {};
  const relations = phase2.relationships || {};
  const admission = phase2.admission || {};
  const evaluation = phase2.evaluation || {};
  const count = (v) => Number.isSafeInteger(v) && v >= 0 ? Math.min(v, 1024) : 0;
  const categoryCounts = (values, keys) => keys.filter((k) => count((values || {})[k]) > 0).map((k) => `${k.replaceAll("_", " ")}:${count(values[k])}`).join(" · ");
  const blocked = categoryCounts(plan.blocked_reasons, ["dependency_pending", "dependency_missing", "dependency_cycle", "dependency_failed", "resource_unknown", "resource_shortage", "invalid_plan", "expired", "claimed_by_peer", "manual", "other"]);
  const evidence = categoryCounts(relations.categories, ["cooperation", "reliability", "reciprocity", "conflict", "unknown"]);
  setText(c.depth, `LOCAL PLANS · ${plan.status || "NOT_COMPUTABLE"} · projects ${count(plan.project_count)} · dependencies ${count(plan.dependency_count)}\nMilestones verified ${count(plan.milestone_verified_count)}/${count(plan.milestone_count)} · blocked ${blocked || "none retained"}\nRelationship evidence ${relations.status || "NOT_COMPUTABLE"} · ${evidence || "none retained"}\nAdmission ${admission.status || "NOT_COMPUTABLE"} · waiting ${count(admission.waiting_count)} active ${count(admission.active_count)}\nStage1 INFERRED · ${evaluation.status || "NOT_COMPUTABLE"} · samples ${count(evaluation.sample_count)} · action selection unchanged`);
  const cq = a.consequence;
  const hasShadow = !!cq && typeof cq === "object";
  if (c.shadow.hidden === hasShadow) c.shadow.hidden = !hasShadow;
  if (hasShadow) {
    const share = (v) => (typeof v === "number" ? Math.round(v * 100) + "%" : "N/C");
    setText(c.shadow, `SHADOW INFERRED · never accepted outcomes · ${cq.predictions || 0} pred · reject P ${share(cq.rejection_precision)} R ${share(cq.rejection_recall)} · none ${share(cq.no_prediction_share)}`);
  }

  const cargoUsed = typeof b.storage === "number" ? 16 - b.storage : null;
  setMeter(c.meters.eng, b.energy, 16, lowE ? "low" : typeof b.energy === "number" && b.energy <= 4 ? "warn" : "");
  setMeter(c.meters.att, b.attention, 8, typeof b.attention === "number" && b.attention < 2 ? "warn" : "");
  setMeter(c.meters.cmp, b.compute, 64, "");
  setMeter(c.meters.crg, cargoUsed, 16, "eco");

  const excList = [];
  if (lowE) excList.push({ text: `LOW ENERGY (${b.energy}/16)`, crit: true });
  if (isStale) excList.push({ text: `NO FRESH TURNS${ageTxt ? ` (${ageTxt})` : ""}`, crit: false });
  if (ag.blocked_count > 0) excList.push({ text: `${ag.blocked_count} BLOCKED`, crit: false });
  if (a.rsi_status.startsWith("CANARY")) excList.push({ text: a.rsi_status, crit: false });
  if (typeof a.min_tool_condition === "number" && a.min_tool_condition <= 35) {
    excList.push({ text: `TOOL ${a.min_tool_condition}%`, crit: a.min_tool_condition <= 15 });
  }

  const trackKey = KIOSK
    ? excList.map((e) => e.text).join(",") + "|" + (a.held_tracks || []).length + "|" + a.min_tool_condition
    : (a.held_tracks || []).join(",") + "|" + a.min_tool_condition;
  if (trackKey !== c.trackKey) {
    c.trackKey = trackKey;
    clear(c.tracks);
    if (KIOSK && excList.length) {
      for (const exc of excList) {
        c.tracks.append(el("span", { class: exc.crit ? "exc-chip exc-crit" : "exc-chip" }, exc.text));
      }
    } else if (KIOSK) {
      const nTracks = (a.held_tracks || []).length;
      const toolStr = a.min_tool_condition !== null && a.min_tool_condition !== undefined ? ` · tool ${a.min_tool_condition}%` : "";
      c.tracks.append(el("span", {}, `Nominal · ${nTracks} active ${nTracks === 1 ? "track" : "tracks"}${toolStr}`));
    } else {
      for (const tr of a.held_tracks || []) c.tracks.append(el("span", { class: "track-tag" }, tr));
      if (a.min_tool_condition !== null && a.min_tool_condition !== undefined) {
        c.tracks.append(el("span", { class: "track-tag" }, `tool ${a.min_tool_condition}%`));
      }
    }
  }
}

function renderAgents(snap, pulsedMember = null) {
  const grid = document.getElementById("agent-grid");
  const seen = new Set();
  for (const a of snap.agents || []) {
    seen.add(a.member);
    let c = state.cards.get(a.member);
    if (!c) {
      c = buildCard(a);
      state.cards.set(a.member, c);
      grid.append(c.card);
    }
    updateCard(c, a, pulsedMember === a.member);
  }
  for (const [m, c] of state.cards) {
    if (!seen.has(m)) {
      c.card.remove();
      state.cards.delete(m);
    }
  }

  const infra = document.getElementById("infra-units");
  const infraKey = ["noema-maint-patrol", "noema-llama-server", "noema-embed-server"].map((u) => ((snap.units || {})[u] || {}).active_state).join("|");
  if (infra.dataset.key === infraKey) return;
  infra.dataset.key = infraKey;
  clear(infra);
  for (const uname of ["noema-maint-patrol", "noema-llama-server", "noema-embed-server"]) {
    const st = (snap.units || {})[uname] || { active_state: "unknown" };
    const pill = el("button", {
      type: "button",
      class: st.active_state === "active" ? "pill pill-active" : "pill pill-warn",
      title: `Click to restart ${uname}`,
    }, `${fmtUnitLabel(uname)}: ${st.active_state}`);
    pill.onclick = () => controlUnit(uname, "restart");
    infra.append(pill);
  }
}

function renderReachMap(snap) {
  const m = state.map || {};
  const posKey = (snap.agents || []).map((a) => `${a.member}@${a.room_id}`).join(",");
  const key = `${state.mapSig}|${posKey}`;
  if (key === state.mapDrawnKey) return; // nothing moved: keep the existing SVG
  state.mapDrawnKey = key;

  const svg = document.getElementById("reach-svg");
  clear(svg);
  const rooms = m.rooms || [];
  const W = 640, H = 270, CX = W / 2, CY = H / 2;
  const LABEL = KIOSK ? 12 : 10.5;

  // Subtle radar crosshairs + concentric range rings (static SVG, zero blur)
  svg.append(svgEl("line", { x1: 16, y1: CY, x2: W - 16, y2: CY, stroke: "#161E26", "stroke-width": 1 }));
  svg.append(svgEl("line", { x1: CX, y1: 12, x2: CX, y2: H - 12, stroke: "#161E26", "stroke-width": 1 }));
  for (const r of [56, 106, 156]) {
    svg.append(svgEl("circle", { cx: CX, cy: CY, r, fill: "none", stroke: "#1C252E", "stroke-width": 1, "stroke-dasharray": "3 6" }));
  }
  if (!rooms.length) {
    svg.append(svgEl("text", { x: CX, y: CY, fill: "#A8A39A", "text-anchor": "middle", "font-family": "IBM Plex Mono", "font-size": 12 }, "No rooms observed in shared/map.db yet."));
    return;
  }

  const coords = {};
  const hub = rooms.find((r) => r.room_id === "room.civic-exchange") || rooms[0];
  coords[hub.room_id] = { x: CX, y: CY };
  const others = rooms.filter((r) => r.room_id !== hub.room_id);
  others.forEach((r, idx) => {
    const angle = (idx / Math.max(1, others.length)) * Math.PI * 2 - Math.PI / 2;
    const rx = others.length > 6 && idx % 2 === 1 ? 235 : 175;
    const ry = others.length > 6 && idx % 2 === 1 ? 105 : 88;
    coords[r.room_id] = { x: CX + Math.cos(angle) * rx, y: CY + Math.sin(angle) * ry };
  });

  const drawn = new Set();
  for (const ex of m.exits || []) {
    const a = coords[ex.room_id], b = coords[ex.dest];
    if (!a || !b) continue;
    const k = [ex.room_id, ex.dest].sort().join("|");
    if (drawn.has(k)) continue;
    drawn.add(k);
    svg.append(svgEl("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: "#2A333C", "stroke-width": 1.5 }));
  }

  const scarRooms = new Set((m.scars || []).map((s) => s.room_id));
  const stallRooms = new Set((m.stalls || []).map((s) => s.room_id));
  const workRooms = new Set((m.shared_work || []).map((w) => w.room_id));

  for (const r of rooms) {
    const c = coords[r.room_id];
    const pres = ((m.pressure || {})[r.room_id] || {}).harvest_pressure || 0;
    const hasWork = workRooms.has(r.room_id);
    if (scarRooms.has(r.room_id) || pres >= 2 || hasWork) {
      // Pulsing halo: open work (amber) or scar/pressure (violet) needs attention.
      const col = hasWork ? "#FFB020" : "#9B6DFF";
      svg.append(svgEl("circle", { class: "halo", cx: c.x, cy: c.y, r: 22, fill: "none", stroke: col, "stroke-width": 1.4 }));
    }
    const stroke = stallRooms.has(r.room_id) ? "#C6FF3D" : hasWork ? "#FFB020" : "#3DDCFF";
    const rad = r.room_id === hub.room_id ? 14 : 10;
    svg.append(svgEl("circle", { cx: c.x, cy: c.y, r: rad + 4, fill: stroke, "fill-opacity": 0.08, stroke, "stroke-opacity": 0.25, "stroke-width": 1 }));
    svg.append(svgEl("circle", { cx: c.x, cy: c.y, r: rad, fill: "#12171D", stroke, "stroke-width": 2 }));
    svg.append(svgEl("circle", { cx: c.x, cy: c.y, r: 3, fill: stroke, "fill-opacity": 0.85 }));
    const label = (r.name || r.room_id.replace(/^room\./, "")).slice(0, 22);
    // Hub label goes above the node so the agent fan below it stays readable.
    const ly = r.room_id === hub.room_id ? c.y - 20 : c.y + 26;
    svg.append(svgEl("text", { x: c.x, y: ly, fill: "#E8E4DC", "text-anchor": "middle", "font-family": "IBM Plex Mono", "font-size": LABEL, "paint-order": "stroke", stroke: "#0E1114", "stroke-width": 3 }, label));
  }

  const byRoom = {};
  for (const a of snap.agents || []) {
    if (!a.room_id || !coords[a.room_id]) continue;
    (byRoom[a.room_id] ||= []).push(a);
  }
  for (const [rid, list] of Object.entries(byRoom)) {
    const c = coords[rid];
    const many = list.length > 2;
    // Several agents in one room: fan them onto a wider lower arc with leader lines, instead of a pile.
    const radius = many ? 40 : 19;
    list.forEach((a, i) => {
      const span = many ? Math.PI * 0.9 : Math.PI * 2;
      const start = many ? Math.PI * 0.05 : -Math.PI / 4;
      const ang = start + (list.length === 1 ? 0 : (i / (many ? list.length - 1 : list.length)) * span);
      const px = c.x + Math.cos(ang) * radius * (many ? 1.6 : 1);
      const py = c.y + Math.sin(ang) * radius;
      const col = ROLE_COLORS[a.role] || "#3DDCFF";
      if (many) svg.append(svgEl("line", { x1: c.x, y1: c.y, x2: px, y2: py, stroke: col, "stroke-opacity": 0.4, "stroke-width": 1.2 }));
      svg.append(svgEl("circle", { cx: px, cy: py, r: KIOSK ? 10 : 8.5, fill: col, "fill-opacity": 0.18 }));
      svg.append(svgEl("circle", { cx: px, cy: py, r: KIOSK ? 6.5 : 5.5, fill: col, stroke: "#0E1114", "stroke-width": 1.4 }));
      svg.append(svgEl("text", { x: px, y: py + (many ? 15 : -8), fill: col, "text-anchor": "middle", "font-family": "IBM Plex Mono", "font-size": KIOSK ? 11 : 9.5, "font-weight": 700, "paint-order": "stroke", stroke: "#0E1114", "stroke-width": 3 }, a.member));
    });
  }
}

function feedRows() {
  // Visible rows after filters, with consecutive identical turns collapsed to "xN".
  const out = [];
  for (const t of state.turns) {
    if (state.filter !== "all" && t.member !== state.filter) continue;
    if (state.rolesOnly && t.is_role === false) continue;
    const sig = `${t.member}|${t.action}|${t.target || ""}|${t.source || ""}`;
    const prev = out[out.length - 1];
    if (prev && prev.sig === sig) {
      prev.count += 1;
      continue;
    }
    out.push({ t, sig, count: 1 });
    if (out.length >= FEED_SHOW) break;
  }
  return out;
}

function renderFeed() {
  const box = document.getElementById("turn-feed");
  const rows = feedRows();
  clear(box);
  if (!rows.length) {
    box.append(el("div", { class: "list-item" }, state.rolesOnly ? "Awaiting role actions..." : "Awaiting live turns..."));
    return;
  }
  for (const { t, count } of rows) {
    const src = t.source || "planner";
    const row = el("div", { class: `feed-row src-${src}` + (t.is_role ? " is-role" : "") });
    const eng = (t.budgets || {}).energy;
    const actText = `${fmtVerb(t.action)} ${fmtTarget(t.target)}`.trim() + (count > 1 ? ` ×${count}` : "");
    const roomText = String(t.room || "").replace(/^room\./, "").replaceAll("-", " ").slice(0, 16);
    if (KIOSK) {
      row.append(
        el("span", { style: `color:${ROLE_COLORS[t.role] || "#3DDCFF"};font-weight:700` }, t.member || "?"),
        el("span", {}, actText),
        el("span", { style: "color:var(--machine)" }, roomText),
        el("span", { style: "color:var(--ink-2)" }, fmtSource(src)),
        el("span", { style: eng <= 1 ? "color:var(--crit);font-weight:700" : "color:var(--machine)" }, eng !== undefined ? `E:${eng}` : ""),
      );
    } else {
      row.append(
        el("span", { style: `color:${ROLE_COLORS[t.role] || "#3DDCFF"}` }, t.member || "?"),
        el("span", {}, roomText),
        el("span", { style: "color:var(--ink-2)" }, fmtSource(src)),
        el("span", {}, actText),
        el("span", { style: eng <= 1 ? "color:var(--crit)" : "color:var(--machine)" }, eng !== undefined ? `E:${eng}` : ""),
      );
    }
    box.append(row);
  }
}

function scheduleFeed() {
  // Turn bursts (6 agents) coalesce into one feed render per animation frame.
  if (state.feedDirty) return;
  state.feedDirty = true;
  requestAnimationFrame(() => {
    state.feedDirty = false;
    renderFeed();
  });
}

function renderEconomyAndAudit(snap) {
  const m = snap.map || {};
  const listBox = document.getElementById("listings-list");
  clear(listBox);
  if (!(m.listings || []).length) {
    listBox.append(el("div", { class: "list-item" }, "No open barter_stall listings observed."));
  } else {
    for (const l of m.listings.slice(0, 10)) {
      listBox.append(el("div", { class: "list-item" }, `${l.listing_kind} · fills ${l.fills_remaining} · seq ${l.seen_seq}`));
    }
  }

  const claimBox = document.getElementById("claims-list");
  clear(claimBox);
  if (!(m.claims || []).length) {
    claimBox.append(el("div", { class: "list-item" }, "No active cohort claims."));
  } else {
    for (const c of m.claims.slice(0, 6)) {
      const row = el("div", { class: "list-item" });
      row.append(el("span", {}, `${fmtTarget(c.target_id)} (${c.member} · ${fmtVerb(c.action)} exp #${c.expires_seq})`));
      if (!KIOSK) {
        const btn = el("button", { type: "button", class: "btn btn-xs" }, "RELEASE");
        btn.onclick = async () => {
          try {
            await apiPost("/api/control/claims/release", { target_id: c.target_id });
            toast(`Released claim ${c.target_id}`);
            await refreshSnapshot();
          } catch (err) { toast(err.message); }
        };
        row.append(btn);
      }
      claimBox.append(row);
    }
  }

  const workBox = document.getElementById("work-list");
  clear(workBox);
  if (!(m.shared_work || []).length) {
    workBox.append(el("div", { class: "list-item" }, "No damaged infrastructure reported."));
  } else {
    for (const w of m.shared_work.slice(0, 6)) {
      const pct = typeof w.condition === "number" ? Math.max(0, Math.min(100, w.condition)) : null;
      const item = el("div", { class: "list-item work-item" });
      const top = el("div", { class: "work-top" });
      top.append(
        el("span", {}, `${fmtTarget(w.target_id)} @ ${fmtTarget(w.room_id)}`),
        el("span", { style: pct !== null && pct < 50 ? "color:var(--warn);font-weight:700" : "color:var(--machine)" }, pct !== null ? `${pct}%` : "N/C"),
      );
      item.append(top);
      if (pct !== null) {
        const track = el("div", { class: "work-track" });
        const fill = el("div", { class: "work-fill" + (pct < 25 ? " crit" : pct < 60 ? " warn" : ""), style: `width:${pct}%` });
        track.append(fill);
        item.append(track);
      }
      workBox.append(item);
    }
  }

  if (!KIOSK) {
    const auditBox = document.getElementById("audit-list");
    clear(auditBox);
    for (const a of (snap.audit || []).slice(0, 12)) {
      auditBox.append(el("div", { class: "list-item" }, `${a.ok ? "OK" : "ERR"} ${a.action} · ${JSON.stringify(a.detail || {}).slice(0, 72)}`));
    }
  }
}

function buildQualificationStrip(qh) {
  const health = qh && typeof qh === "object" ? qh : {};
  const psi = health.psi && typeof health.psi === "object" ? health.psi : {};
  const tr = health.terminal_receipt && typeof health.terminal_receipt === "object" ? health.terminal_receipt : {};

  const strip = el("div", { class: "qual-strip", id: "qual-health-strip" });

  const psiOk = psi.evidence_grade === "OBSERVED" && psi.psi_kernel_qualified === true;
  const psiItem = el("div", { class: "qual-item" });
  psiItem.append(el("span", { class: "qual-lbl" }, "PSI KERNEL"));
  let psiTxt = psiOk
    ? "OBSERVED · QUALIFIED"
    : `N/C · ${psi.reason_code || "NOT_COMPUTABLE"}`;
  if (psiOk && typeof psi.mem_some_avg10 === "number" && Number.isFinite(psi.mem_some_avg10)) {
    psiTxt += ` · mem10 ${psi.mem_some_avg10.toFixed(2)}%`;
  }
  psiItem.append(el("span", { class: psiOk ? "pill pill-eco" : "pill pill-warn" }, psiTxt));

  const trObserved = tr.evidence_grade === "OBSERVED";
  const trState = String(tr.terminal_state || "NOT_COMPUTABLE");
  const trOom = String(tr.oom_attribution || "NOT_COMPUTABLE");
  const trOomNonCrit = /^(NOT_COMPUTABLE|NOT_APPLICABLE|NO_OOM_DELTA_OBSERVED|NONE|FALSE|0|NO|UNLIKELY)$/i.test(trOom);
  const trOomCrit = !trOomNonCrit && /OOM|KILL|CORROBORATED|CGROUP|KERNEL|TRUE/i.test(trOom);
  const trCrit = trObserved && (
    /OOM|FAIL|CRASH|KILL|ABORT|TIMEOUT/i.test(trState) ||
    trOomCrit
  );
  const trItem = el("div", { class: "qual-item" });
  trItem.append(el("span", { class: "qual-lbl" }, "TERM RECEIPT"));
  let trTxt;
  if (!trObserved) {
    trTxt = `N/C · ${tr.reason_code || "NOT_COMPUTABLE"}`;
  } else {
    const parts = [trState];
    if (tr.termination_cause && tr.termination_cause !== "NOT_COMPUTABLE") {
      parts.push(String(tr.termination_cause));
    }
    if (tr.candidate_slot && tr.candidate_slot !== "NOT_COMPUTABLE") {
      parts.push(`slot:${tr.candidate_slot}`);
    }
    if (trOom !== "NOT_COMPUTABLE") {
      parts.push(`oom:${trOom}`);
    }
    trTxt = parts.join(" · ");
  }
  const trCls = !trObserved ? "pill pill-warn" : trCrit ? "pill pill-crit" : "pill pill-eco";
  trItem.append(el("span", { class: trCls }, trTxt));

  strip.append(psiItem, trItem);
  return strip;
}

function renderDigest(snap) {
  const box = document.getElementById("digest-list");
  if (!box) return;
  clear(box);
  box.append(buildQualificationStrip(snap.qualification_health));
  const hdr = el("div", { class: "digest-row digest-hdr" });
  hdr.append(
    el("span", {}, "Unit"),
    el("span", {}, "Agenda / Plans"),
    el("span", {}, "Milestones"),
    el("span", {}, "Settlement"),
    el("span", {}, "Shadow (Inf.)"),
  );
  box.append(hdr);

  const count = (v) => (Number.isSafeInteger(v) && v >= 0 ? Math.min(v, 1024) : 0);
  for (const a of snap.agents || []) {
    const ag = a.agency || {};
    const plan = ((ag.phase2 || {}).planning) || {};
    const cq = a.consequence;
    const row = el("div", { class: "digest-row" });

    const pend = count(ag.pending_count);
    const blk = count(ag.blocked_count);
    const agendaDetail = blk > 0 ? ` · ${blk} blocked` : plan.status === "available" ? ` · ${count(plan.project_count)} proj` : "";
    const agendaTxt = !ag.agenda_state || ag.agenda_state === "unknown" ? "N/C" : `${pend} pend${agendaDetail}`;

    const msTot = count(plan.milestone_count);
    const msVer = count(plan.milestone_verified_count);
    const msTxt = plan.status === "available" ? `${msVer}/${msTot} verified` : "N/C";

    const unres = retainedUnresolved(ag);
    let settleTxt = "N/C";
    if (unres > 0) settleTxt = `${unres} unresolved`;
    else if (unres === 0 && ["idle", "unknown"].includes(ag.settlement)) settleTxt = ag.settlement;

    let shadowTxt = "N/C";
    if (cq && typeof cq === "object") {
      const p = typeof cq.rejection_precision === "number" ? Math.round(cq.rejection_precision * 100) + "%" : "N/C";
      shadowTxt = `${p} prec (${cq.predictions || 0})`;
    }

    row.append(
      el("span", { style: `color:${ROLE_COLORS[a.role] || "#3DDCFF"};font-weight:700` }, a.member),
      el("span", { class: blk > 0 ? "digest-warn" : "" }, agendaTxt),
      el("span", { style: "color:var(--machine)" }, msTxt),
      el("span", { class: unres > 0 ? "digest-warn" : "" }, settleTxt),
      el("span", { class: "digest-violet" }, shadowTxt),
    );
    box.append(row);
  }
}

// T-10 operator hub: link-out only. The browser never fetches or frames the hosted origin; the
// dashboard daemon reads the health endpoints server-side and returns whitelisted fields.
function renderOperator(payload) {
  const op = (payload && payload.operator) || { links: [], reason: "NOT_CONFIGURED" };
  const linkBox = document.getElementById("operator-links");
  clear(linkBox);
  const links = (op.links || []).filter((l) => /^https?:\/\//.test(String(l.href || "")));
  if (!links.length) {
    linkBox.append(el("div", { class: "list-item" }, `No hosted links (${op.reason || "NONE"}).`));
  }
  for (const l of links) {
    const row = el("div", { class: "list-item op-link" });
    row.append(el("a", { href: l.href, target: "_blank", rel: "noopener noreferrer" }, l.label));
    row.append(el("span", { class: "op-href" }, l.href));
    linkBox.append(row);
  }

  const health = payload && payload.health;
  const box = document.getElementById("hosted-health");
  const meta = document.getElementById("hosted-health-meta");
  clear(box);
  if (!health || !(health.checks || []).length) {
    box.append(el("div", { class: "list-item" }, `Hosted health not read (${(health && health.reason) || "NOT_CONFIGURED"}).`));
    return;
  }
  for (const c of health.checks) {
    const row = el("div", { class: "list-item op-health" });
    row.append(el("span", { class: "pill pill-mono " + (HEALTH_TONE[c.status] || "pill-warn") }, String(c.status || "—").toUpperCase()));
    row.append(el("span", { class: "op-path" }, c.path));
    const bits = [];
    if (c.http_status) bits.push(`HTTP ${c.http_status}`);
    if (c.latency_ms !== null && c.latency_ms !== undefined) bits.push(`${Math.round(c.latency_ms)} ms`);
    for (const [k, v] of Object.entries(c.fields || {})) bits.push(`${k} ${v}`);
    row.append(el("span", { class: "op-fields" }, bits.join(" · ")));
    box.append(row);
  }
  const age = health.age_s === null || health.age_s === undefined ? "—" : fmtAge(health.age_s);
  setText(meta, `${health.label} · ${health.origin} · read server-side ${age} ago; not canonical evidence.`);
}

async function refreshOperator() {
  try {
    renderOperator(await apiGet("/api/operator"));
  } catch (err) {
    renderOperator({ operator: { links: [], reason: err.message }, health: null });
  }
}

function setKioskSlide(idx) {
  state.rotIdx = idx % KIOSK_SLIDES.length;
  const slide = KIOSK_SLIDES[state.rotIdx];
  document.querySelectorAll(".tab-body").forEach((x) => x.classList.remove("active"));
  const body = document.getElementById("tab-" + slide.tab);
  if (body) body.classList.add("active");
  const steps = document.getElementById("rot-steps");
  if (steps) {
    Array.from(steps.children).forEach((s, i) => s.classList.toggle("active", i === state.rotIdx));
  }
}

function startKioskRotation() {
  if (!KIOSK) return;
  setKioskSlide(0);
  const prog = document.getElementById("rot-progress");
  const timer = document.getElementById("rot-timer");
  const updateBar = () => {
    const pct = Math.round(((ROTATE_SECONDS - state.rotRemaining) / ROTATE_SECONDS) * 100);
    if (prog) prog.style.width = `${pct}%`;
    if (timer) timer.textContent = `${state.rotRemaining}s`;
  };
  updateBar();
  setInterval(() => {
    state.rotRemaining -= 1;
    if (state.rotRemaining <= 0) {
      state.rotRemaining = ROTATE_SECONDS;
      setKioskSlide(state.rotIdx + 1);
    }
    updateBar();
  }, 1000);
}

async function openDrawer(member, query = "") {
  state.selectedMember = member;
  const drawer = document.getElementById("drawer");
  drawer.classList.remove("hidden");
  try {
    const d = await apiGet(`/api/agent/${member}?q=${encodeURIComponent(query)}`);
    const p = d.persona || {};
    document.getElementById("drawer-title").textContent = `${p.name || member} · ${p.role || ""}`;
    document.getElementById("drawer-sub").textContent = `${member} · persona v${p.version || 0} (${(d.persona_versions || []).length} snapshots) · ${d.embedding_count || 0} GGUF embeddings`;

    const pBox = document.getElementById("drawer-persona");
    clear(pBox);
    pBox.append(
      el("div", {}, "Private persona intent is not exposed by controller telemetry."),
    );
    for (const [k, v] of Object.entries(p.traits || {})) {
      const r = el("div", { class: "trait-row" });
      r.append(el("span", {}, k));
      const tr = el("div", { class: "b-track" });
      tr.append(el("div", { class: "b-fill", style: `width:${Math.round(Number(v) * 100)}%` }));
      r.append(tr, el("span", {}, String(v)));
      pBox.append(r);
    }

    const aBox = document.getElementById("drawer-agenda");
    clear(aBox);
    const rs = d.rsi_state || {};
    aBox.append(el("div", { style: "margin-bottom:4px" }, `Baseline fitness: ${rs.baseline_fitness ?? "—"} · Promotions: ${rs.promotions || 0} · Rollbacks: ${rs.rollbacks || 0} · Quarantine: ${d.quarantine_count || 0}`));
    for (const s of ((d.agenda || {}).steps || [])) {
      aBox.append(el("div", { style: "color:var(--machine)" }, `[${s.status}] ${s.goal_kind} · evidence ${s.evidence_count || 0}`));
    }

    const kBox = document.getElementById("drawer-knobs");
    clear(kBox);
    const specs = (state.snapshot && state.snapshot.knob_specs) || {};
    const curKnobs = d.knobs || {};
    for (const [k, spec] of Object.entries(specs)) {
      const row = el("div", { class: "knob-row" });
      const val = curKnobs[k] ?? spec.default;
      const valSpan = el("span", {}, String(val));
      const slider = el("input", {
        type: "range",
        min: spec.min,
        max: spec.max,
        step: spec.is_int ? 1 : 0.05,
        value: val,
        "data-knob": k,
      });
      slider.oninput = () => { valSpan.textContent = slider.value; };
      row.append(el("span", {}, k), slider, valSpan);
      kBox.append(row);
    }

    const mBox = document.getElementById("drawer-memory");
    clear(mBox);
    mBox.append(el("div", { class: "list-item" }, "Private memories and relations are not exposed. Controller telemetry only."));
  } catch (err) {
    toast(err.message);
  }
}

async function controlUnit(unit, action) {
  try {
    const res = await apiPost("/api/control/unit", { unit, action });
    toast(res.message || `${action} ${unit}`);
    await refreshSnapshot();
  } catch (err) { toast(err.message); }
}

function applySnapshot(snap) {
  if (snap.map) {
    state.map = snap.map;
    state.mapSig = snap.map_sig || null;
  }
  state.snapshot = { ...snap, map: state.map };
  if (!state.turns.length && snap.recent_turns) state.turns = snap.recent_turns.slice(0, FEED_CAP);
  renderTopbar(state.snapshot);
  renderAgents(state.snapshot);
  renderReachMap(state.snapshot);
  renderEconomyAndAudit(state.snapshot);
  renderDigest(state.snapshot);
}

async function refreshSnapshot() {
  try {
    applySnapshot(await apiGet("/api/snapshot"));
    scheduleFeed();
  } catch (err) {
    toast(err.message);
  }
}

function syncTokenCookie(token) {
  // Same-origin, script-set cookie so the SSE stream authenticates without a ?token= query.
  if (token) {
    document.cookie = "noema_dash_token=" + encodeURIComponent(token) + "; Path=/; SameSite=Strict";
  } else {
    document.cookie = "noema_dash_token=; Path=/; Max-Age=0; SameSite=Strict";
  }
}

function connectSSE() {
  if (state.es) state.es.close();
  const params = new URLSearchParams();
  // The token never goes in the URL (D-127): EventSource sends the noema_dash_token cookie.
  syncTokenCookie(state.token);
  if (KIOSK) params.set("interval", "10");
  const qs = params.toString() ? "?" + params.toString() : "";
  const es = new EventSource("/api/stream" + qs);
  state.es = es;
  const pill = document.getElementById("conn-pill");

  es.onopen = () => {
    state.retryMs = 1500;
    state.lastEventTs = Date.now();
    pill.textContent = "STREAM LIVE";
    pill.title = "Transport connected only. Not proof of fresh turns or agency activation.";
    pill.className = "pill pill-active";
  };

  es.addEventListener("snapshot", (ev) => {
    state.lastEventTs = Date.now();
    applySnapshot(JSON.parse(ev.data));
  });

  es.addEventListener("turn", (ev) => {
    state.lastEventTs = Date.now();
    const row = JSON.parse(ev.data);
    state.turns.unshift(row);
    if (state.turns.length > FEED_CAP) state.turns.length = FEED_CAP;
    scheduleFeed();
    const c = state.cards.get(row.member);
    if (c) {
      // Cheap pulse on the one card that moved; full card data arrives with the next snapshot.
      c.card.classList.add("pulse");
      clearTimeout(c.pulseT);
      c.pulseT = setTimeout(() => c.card.classList.remove("pulse"), 1200);
    }
  });

  es.onerror = () => {
    pill.textContent = "RECONNECTING";
    pill.className = "pill pill-warn";
    es.close();
    setTimeout(connectSSE, state.retryMs);
    state.retryMs = Math.min(15000, Math.round(state.retryMs * 1.6));
  };
}

function wireEvents() {
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll(".tab, .tab-body").forEach((x) => x.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById("tab-" + btn.dataset.tab).classList.add("active");
    };
  });

  document.getElementById("feed-filter").onchange = (ev) => {
    state.filter = ev.target.value;
    renderFeed();
  };
  const rolesChk = document.getElementById("feed-roles-only");
  if (rolesChk) {
    rolesChk.checked = state.rolesOnly;
    rolesChk.onchange = () => {
      state.rolesOnly = rolesChk.checked;
      renderFeed();
    };
  }

  document.getElementById("btn-auth").onclick = () => {
    showModal({
      title: "Operator Token",
      msg: "Optional bearer token for remote/control endpoints (stored locally in browser).",
      danger: false,
      input: true,
      onConfirm: async (val) => {
        state.token = val.trim();
        localStorage.setItem("noema_dash_token", state.token);
        await refreshSnapshot();
        connectSSE();
      },
    });
  };

  document.getElementById("btn-canary").onclick = () => {
    showModal({
      title: "Canary Rolling Restart",
      msg: "Restart m02 + m06 sequentially with live turn-gate verification?",
      danger: false,
      onConfirm: async () => {
        try {
          const r = await apiPost("/api/control/group", { action: "rolling_restart", preset: "canary" });
          toast(r.message || "Canary restart complete");
          await refreshSnapshot();
        } catch (err) { toast(err.message); }
      },
    });
  };

  document.getElementById("btn-roll").onclick = () => {
    showModal({
      title: "Full Fleet Rolling Restart",
      msg: "Restart m01..m06 + maint sequentially via deploy/rolling-restart.sh --apply?",
      danger: false,
      onConfirm: async () => {
        try {
          const r = await apiPost("/api/control/group", { action: "rolling_restart", preset: "full" });
          toast(r.message || "Rolling restart complete");
          await refreshSnapshot();
        } catch (err) { toast(err.message); }
      },
    });
  };

  document.getElementById("btn-estop").onclick = () => {
    showModal({
      title: "Emergency Group Stop",
      msg: "Immediately stop noema-players.target (all civic Players)?",
      danger: true,
      onConfirm: async () => {
        try {
          const r = await apiPost("/api/control/group", { action: "stop", preset: "full" });
          toast(r.message || "Group stopped");
          await refreshSnapshot();
        } catch (err) { toast(err.message); }
      },
    });
  };

  document.getElementById("btn-group-start").onclick = async () => {
    try {
      const r = await apiPost("/api/control/group", { action: "start", preset: "full" });
      toast(r.message || "Group started");
      await refreshSnapshot();
    } catch (err) { toast(err.message); }
  };

  document.getElementById("btn-save-mode").onclick = async () => {
    try {
      const r = await apiPost("/api/control/mode", {
        inference_mode: document.getElementById("sel-inf-mode").value,
      });
      toast(`Saved mode: ${r.inference_mode}`);
      await refreshSnapshot();
    } catch (err) { toast(err.message); }
  };

  document.querySelectorAll("[data-ops]").forEach((btn) => {
    btn.onclick = async () => {
      const job = btn.dataset.ops;
      const out = document.getElementById("ops-output");
      out.textContent = `Running ${job}...`;
      try {
        const r = await apiPost("/api/control/ops", { job });
        out.textContent = JSON.stringify(r.result || r.output || r, null, 2);
        toast(`Ops ${job} ok`);
        await refreshSnapshot();
      } catch (err) {
        out.textContent = "ERROR: " + err.message;
        toast(err.message);
      }
    };
  });

  document.getElementById("drawer-close").onclick = () => document.getElementById("drawer").classList.add("hidden");
  document.getElementById("drawer-restart").onclick = () => state.selectedMember && controlUnit(`noema-player@${state.selectedMember}`, "restart");
  document.getElementById("drawer-stop").onclick = () => state.selectedMember && controlUnit(`noema-player@${state.selectedMember}`, "stop");
  document.getElementById("drawer-refresh-agenda").onclick = async () => {
    if (!state.selectedMember) return;
    try {
      await apiPost(`/api/control/agenda/${state.selectedMember}`, {});
      toast("Agenda marked for refresh");
      await openDrawer(state.selectedMember);
    } catch (err) { toast(err.message); }
  };

  document.querySelectorAll("[data-rsi]").forEach((btn) => {
    btn.onclick = async () => {
      if (!state.selectedMember) return;
      try {
        await apiPost(`/api/control/rsi/${state.selectedMember}`, { action: btn.dataset.rsi });
        toast(`RSI ${btn.dataset.rsi} applied`);
        await openDrawer(state.selectedMember);
        await refreshSnapshot();
      } catch (err) { toast(err.message); }
    };
  });

  document.getElementById("drawer-save-knobs").onclick = async () => {
    if (!state.selectedMember) return;
    const patch = {};
    document.querySelectorAll("#drawer-knobs input[data-knob]").forEach((inp) => {
      const k = inp.dataset.knob;
      const spec = (state.snapshot.knob_specs || {})[k] || {};
      patch[k] = spec.is_int ? parseInt(inp.value, 10) : parseFloat(inp.value);
    });
    try {
      await apiPost(`/api/control/knobs/${state.selectedMember}`, patch);
      toast("Clamped knobs saved");
      await openDrawer(state.selectedMember);
      await refreshSnapshot();
    } catch (err) { toast(err.message); }
  };

  document.getElementById("btn-mem-search").onclick = () => {
    if (state.selectedMember) openDrawer(state.selectedMember, document.getElementById("mem-search").value);
  };

  // Subtle 2px anti-burn-in micro-drift for 24/7 kiosk monitors (?kiosk=1)
  if (new URLSearchParams(window.location.search).get("kiosk") === "1") {
    let step = 0;
    setInterval(() => {
      step = (step + 1) % 4;
      const dx = step === 1 ? 2 : step === 3 ? -2 : 0;
      const dy = step === 2 ? 2 : 0;
      document.getElementById("app").style.transform = `translate(${dx}px, ${dy}px)`;
    }, 300000);
  }
}

function startHeartbeatSweep() {
  // Smooth ~30 fps hospital-EKG sweep via offscreen-cached <canvas> blits (zero SVG tessellation).
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  let lastTs = performance.now();
  const span = HB_W - 12;
  setInterval(() => {
    const now = performance.now();
    const dt = Math.min(0.1, Math.max(0.01, (now - lastTs) / 1000));
    lastTs = now;
    let cardOffset = 0;
    for (const c of state.cards.values()) {
      cardOffset += 34;
      if (!c.hbPts) continue;
      // ~44 px/s active sweep (~5.2s across), ~16 px/s flatline creep
      const speed = c.hbFlatline ? 16 : 44;
      c.hbPhase = ((c.hbPhase || cardOffset) + speed * dt) % span;
      drawHeartbeatFrame(c);
    }
  }, 33);
}

wireEvents();
startKioskRotation();
startHeartbeatSweep();
refreshSnapshot();
connectSSE();
refreshOperator();
setInterval(refreshOperator, OPERATOR_REFRESH_MS);
