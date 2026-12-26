/* OpenFantech Web Frontend (Washi & Moss) */

function getCssVar(name, fallback) {
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return val || fallback;
}

function applyTheme(theme) {
  const next = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = next;
  try {
    localStorage.setItem("openfantech-theme", next);
  } catch (_) {}
  const btn = document.getElementById("btnThemeToggle");
  if (btn) {
    btn.textContent = next === "light" ? "Dark Mode" : "Light Mode";
    btn.setAttribute("aria-pressed", String(next === "dark"));
  }
}

try {
  const savedTheme = localStorage.getItem("openfantech-theme");
  applyTheme(savedTheme === "dark" ? "dark" : "light");
} catch (_) {
  applyTheme("light");
}

const state = {
  activeDevice: "hub",
  hubFilter: "all",
  latest: null,
  hardware: null,
  deviceHub: null,
  guide: null,
  mouseProfile: null,
  cameraProfile: null,
  prevButtons: new Set(),
  prevMouseButtons: new Set(),
  deadzonePct: 5,
  peakLT: 0,
  peakRT: 0,
  lab: {
    left: { sectors: new Float32Array(72), points: [] },
    right: { sectors: new Float32Array(72), points: [] },
  },
  wgc3FormLoaded: false,
  uvcSignature: "",
  camStream: null,
  micStream: null,
  micRaf: 0,
};

const HUB_DEVICE_MAP = {
  eos_pro_ii_s: "gamepad",
  crypto_wgc3: "mouse",
  luminous_c30: "camera",
};

const BUTTON_SVG_IDS = [
  "A", "B", "X", "Y", "LB", "RB", "LT", "RT", "BACK", "START", "GUIDE",
  "LEFT_THUMB", "RIGHT_THUMB", "SHARE", "TURBO", "M1", "M2",
  "DPAD_UP", "DPAD_DOWN", "DPAD_LEFT", "DPAD_RIGHT",
];

function switchDevice(dev) {
  state.activeDevice = dev;
  document.querySelectorAll(".device-btn").forEach((b) => {
    const active = b.dataset.device === dev;
    b.classList.toggle("active", active);
    b.setAttribute("aria-selected", String(active));
  });
  document.querySelectorAll(".device-workspace").forEach((w) => w.classList.toggle("active", w.id === `device-${dev}`));
  document.getElementById("slotSwitcher").style.display = dev === "gamepad" ? "inline-flex" : "none";
  if (dev === "camera") {
    populateWebCameraList();
  }
  if (state.latest) {
    updateTopbarForActiveDevice(state.latest);
  }
}

const themeToggleBtn = document.getElementById("btnThemeToggle");
if (themeToggleBtn) {
  themeToggleBtn.addEventListener("click", () => {
    const cur = document.documentElement.dataset.theme === "light" ? "light" : "dark";
    applyTheme(cur === "light" ? "dark" : "light");
    if (state.latest) updateTelemetry(state.latest);
  });
}

document.querySelectorAll(".js-back-hub").forEach((btn) => {
  btn.addEventListener("click", () => switchDevice("hub"));
});

// Device Switcher
document.querySelectorAll(".device-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchDevice(btn.dataset.device));
});
document.getElementById("slotSwitcher").style.display = "none";

document.querySelectorAll(".hub-filter-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.hubFilter = btn.dataset.filter;
    document.querySelectorAll(".hub-filter-btn").forEach((b) => b.classList.toggle("active", b === btn));
    renderDeviceHub();
  });
});

// Scoped Tabs
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const scope = btn.dataset.scope;
    document.querySelectorAll(`.tab-btn[data-scope="${scope}"]`).forEach((b) => {
      b.classList.remove("active");
      b.setAttribute("aria-selected", "false");
    });
    document.querySelectorAll(`.tab-panel[data-scope="${scope}"]`).forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    btn.setAttribute("aria-selected", "true");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

// Slot Switcher
document.querySelectorAll(".slot-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const slot = Number(btn.dataset.slot);
    await postJson("/api/slot", { slot });
  });
});

async function postJson(url, payload) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload || {}),
  });
  return res.json();
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function appendLogTo(elId, msg) {
  const log = document.getElementById(elId);
  if (!log) return;
  const now = new Date().toLocaleTimeString("en-GB", { hour12: false });
  const row = document.createElement("div");
  row.className = "log-entry";
  row.innerHTML = `<span class="log-time">${now}</span>${escapeHtml(msg)}`;
  log.prepend(row);
  while (log.children.length > 32) {
    log.removeChild(log.lastChild);
  }
}

function setHubBanner(title, message, actionLabel, onAction) {
  const banner = document.getElementById("hubStatusBanner");
  if (!banner) return;
  if (!title) {
    banner.hidden = true;
    banner.innerHTML = "";
    return;
  }
  banner.hidden = false;
  banner.innerHTML = `
    <div>
      <strong>${escapeHtml(title)}</strong>
      <div class="muted">${escapeHtml(message)}</div>
    </div>
    ${actionLabel ? `<button type="button" class="btn btn-sm btn-primary" id="hubBannerAction">${escapeHtml(actionLabel)}</button>` : ""}
  `;
  if (actionLabel && typeof onAction === "function") {
    const act = document.getElementById("hubBannerAction");
    if (act) act.addEventListener("click", onAction);
  }
}

async function loadStatus(forceRefresh = false) {
  const scanBtn = document.getElementById("btnRefreshHw");
  if (scanBtn) {
    scanBtn.disabled = true;
    scanBtn.textContent = "Scanning...";
  }
  try {
    const res = await fetch(`/api/status${forceRefresh ? "?refresh=1" : ""}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.hardware = data.hardware;
    state.deviceHub = data.deviceHub;
    state.guide = data.profile;
    state.mouseProfile = data.mouseProfile;
    state.cameraProfile = data.cameraProfile;
    setHubBanner("");
    renderHardwarePanel();
    renderShortcuts();
    renderDeviceHub();
    if (data.xinput) {
      updateTelemetry({
        ...data.xinput,
        gamepadHid: data.gamepadHid,
        gamepadBle: data.gamepadBle,
        mouse: data.mouse,
        camera: data.camera,
      });
    }
  } catch (err) {
    setHubBanner(
      "Could not reach local OpenFantech backend",
      `Status check failed: ${err.message}. Verify app.py --web is running and retry.`,
      "Retry Scan",
      () => loadStatus(true)
    );
    appendLogTo("eventLog", `Status load error: ${err.message}`);
  } finally {
    if (scanBtn) {
      scanBtn.disabled = false;
      scanBtn.textContent = "Rescan";
    }
  }
}

function renderDeviceHub() {
  const grid = document.getElementById("hubCardsGrid");
  if (!grid) return;
  const hub = state.deviceHub;
  if (!hub || !hub.devices) return;

  document.getElementById("devBadgeHub").textContent = `${hub.connectedCount}/${hub.totalCount}`;
  document.getElementById("hubSummarySub").textContent =
    `${hub.connectedCount} of ${hub.totalCount} connected`;

  const list = hub.devices
    .filter((d) => {
      if (state.hubFilter === "connected") return d.connected;
      if (state.hubFilter === "standby") return !d.connected;
      return true;
    })
    .sort((a, b) => Number(Boolean(b.connected)) - Number(Boolean(a.connected)));

  if (!list.length) {
    setHubBanner(
      "No peripherals match this filter",
      "Switch back to All to inspect standby devices and connection instructions.",
      "Show All Devices",
      () => {
        state.hubFilter = "all";
        document.querySelectorAll(".hub-filter-btn").forEach((b) => b.classList.toggle("active", b.dataset.filter === "all"));
        renderDeviceHub();
      }
    );
  } else if (hub.connectedCount === 0 && state.hubFilter === "all") {
    setHubBanner(
      "No Fantech peripherals detected yet",
      "Plug in a USB-C cable or 2.4GHz receiver, then run a rescan.",
      "Rescan Hardware",
      () => loadStatus(true)
    );
  } else {
    setHubBanner("");
  }

  grid.innerHTML = list
    .map((d) => {
      const targetTab = HUB_DEVICE_MAP[d.id] || "hub";
      const metricsHtml = d.connected
        ? (d.metrics || [])
            .map(
              (m) => `
          <div class="hub-metric">
            <div class="chip-label">${escapeHtml(m.label)}</div>
            <div class="chip-value">${escapeHtml(m.value)}</div>
          </div>`
            )
            .join("")
        : "";
      const hintHtml = !d.connected && d.connectHint
        ? `<div class="hub-hint">${escapeHtml(d.connectHint)}</div>`
        : "";
      return `
        <button type="button" class="hub-card ${d.connected ? "is-online" : ""}" style="text-align:left; font:inherit; color:inherit;" data-target="${escapeHtml(targetTab)}">
          <div class="hub-card-top">
            <div>
              <strong>${escapeHtml(d.name)}</strong>
              <div class="muted">${escapeHtml(d.summary)}</div>
            </div>
            <span class="tag ${d.connected ? "tag-accent" : ""}">${escapeHtml(d.statusLabel)}</span>
          </div>
          ${metricsHtml ? `<div class="hub-metrics">${metricsHtml}</div>` : hintHtml}
          <div class="hub-card-action">${d.connected ? "Open" : "Setup"}</div>
        </button>`;
    })
    .join("");

  grid.querySelectorAll(".hub-card").forEach((card) => {
    card.addEventListener("click", () => switchDevice(card.dataset.target));
  });
}

function renderHardwarePanel() {
  const hw = state.hardware;
  if (!hw) return;

  const gpText = hw.gamepadHardware?.detectedModel || hw.detectedModel || "Gamepad";
  const msText = hw.mouseHardware?.wgc3Detected ? "Crypto WGC3" : "Mouse standby";
  const camText = hw.cameraHardware?.c30Detected ? "Luminous C30" : "Camera standby";
  document.getElementById("hardwareSummary").textContent = `${gpText} · ${msText} · ${camText}`;

  const sub = document.getElementById("gpModeSubtitle");
  if (hw.gamepadHardware?.blePairedOnly) {
    sub.textContent = "Paired as 'Fantech EOS PRO II S' (KeyLinker BLE config only). Pair 'Pro Controller' in Windows Bluetooth for Switch HID + Gyro.";
    sub.style.color = "var(--amber)";
  } else {
    sub.textContent = "Real-time XInput + Switch/HID state (including LT/RT, L3/R3, Home, Share, Turbo, M1/M2)";
    sub.style.color = "";
  }

  const tbody = document.getElementById("hwTableBody");
  tbody.innerHTML = "";
  (hw.devices || []).forEach((d) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><span class="tag ${d.Status === "OK" ? "tag-accent" : ""}">${escapeHtml(d.Status || "")}</span></td>
      <td>${escapeHtml(d.Class || "")}</td>
      <td>${escapeHtml(d.FriendlyName || "")}${d.BusDesc ? ` <span class="muted">(${escapeHtml(d.BusDesc)})</span>` : ""}</td>
      <td class="mono">${escapeHtml(d.InstanceId || "")}</td>
    `;
    tbody.appendChild(tr);
  });

  const btNote = document.getElementById("btAdapterNote");
  const adapters = (hw.bluetoothAdapters || []).join(", ");
  btNote.textContent = adapters
    ? `Adapter: ${adapters} (Status: ${hw.bluetoothAdapterStatus}).`
    : `Bluetooth Adapter Status: ${hw.bluetoothAdapterStatus}`;
}

function renderShortcuts() {
  const guide = state.guide;
  if (!guide) return;
  const wrap = document.getElementById("shortcutsGrid");
  wrap.innerHTML = "";
  (guide.shortcuts || []).forEach((s) => {
    const el = document.createElement("div");
    el.className = "shortcut-card";
    el.innerHTML = `
      <div class="shortcut-top">
        <strong>${escapeHtml(s.title)}</strong>
        <span class="shortcut-combo">${escapeHtml(s.combo)}</span>
      </div>
      <div class="shortcut-steps">${escapeHtml(s.steps)}</div>
    `;
    wrap.appendChild(el);
  });
}

function updateTopbarForActiveDevice(snap) {
  const connPill = document.getElementById("connPill");
  const connText = document.getElementById("connText");

  if (state.activeDevice === "hub") {
    const c = snap.camera || {};
    const m = snap.mouse || {};
    const online = (snap.connected || snap.gamepadHid?.connected ? 1 : 0) + (m.connected ? 1 : 0) + (c.connected ? 1 : 0);
    connPill.classList.toggle("connected", online > 0);
    connPill.classList.toggle("disconnected", online === 0);
    connText.textContent = `${online} / 3 Peripherals Online`;
    document.getElementById("topPollHz").textContent = `${m.polling?.currentHz || snap.polling?.currentHz || 0} Hz`;
    document.getElementById("topBattery").textContent = c.connected ? (c.activeResolution || "C30 Ready") : "-";
  } else if (state.activeDevice === "camera") {
    const c = snap.camera || {};
    const isConn = Boolean(c.connected);
    connPill.classList.toggle("connected", isConn);
    connPill.classList.toggle("disconnected", !isConn);
    connText.textContent = isConn ? "Luminous C30 USB UVC" : "C30 Disconnected";
    document.getElementById("topPollHz").textContent = c.activeFps ? `${c.activeFps} fps` : "UVC";
    document.getElementById("topBattery").textContent = c.activeResolution || "USB 2.0";
  } else if (state.activeDevice === "gamepad") {
    const hidMode = snap.gamepadHid && snap.gamepadHid.connected;
    const isConn = Boolean(snap.connected || hidMode);
    connPill.classList.toggle("connected", isConn);
    connPill.classList.toggle("disconnected", !isConn);
    if (hidMode) {
      connText.textContent = `${snap.gamepadHid.mode === "switch_pro" ? "Switch Pro HID" : "DirectInput HID"}`;
    } else if (snap.connected) {
      connText.textContent = `XInput · Slot ${snap.activeSlot + 1}`;
    } else {
      connText.textContent = "Gamepad Disconnected";
    }

    const polling = snap.polling || {};
    const activeHz = hidMode && !snap.connected ? (snap.gamepadHid.pollingHz || 0) : (polling.currentHz || 0);
    document.getElementById("topPollHz").textContent = `${activeHz} Hz`;

    const bleBat = snap.gamepadBle?.batteryPct;
    const hidBat = snap.gamepadHid?.battery?.pct;
    const bat = snap.battery || {};
    let batText = "-";
    if (bleBat !== null && bleBat !== undefined) {
      batText = `${bleBat}% (BLE)`;
    } else if (hidBat !== null && hidBat !== undefined) {
      batText = `${hidBat}%${snap.gamepadHid.battery.charging ? " ⚡" : ""}`;
    } else if (snap.connected) {
      batText = bat.rawType === 1 ? "USB / 2.4G" : `${bat.batteryLevel || "-"}`;
    }
    document.getElementById("topBattery").textContent = batText;
    document.getElementById("batteryChip").title = bat.note || "";
  } else {
    const m = snap.mouse || {};
    const isConn = Boolean(m.connected);
    connPill.classList.toggle("connected", isConn);
    connPill.classList.toggle("disconnected", !isConn);
    connText.textContent = isConn ? (m.battery?.link || "WGC3 Connected") : "WGC3 Disconnected";
    document.getElementById("topPollHz").textContent = `${m.polling?.currentHz || 0} Hz`;
    document.getElementById("topBattery").textContent =
      m.battery?.pct !== undefined ? `${m.battery.pct}% (${m.battery.voltageMv} mV)` : "-";
  }
}

function updateTelemetry(snap) {
  state.latest = snap;

  document.getElementById("devBadgeGamepad").textContent = snap.gamepadHid?.connected
    ? "HID+IMU"
    : snap.connected
    ? `${snap.polling?.currentHz || 0}Hz`
    : "OFF";

  const ms = snap.mouse || {};
  const msBadge = document.getElementById("devBadgeMouse");
  msBadge.textContent = ms.connected
    ? `${ms.battery?.pct ?? "?"}% · ${ms.config?.activeDpi || "?"}`
    : "OFF";

  const cam = snap.camera || {};
  const camBadge = document.getElementById("devBadgeCamera");
  if (camBadge) {
    camBadge.textContent = cam.connected ? (cam.activeResolution || "UVC") : "OFF";
  }
  const online = (snap.connected || snap.gamepadHid?.connected ? 1 : 0) + (ms.connected ? 1 : 0) + (cam.connected ? 1 : 0);
  const hubBadge = document.getElementById("devBadgeHub");
  if (hubBadge) hubBadge.textContent = `${online}/3`;

  updateTopbarForActiveDevice(snap);
  updateGamepadTelemetry(snap);
  updateMouseTelemetry(ms);
  updateCameraTelemetry(cam);
}

function updateGamepadTelemetry(snap) {
  document.querySelectorAll(".slot-btn").forEach((btn) => {
    const s = Number(btn.dataset.slot);
    btn.classList.toggle("active", s === snap.activeSlot);
    const isConn = (snap.connectedSlots || []).includes(s);
    btn.style.opacity = isConn || s === snap.activeSlot ? "1" : "0.45";
  });

  const polling = snap.polling || {};
  document.getElementById("pollCurrent").textContent = `${polling.currentHz || 0} Hz`;
  document.getElementById("pollAvg").textContent = `${polling.avgHz || 0} Hz`;
  document.getElementById("pollInterval").textContent = `${(polling.avgIntervalMs || 0).toFixed(2)} ms`;
  document.getElementById("pollJitter").textContent = `${(polling.jitterMs || 0).toFixed(2)} ms`;
  drawSparkline("pollChart", polling.hzHistory || [], "#2563eb");

  const rumble = snap.rumble || {};
  document.getElementById("activeLeftBar").style.width = `${rumble.leftPct || 0}%`;
  document.getElementById("activeRightBar").style.width = `${rumble.rightPct || 0}%`;
  document.getElementById("activeLeftVal").textContent = `${rumble.leftPct || 0}%`;
  document.getElementById("activeRightVal").textContent = `${rumble.rightPct || 0}%`;

  const hid = snap.gamepadHid || {};
  const useHid = Boolean(hid.connected && !snap.connected);
  const st = useHid ? hid : snap.state;

  const transportBadge = document.getElementById("gpTransportBadge");
  transportBadge.textContent = hid.connected
    ? hid.mode === "switch_pro"
      ? `Switch Pro HID (${hid.transport || "usb"}) · 6-Axis Gyro`
      : "DirectInput HID"
    : snap.connected
    ? "XInput · 1000 Hz · LT/RT · Rumble"
    : "Disconnected";

  const imu = hid.imu;
  const gyroBadge = document.getElementById("gyroStateBadge");
  if (imu) {
    gyroBadge.textContent = "LIVE 6-AXIS";
    gyroBadge.className = "tag tag-accent";
    document.getElementById("gyroAttitude").textContent = `${imu.pitchDeg.toFixed(1)}° / ${imu.rollDeg.toFixed(1)}°`;
    document.getElementById("gyroRates").textContent = `${imu.gx.toFixed(1)}, ${imu.gy.toFixed(1)}, ${imu.gz.toFixed(1)}`;
    document.getElementById("gyroAccel").textContent = `${imu.ax.toFixed(2)}, ${imu.ay.toFixed(2)}, ${imu.az.toFixed(2)}`;
    drawGyroHorizon(imu.pitchDeg, imu.rollDeg);
  } else {
    gyroBadge.textContent = snap.connected ? "Idle (XInput)" : "No IMU";
    gyroBadge.className = "tag";
    drawGyroHorizon(0, 0);
  }

  const ble = snap.gamepadBle || {};
  const diagSum = document.getElementById("bleDiagSummary");
  const diagLog = document.getElementById("bleDiagLog");
  if (ble.connected) {
    document.getElementById("bleConnStatus").textContent =
      `Connected: ${ble.name || ble.address} · Battery: ${ble.batteryPct ?? "-"}% · Write: ${ble.writeUuid || "none"}`;
    if (diagSum) {
      const svcs = (ble.services || []).map((s) => s.uuid.slice(0, 8)).join(", ");
      diagSum.textContent = `Connected to ${ble.name || ble.address} · Services: ${svcs}`;
    }
    if (diagLog) {
      const entries = ble.notifyLog || [];
      diagLog.innerHTML = entries.length
        ? entries.map((n) => `<div class="log-entry"><span class="log-time">${escapeHtml(n.uuid.slice(0, 8))}</span>${escapeHtml(n.hex)}</div>`).join("")
        : `<div class="muted">Subscribed to notifications, waiting for controller packets...</div>`;
    }
  } else {
    document.getElementById("bleConnStatus").textContent = ble.lastError
      ? `BLE Status: ${ble.lastError}`
      : "Not connected. Turn on Windows Bluetooth and click Auto-Connect for RGB, deadzone, paddle, turbo, and macro control.";
    if (diagSum) {
      diagSum.textContent = "Connect to KeyLinker BLE in the Configure tab to inspect GATT services and incoming notify packets.";
    }
  }

  if (!st || !st.leftStick) return;

  if (!useHid && snap.state) {
    document.getElementById("pktBadge").textContent = `PKT #${snap.state.packetNumber}`;
    document.getElementById("maskBadge").textContent = `0x${snap.state.buttonsMask.toString(16).toUpperCase().padStart(4, "0")}`;
  } else {
    document.getElementById("pktBadge").textContent = hid.vid || "HID";
    document.getElementById("maskBadge").textContent = `${(st.buttons || []).length} BTNS`;
  }

  const combinedButtons = new Set(st.buttons || []);
  if (hid.connected && hid.buttons) {
    hid.buttons.forEach((b) => combinedButtons.add(b));
  }

  BUTTON_SVG_IDS.forEach((id) => {
    const el = document.getElementById(`btn-${id}`);
    if (el) el.classList.toggle("pressed", combinedButtons.has(id));
  });

  const lsGroup = document.getElementById("stick-L-group");
  if (lsGroup) {
    const dx = st.leftStick.nx * 24;
    const dy = -st.leftStick.ny * 24;
    lsGroup.setAttribute("transform", `translate(${dx.toFixed(1)}, ${dy.toFixed(1)})`);
  }
  const rsGroup = document.getElementById("stick-R-group");
  if (rsGroup) {
    const dx = st.rightStick.nx * 24;
    const dy = -st.rightStick.ny * 24;
    rsGroup.setAttribute("transform", `translate(${dx.toFixed(1)}, ${dy.toFixed(1)})`);
  }

  const ltPct = st.triggers?.ltPct || 0;
  const rtPct = st.triggers?.rtPct || 0;
  document.getElementById("svg-lt-fill").setAttribute("width", ((110 * ltPct) / 100).toFixed(1));
  document.getElementById("svg-rt-fill").setAttribute("width", ((110 * rtPct) / 100).toFixed(1));
  document.getElementById("svg-lt-pct").textContent = `${Math.round(ltPct)}%`;
  document.getElementById("svg-rt-pct").textContent = `${Math.round(rtPct)}%`;

  const chips = document.getElementById("activeButtonsList");
  const btnArr = Array.from(combinedButtons);
  chips.innerHTML = btnArr.length
    ? btnArr.map((b) => `<span class="btn-chip">${escapeHtml(b)}</span>`).join("")
    : `<span class="muted">None pressed</span>`;

  combinedButtons.forEach((b) => {
    if (!state.prevButtons.has(b)) appendLogTo("eventLog", `Pressed ${b}`);
  });
  state.prevButtons.forEach((b) => {
    if (!combinedButtons.has(b)) appendLogTo("eventLog", `Released ${b}`);
  });
  state.prevButtons = combinedButtons;

  document.getElementById("valLeftStick").textContent =
    `${st.leftStick.x}, ${st.leftStick.y} (${(st.leftStick.magnitude * 100).toFixed(1)}%)`;
  document.getElementById("valRightStick").textContent =
    `${st.rightStick.x}, ${st.rightStick.y} (${(st.rightStick.magnitude * 100).toFixed(1)}%)`;

  document.getElementById("barLT").style.width = `${ltPct}%`;
  document.getElementById("valLT").textContent = `${st.triggers?.lt || 0} / 255 (Peak ${st.triggers?.peakLtRaw ?? 0})`;
  document.getElementById("barRT").style.width = `${rtPct}%`;
  document.getElementById("valRT").textContent = `${st.triggers?.rt || 0} / 255 (Peak ${st.triggers?.peakRtRaw ?? 0})`;

  updateStickLab("left", st.leftStick, "canvasLeftStick", "errLeftBadge", "driftLeft", "sectorsLeft", "radLeft", "#2563eb");
  updateStickLab("right", st.rightStick, "canvasRightStick", "errRightBadge", "driftRight", "sectorsRight", "radRight", "#4f46e5");

  state.peakLT = Math.max(state.peakLT, ltPct);
  state.peakRT = Math.max(state.peakRT, rtPct);
  document.getElementById("trigFillLT").style.width = `${ltPct}%`;
  document.getElementById("trigPeakLT").style.width = `${state.peakLT}%`;
  document.getElementById("trigLabLT").textContent =
    `Current: ${ltPct.toFixed(1)}% (${st.triggers?.lt || 0}/255) · Peak: ${state.peakLT.toFixed(1)}% (${st.triggers?.peakLtRaw ?? 0}/255)`;

  document.getElementById("trigFillRT").style.width = `${rtPct}%`;
  document.getElementById("trigPeakRT").style.width = `${state.peakRT}%`;
  document.getElementById("trigLabRT").textContent =
    `Current: ${rtPct.toFixed(1)}% (${st.triggers?.rt || 0}/255) · Peak: ${state.peakRT.toFixed(1)}% (${st.triggers?.peakRtRaw ?? 0}/255)`;
}

function updateMouseTelemetry(ms) {
  if (!ms || !ms.polling) return;
  const mp = ms.polling;
  document.getElementById("mousePollCurrent").textContent = `${mp.currentHz || 0} Hz`;
  document.getElementById("mousePollAvg").textContent = `${mp.avgHz || 0} Hz`;
  document.getElementById("mousePollInterval").textContent = `${(mp.avgIntervalMs || 0).toFixed(2)} ms`;
  document.getElementById("mousePollJitter").textContent = `${(mp.jitterMs || 0).toFixed(2)} ms`;
  drawSparkline("mousePollChart", mp.hzHistory || [], "#4f46e5");

  const live = ms.live || {};
  document.getElementById("mouseDeltaVal").textContent = `${live.dx || 0}, ${live.dy || 0}`;
  document.getElementById("mouseCpiXY").textContent = `${live.cpiCountsX || 0}, ${live.cpiCountsY || 0}`;
  document.getElementById("mouseCpiMag").textContent = `${Math.round(live.cpiMagnitude || 0)}`;
  document.getElementById("mouseWheelBadge").textContent = live.wheelDirection ? `WHEEL: ${live.wheelDirection}` : "WHEEL: IDLE";

  const pressed = new Set(live.buttons || []);
  ["LMB", "RMB", "MMB", "BACK_X1", "FWD_X2"].forEach((id) => {
    const el = document.getElementById(`mbtn-${id}`);
    if (el) el.classList.toggle("pressed", pressed.has(id));
  });

  const chips = document.getElementById("mouseActiveButtons");
  const arr = Array.from(pressed);
  chips.innerHTML = arr.length
    ? arr.map((b) => `<span class="btn-chip">${escapeHtml(b)}</span>`).join("")
    : `<span class="muted">None pressed</span>`;

  pressed.forEach((b) => {
    if (!state.prevMouseButtons.has(b)) appendLogTo("mouseEventLog", `Mouse Pressed ${b}`);
  });
  state.prevMouseButtons.forEach((b) => {
    if (!pressed.has(b)) appendLogTo("mouseEventLog", `Mouse Released ${b}`);
  });
  state.prevMouseButtons = pressed;

  const bat = ms.battery || {};
  document.getElementById("wgc3BatPct").textContent = bat.pct !== undefined ? `${bat.pct}%` : "-%";
  document.getElementById("wgc3BatMv").textContent = bat.voltageMv !== undefined ? `${bat.voltageMv} mV` : "- mV";
  document.getElementById("wgc3LinkState").textContent = bat.link || (ms.connected ? "Connected" : "Offline");

  const cfg = ms.config || {};
  if (cfg.activeDpi) {
    document.getElementById("mouseActiveDpiBadge").textContent = `DPI: ${cfg.activeDpi} (Stage ${(cfg.activeStage || 0) + 1})`;
    const activeColor = cfg.stages?.[cfg.activeStage]?.color || "#2563eb";
    document.getElementById("mouseRgbArc").setAttribute("stroke", activeColor);
  }

  if (cfg.stages && !state.wgc3FormLoaded) {
    populateWgc3ConfigForm(cfg, ms.buttonActions || []);
    state.wgc3FormLoaded = true;
  }
}

function populateWgc3ConfigForm(cfg, actions) {
  document.getElementById("wgc3PollReadout").textContent = `${cfg.pollingHz || 1000} Hz`;
  document.querySelectorAll(".wgc3-poll-btn").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.hz) === Number(cfg.pollingHz));
  });
  document.getElementById("wgc3DebounceSlider").value = cfg.debounceMs || 8;
  document.getElementById("wgc3DebounceVal").textContent = `${cfg.debounceMs || 8} ms`;
  document.getElementById("wgc3RgbMode").value = String(cfg.rgb?.mode ?? 2);
  document.getElementById("wgc3RgbBrightness").value = cfg.rgb?.brightness ?? 128;
  document.getElementById("wgc3BrightVal").textContent = String(cfg.rgb?.brightness ?? 128);
  document.getElementById("wgc3RgbSpeed").value = String(cfg.rgb?.speed ?? 3);
  document.getElementById("wgc3RgbWireless").checked = cfg.rgb?.wirelessEnabled !== false;
  document.getElementById("wgc3StageCount").value = String(cfg.stageCount || 5);

  const dpiWrap = document.getElementById("wgc3DpiList");
  dpiWrap.innerHTML = "";
  (cfg.stages || []).slice(0, 6).forEach((st) => {
    const row = document.createElement("div");
    row.className = `dpi-row ${st.index === cfg.activeStage ? "active-stage" : ""}`;
    row.innerHTML = `
      <label class="inline-controls">
        <input type="radio" name="wgc3ActiveStage" value="${st.index}" ${st.index === cfg.activeStage ? "checked" : ""} />
        <strong>S${st.index + 1}</strong>
      </label>
      <input type="range" class="wgc3-dpi-slider" data-idx="${st.index}" min="200" max="10000" step="100" value="${st.dpi}" />
      <input type="number" class="num-input wgc3-dpi-num" data-idx="${st.index}" min="200" max="10000" step="100" value="${st.dpi}" />
      <input type="color" class="wgc3-dpi-color" data-idx="${st.index}" value="${st.color}" />
    `;
    dpiWrap.appendChild(row);
  });

  dpiWrap.querySelectorAll(".wgc3-dpi-slider").forEach((sl) => {
    sl.addEventListener("input", () => {
      const num = dpiWrap.querySelector(`.wgc3-dpi-num[data-idx="${sl.dataset.idx}"]`);
      if (num) num.value = sl.value;
    });
  });
  dpiWrap.querySelectorAll(".wgc3-dpi-num").forEach((num) => {
    num.addEventListener("input", () => {
      const sl = dpiWrap.querySelector(`.wgc3-dpi-slider[data-idx="${num.dataset.idx}"]`);
      if (sl) sl.value = num.value;
    });
  });

  const btnWrap = document.getElementById("wgc3ButtonsList");
  btnWrap.innerHTML = "";
  (cfg.buttons || []).forEach((b) => {
    const row = document.createElement("div");
    row.className = "btn-map-row";
    const opts = actions
      .map((a) => `<option value="${escapeHtml(a.id)}" ${a.id === b.actionId ? "selected" : ""}>${escapeHtml(a.label)}</option>`)
      .join("");
    row.innerHTML = `
      <span>${escapeHtml(b.physicalName)}</span>
      <select class="select-input wgc3-btn-map" data-bidx="${b.buttonIndex}">${opts}</select>
    `;
    btnWrap.appendChild(row);
  });
}

function drawGyroHorizon(pitchDeg, rollDeg) {
  const canvas = document.getElementById("gyroHorizon");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  const cx = w / 2;
  const cy = h / 2;
  ctx.clearRect(0, 0, w, h);

  ctx.save();
  ctx.beginPath();
  ctx.arc(cx, cy, cx - 4, 0, Math.PI * 2);
  ctx.clip();

  ctx.translate(cx, cy);
  ctx.rotate((rollDeg * Math.PI) / 180);
  const yOff = Math.max(-34, Math.min(34, pitchDeg * 0.7));

  ctx.fillStyle = "rgba(217, 160, 67, 0.14)";
  ctx.fillRect(-w, -h + yOff, w * 2, h);
  ctx.fillStyle = "rgba(209, 58, 32, 0.14)";
  ctx.fillRect(-w, yOff, w * 2, h);

  ctx.strokeStyle = getCssVar("--ochre", "#d9a043");
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(-w, yOff);
  ctx.lineTo(w, yOff);
  ctx.stroke();
  ctx.restore();

  ctx.strokeStyle = getCssVar("--border-strong", "#6b6b7a");
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.arc(cx, cy, cx - 4, 0, Math.PI * 2);
  ctx.stroke();
}

function drawSparkline(canvasId, history, color) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  ctx.strokeStyle = getCssVar("--border", "#2c2c34");
  ctx.lineWidth = 1;
  [0.25, 0.5, 0.75].forEach((f) => {
    const y = h * f;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
  });

  if (!history.length) return;
  const maxVal = Math.max(1000, ...history);
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  history.forEach((v, idx) => {
    const x = (idx / Math.max(1, history.length - 1)) * (w - 8) + 4;
    const y = h - 6 - (v / maxVal) * (h - 14);
    if (idx === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();
}

function updateStickLab(key, stick, canvasId, errId, driftId, secId, radId, color) {
  const lab = state.lab[key];
  const mag = stick.magnitude;

  if (mag >= 0.75) {
    const sector = Math.floor(((stick.angleDeg % 360) / 360) * 72) % 72;
    lab.sectors[sector] = Math.max(lab.sectors[sector], mag);
  }
  if (mag >= 0.15) {
    if (lab.points.length === 0) {
      lab.points.push([stick.nx, stick.ny]);
    } else {
      const [lx, ly] = lab.points[lab.points.length - 1];
      if (Math.hypot(stick.nx - lx, stick.ny - ly) > 0.025) {
        lab.points.push([stick.nx, stick.ny]);
        if (lab.points.length > 900) lab.points.shift();
      }
    }
  }

  let hitCount = 0;
  let errSum = 0;
  for (let i = 0; i < 72; i++) {
    if (lab.sectors[i] > 0) {
      hitCount++;
      errSum += Math.abs(lab.sectors[i] - 1.0);
    }
  }
  const avgErr = hitCount > 0 ? ((errSum / hitCount) * 100).toFixed(2) + "%" : "-";
  document.getElementById(errId).textContent = `Avg Error: ${avgErr}`;
  document.getElementById(secId).textContent = `${hitCount} / 72`;
  document.getElementById(radId).textContent = `${(mag * 100).toFixed(1)}%`;
  document.getElementById(driftId).textContent = mag < 0.25 ? `${(mag * 100).toFixed(2)}%` : "Active";

  const canvas = document.getElementById(canvasId);
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  const cx = w / 2;
  const cy = h / 2;
  const R = 132;
  ctx.clearRect(0, 0, w, h);

  ctx.strokeStyle = getCssVar("--border-strong", "#6b6b7a");
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.arc(cx, cy, R, 0, Math.PI * 2);
  ctx.stroke();

  ctx.strokeStyle = getCssVar("--border", "#2c2c34");
  ctx.beginPath();
  ctx.moveTo(cx - R - 10, cy);
  ctx.lineTo(cx + R + 10, cy);
  ctx.moveTo(cx, cy - R - 10);
  ctx.lineTo(cx, cy + R + 10);
  ctx.stroke();

  const dzR = R * (state.deadzonePct / 100);
  if (dzR > 0) {
    ctx.fillStyle = "rgba(217, 119, 6, 0.12)";
    ctx.strokeStyle = "rgba(217, 119, 6, 0.65)";
    ctx.beginPath();
    ctx.arc(cx, cy, dzR, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  ctx.strokeStyle = color;
  ctx.lineWidth = 1.8;
  ctx.beginPath();
  let started = false;
  for (let i = 0; i < 72; i++) {
    const val = lab.sectors[i];
    if (val > 0) {
      const ang = ((i + 0.5) / 72) * Math.PI * 2;
      const px = cx + Math.cos(ang) * val * R;
      const py = cy - Math.sin(ang) * val * R;
      if (!started) {
        ctx.moveTo(px, py);
        started = true;
      } else {
        ctx.lineTo(px, py);
      }
    }
  }
  if (started) ctx.stroke();

  ctx.fillStyle = "rgba(15, 23, 42, 0.25)";
  lab.points.forEach(([nx, ny]) => {
    ctx.fillRect(cx + nx * R - 1, cy - ny * R - 1, 2, 2);
  });

  const sx = cx + stick.nx * R;
  const sy = cy - stick.ny * R;
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(cx, cy);
  ctx.lineTo(sx, sy);
  ctx.stroke();

  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(sx, sy, 6, 0, Math.PI * 2);
  ctx.fill();
}

// Event Listeners
document.getElementById("btnRefreshHw").addEventListener("click", () => loadStatus(true));
document.getElementById("btnRescanDetails").addEventListener("click", () => loadStatus(true));
document.getElementById("btnResetMetrics").addEventListener("click", () => postJson("/api/diagnostics/reset", {}));
document.getElementById("btnClearLog").addEventListener("click", () => {
  document.getElementById("eventLog").innerHTML = "";
});

document.getElementById("dzSlider").addEventListener("input", (e) => {
  state.deadzonePct = Number(e.target.value);
  document.getElementById("dzLabel").textContent = `${state.deadzonePct}%`;
});

document.getElementById("btnResetLab").addEventListener("click", () => {
  state.lab.left = { sectors: new Float32Array(72), points: [] };
  state.lab.right = { sectors: new Float32Array(72), points: [] };
});

document.getElementById("trigThreshSlider").addEventListener("input", async (e) => {
  const pct = Number(e.target.value);
  document.getElementById("trigThreshLabel").textContent = `${pct}%`;
  await postJson("/api/gamepad/trigger-threshold", { pct });
});

document.getElementById("btnResetTriggers").addEventListener("click", async () => {
  state.peakLT = 0;
  state.peakRT = 0;
  await postJson("/api/diagnostics/reset", {});
});

document.getElementById("btnExportSnapshot").addEventListener("click", () => {
  const payload = {
    capturedAt: new Date().toISOString(),
    device: state.hardware?.detectedModel,
    xinput: state.latest,
    mouse: state.latest?.mouse,
    circularityLeftAvgError: document.getElementById("errLeftBadge").textContent,
    circularityRightAvgError: document.getElementById("errRightBadge").textContent,
    peakTriggersPct: { lt: state.peakLT, rt: state.peakRT },
  };
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `fantech-control-center-telemetry-${Date.now()}.json`;
  a.click();
});

// Rumble controls
const sliderL = document.getElementById("sliderLeftMotor");
const sliderR = document.getElementById("sliderRightMotor");
sliderL.addEventListener("input", () => {
  document.getElementById("leftMotorPct").textContent = `${sliderL.value}%`;
});
sliderR.addEventListener("input", () => {
  document.getElementById("rightMotorPct").textContent = `${sliderR.value}%`;
});
document.getElementById("btnApplyRumble").addEventListener("click", async () => {
  const left = Math.round((Number(sliderL.value) / 100) * 65535);
  const right = Math.round((Number(sliderR.value) / 100) * 65535);
  const durationMs = Number(document.getElementById("rumbleDuration").value);
  await postJson("/api/rumble", { left, right, durationMs });
});
document.getElementById("btnStopRumble").addEventListener("click", async () => {
  await postJson("/api/rumble/preset", { preset: "stop" });
});
document.querySelectorAll(".preset-card").forEach((btn) => {
  btn.addEventListener("click", async () => {
    await postJson("/api/rumble/preset", { preset: btn.dataset.preset });
  });
});

// KeyLinker BLE controls
document.getElementById("btnBleAutoConnect").addEventListener("click", async () => {
  document.getElementById("bleConnStatus").textContent = "Scanning & connecting to Fantech EOS PRO II S over BLE…";
  const res = await postJson("/api/gamepad/ble/autoconnect", {});
  if (!res.ok) {
    document.getElementById("bleConnStatus").textContent = `Auto-Connect: ${res.error}`;
  }
});

document.getElementById("btnScanBle").addEventListener("click", async () => {
  const out = document.getElementById("bleResults");
  out.style.display = "block";
  out.textContent = "Scanning BLE advertisements for 4 seconds…";
  const res = await postJson("/api/ble/scan", { durationSec: 4 });
  if (!res.ok) {
    out.innerHTML = `<span style="color:var(--red)">BLE unavailable: ${escapeHtml(res.error || "Unknown error")}. Turn on Windows Bluetooth.</span>`;
    return;
  }
  if (!res.devices || !res.devices.length) {
    out.textContent = "No BLE devices detected during scan.";
    return;
  }
  out.innerHTML = res.devices
    .map(
      (d) => `
      <div style="display:flex;justify-content:space-between;align-items:center;padding:6px 0;border-bottom:1px solid var(--border)">
        <div>
          <strong>${escapeHtml(d.name || "(Unnamed BLE Device)")}</strong>
          <span class="mono" style="margin-left:8px;color:var(--muted)">${escapeHtml(d.address)} · ${d.rssi} dBm</span>
          ${d.likelyController ? '<span class="tag tag-accent" style="margin-left:8px">Controller Match</span>' : ""}
        </div>
        <button class="btn btn-sm btn-primary ble-connect-btn" data-addr="${escapeHtml(d.address)}" data-name="${escapeHtml(d.name || "")}">Connect</button>
      </div>`
    )
    .join("");

  out.querySelectorAll(".ble-connect-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.textContent = "Connecting…";
      const cres = await postJson("/api/gamepad/ble/connect", {
        address: btn.dataset.addr,
        name: btn.dataset.name,
      });
      btn.textContent = cres.ok ? "Connected" : "Retry";
    });
  });
});

document.getElementById("btnBleDisconnect").addEventListener("click", () => postJson("/api/gamepad/ble/disconnect", {}));
document.getElementById("gpBleRgbBright").addEventListener("input", (e) => {
  document.getElementById("gpBleBrightVal").textContent = `${e.target.value}%`;
});
document.getElementById("btnBleApplyRgb").addEventListener("click", async () => {
  const hex = document.getElementById("gpBleRgbColor").value;
  await postJson("/api/gamepad/keylinker/config", {
    action: "rgb",
    mode: Number(document.getElementById("gpBleRgbMode").value),
    r: parseInt(hex.slice(1, 3), 16),
    g: parseInt(hex.slice(3, 5), 16),
    b: parseInt(hex.slice(5, 7), 16),
    brightness: Number(document.getElementById("gpBleRgbBright").value),
  });
});
document.getElementById("btnBleApplyDz").addEventListener("click", async () => {
  await postJson("/api/gamepad/keylinker/config", {
    action: "deadzone",
    leftDeadzone: Number(document.getElementById("gpBleDzL").value),
    rightDeadzone: Number(document.getElementById("gpBleDzR").value),
    leftOuter: Number(document.getElementById("gpBleDzOut").value),
    rightOuter: Number(document.getElementById("gpBleDzOut").value),
  });
});
document.getElementById("btnBleApplyTrig").addEventListener("click", async () => {
  await postJson("/api/gamepad/keylinker/config", {
    action: "triggers",
    leftMin: 0,
    leftMax: Number(document.getElementById("gpBleLtMax").value),
    rightMin: 0,
    rightMax: Number(document.getElementById("gpBleRtMax").value),
  });
});
document.getElementById("btnBleApplyPaddle").addEventListener("click", async () => {
  await postJson("/api/gamepad/keylinker/config", {
    action: "paddle",
    paddle: document.getElementById("gpBlePaddle").value,
    buttonCode: Number(document.getElementById("gpBlePaddleTarget").value),
  });
});
document.getElementById("btnBleApplyTurbo").addEventListener("click", async () => {
  let mask = 0;
  document.querySelectorAll("#gpTurboMatrix input:checked").forEach((cb) => {
    mask |= Number(cb.value);
  });
  await postJson("/api/gamepad/keylinker/config", {
    action: "turbo",
    buttonsMask: mask,
    speedHz: Number(document.getElementById("gpBleTurboHz").value),
    autoTurbo: document.getElementById("gpBleAutoTurbo").checked,
  });
});
document.getElementById("gpBleRumbleLevel").addEventListener("change", async (e) => {
  await postJson("/api/gamepad/keylinker/config", {
    action: "rumble_level",
    level: Number(e.target.value),
  });
});

// Mouse Monitor + Config Listeners
document.getElementById("btnResetMouseMetrics").addEventListener("click", () => postJson("/api/mouse/metrics/reset", {}));
document.getElementById("btnResetCpi").addEventListener("click", () => postJson("/api/mouse/cpi/reset", {}));
document.getElementById("btnClearMouseLog").addEventListener("click", () => {
  document.getElementById("mouseEventLog").innerHTML = "";
});

document.getElementById("btnMouseRefresh").addEventListener("click", async () => {
  state.wgc3FormLoaded = false;
  await postJson("/api/mouse/refresh", {});
});

document.getElementById("btnMouseExport").addEventListener("click", () => {
  const cfg = state.latest?.mouse?.config || {};
  const blob = new Blob([JSON.stringify(cfg, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `fantech-wgc3-profile-${Date.now()}.json`;
  a.click();
});

document.querySelectorAll(".wgc3-poll-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".wgc3-poll-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("wgc3PollReadout").textContent = `${btn.dataset.hz} Hz`;
  });
});

document.getElementById("wgc3DebounceSlider").addEventListener("input", (e) => {
  document.getElementById("wgc3DebounceVal").textContent = `${e.target.value} ms`;
});
document.getElementById("wgc3RgbBrightness").addEventListener("input", (e) => {
  document.getElementById("wgc3BrightVal").textContent = e.target.value;
});

document.getElementById("btnSaveMousePerf").addEventListener("click", async () => {
  const activePoll = document.querySelector(".wgc3-poll-btn.active");
  const pollingHz = Number(activePoll?.dataset.hz || 1000);
  const debounceMs = Number(document.getElementById("wgc3DebounceSlider").value);
  const rgb = {
    mode: Number(document.getElementById("wgc3RgbMode").value),
    brightness: Number(document.getElementById("wgc3RgbBrightness").value),
    speed: Number(document.getElementById("wgc3RgbSpeed").value),
    wirelessEnabled: document.getElementById("wgc3RgbWireless").checked,
  };
  const status = document.getElementById("mouseSaveStatus");
  status.textContent = "Saving...";
  state.wgc3FormLoaded = false;
  const res = await postJson("/api/mouse/config", { pollingHz, debounceMs, rgb });
  status.textContent = res.ok ? "Saved." : `Error: ${res.error}`;
});

document.getElementById("btnSaveMouseDpi").addEventListener("click", async () => {
  const stageCount = Number(document.getElementById("wgc3StageCount").value);
  const checked = document.querySelector('input[name="wgc3ActiveStage"]:checked');
  const activeStage = Number(checked?.value || 0);
  const stages = [];
  document.querySelectorAll(".wgc3-dpi-num").forEach((num) => {
    const idx = Number(num.dataset.idx);
    const col = document.querySelector(`.wgc3-dpi-color[data-idx="${idx}"]`)?.value || "#2563eb";
    stages.push({ index: idx, dpi: Number(num.value), color: col });
  });
  const status = document.getElementById("mouseSaveStatus");
  status.textContent = "Writing DPI stages…";
  state.wgc3FormLoaded = false;
  const res = await postJson("/api/mouse/config", { stageCount, activeStage, stages });
  status.textContent = res.ok ? "DPI stages saved!" : `Error: ${res.error}`;
});

document.getElementById("btnSaveMouseButtons").addEventListener("click", async () => {
  const buttons = [];
  document.querySelectorAll(".wgc3-btn-map").forEach((sel) => {
    buttons.push({ buttonIndex: Number(sel.dataset.bidx), actionId: sel.value });
  });
  const status = document.getElementById("mouseSaveStatus");
  status.textContent = "Writing button map…";
  state.wgc3FormLoaded = false;
  const res = await postJson("/api/mouse/config", { buttons });
  status.textContent = res.ok ? "Button map saved!" : `Error: ${res.error}`;
});

function updateCameraTelemetry(cam) {
  const wrap = document.getElementById("camUvcList");
  if (!wrap) return;
  const ctrls = cam.uvcControls || [];
  if (!ctrls.length) {
    if (state.uvcSignature !== "empty") {
      state.uvcSignature = "empty";
      wrap.innerHTML = `<div class="muted">No UVC camera controls detected.</div>`;
    }
    return;
  }
  const sig = ctrls.map((c) => `${c.key}:${c.min}:${c.max}:${c.supportsAuto}`).join("|");
  if (sig !== state.uvcSignature) {
    state.uvcSignature = sig;
    wrap.innerHTML = ctrls
      .map(
        (c) => `
      <div class="motor-box">
        <div class="motor-head">
          <span>${escapeHtml(c.label)}</span>
          <div class="inline-controls">
            <strong class="mono" id="uvcVal-${escapeHtml(c.key)}">${c.value}${escapeHtml(c.unit || "")}</strong>
            ${c.supportsAuto ? `<label class="inline-controls"><input type="checkbox" class="uvc-auto-chk" data-key="${escapeHtml(c.key)}" ${c.auto ? "checked" : ""}/> <span class="muted">Auto</span></label>` : ""}
          </div>
        </div>
        <input type="range" class="uvc-slider" data-key="${escapeHtml(c.key)}" data-unit="${escapeHtml(c.unit || "")}" min="${c.min}" max="${c.max}" step="${c.step || 1}" value="${c.value}" ${c.auto ? "disabled" : ""} />
      </div>`
      )
      .join("");

    wrap.querySelectorAll(".uvc-slider").forEach((sl) => {
      let timer = null;
      sl.addEventListener("input", () => {
        const lbl = document.getElementById(`uvcVal-${sl.dataset.key}`);
        if (lbl) lbl.textContent = `${sl.value}${sl.dataset.unit || ""}`;
        clearTimeout(timer);
        timer = setTimeout(async () => {
          const res = await postJson("/api/camera/uvc", { key: sl.dataset.key, value: Number(sl.value), auto: false });
          document.getElementById("camUvcStatus").textContent = res.ok ? `Updated ${sl.dataset.key}` : `Error: ${res.error}`;
        }, 70);
      });
    });

    wrap.querySelectorAll(".uvc-auto-chk").forEach((chk) => {
      chk.addEventListener("change", async () => {
        const sl = wrap.querySelector(`.uvc-slider[data-key="${chk.dataset.key}"]`);
        if (sl) sl.disabled = chk.checked;
        const res = await postJson("/api/camera/uvc", {
          key: chk.dataset.key,
          value: sl ? Number(sl.value) : undefined,
          auto: chk.checked,
        });
        document.getElementById("camUvcStatus").textContent = res.ok ? `Auto ${chk.dataset.key}: ${chk.checked}` : `Error: ${res.error}`;
      });
    });
  } else {
    ctrls.forEach((c) => {
      const sl = wrap.querySelector(`.uvc-slider[data-key="${c.key}"]`);
      const lbl = document.getElementById(`uvcVal-${c.key}`);
      const chk = wrap.querySelector(`.uvc-auto-chk[data-key="${c.key}"]`);
      if (sl && document.activeElement !== sl) sl.value = c.value;
      if (lbl && document.activeElement !== sl) lbl.textContent = `${c.value}${c.unit || ""}`;
      if (chk) {
        chk.checked = Boolean(c.auto);
        if (sl) sl.disabled = Boolean(c.auto);
      }
    });
  }
}

async function populateWebCameraList() {
  if (!navigator.mediaDevices?.enumerateDevices) return;
  const sel = document.getElementById("camDeviceSelect");
  if (!sel) return;
  const devs = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
  const prev = sel.value;
  sel.innerHTML = devs.length
    ? devs.map((d, i) => `<option value="${escapeHtml(d.deviceId)}">${escapeHtml(d.label || `Camera ${i + 1}`)}</option>`).join("")
    : `<option value="">No Web Camera</option>`;
  const match = devs.find((d) => /luminous|c30|fantech/i.test(d.label || ""));
  if (prev && devs.some((d) => d.deviceId === prev)) sel.value = prev;
  else if (match) sel.value = match.deviceId;
}

function applyWebCamTransform() {
  const v = document.getElementById("camVideo");
  if (!v) return;
  const mx = document.getElementById("camMirrorChk")?.checked ? -1 : 1;
  const my = document.getElementById("camFlipChk")?.checked ? -1 : 1;
  v.style.transform = `scale(${mx}, ${my})`;
  document.getElementById("camGridOverlay")?.classList.toggle("visible", Boolean(document.getElementById("camGridChk")?.checked));
}

async function startWebCamera() {
  stopWebCamera();
  const [w, h] = (document.getElementById("camResSelect")?.value || "1920x1080").split("x").map(Number);
  const devId = document.getElementById("camDeviceSelect")?.value;
  const constraints = {
    video: {
      ...(devId ? { deviceId: { exact: devId } } : {}),
      width: { ideal: w },
      height: { ideal: h },
    },
    audio: false,
  };
  try {
    state.camStream = await navigator.mediaDevices.getUserMedia(constraints);
    const v = document.getElementById("camVideo");
    v.srcObject = state.camStream;
    document.getElementById("camStandby").style.display = "none";
    document.getElementById("btnCamToggle").textContent = "Stop Preview";
    populateWebCameraList();
  } catch (err) {
    document.getElementById("camStandby").textContent = `Camera error: ${err.message}`;
    document.getElementById("camStandby").style.display = "block";
  }
}

function stopWebCamera() {
  if (state.camStream) {
    state.camStream.getTracks().forEach((t) => t.stop());
    state.camStream = null;
  }
  const v = document.getElementById("camVideo");
  if (v) v.srcObject = null;
  const sb = document.getElementById("camStandby");
  if (sb) sb.style.display = "block";
  const btn = document.getElementById("btnCamToggle");
  if (btn) btn.textContent = "Start Preview";
}

document.getElementById("btnCamToggle")?.addEventListener("click", () => {
  if (state.camStream) stopWebCamera();
  else startWebCamera();
});
["camMirrorChk", "camFlipChk", "camGridChk"].forEach((id) => {
  document.getElementById(id)?.addEventListener("change", applyWebCamTransform);
});
document.getElementById("camResSelect")?.addEventListener("change", () => {
  if (state.camStream) startWebCamera();
});
document.getElementById("btnCamSnap")?.addEventListener("click", () => {
  const v = document.getElementById("camVideo");
  if (!v || !v.videoWidth) return;
  const c = document.createElement("canvas");
  c.width = v.videoWidth;
  c.height = v.videoHeight;
  const ctx = c.getContext("2d");
  ctx.translate(document.getElementById("camMirrorChk")?.checked ? c.width : 0, document.getElementById("camFlipChk")?.checked ? c.height : 0);
  ctx.scale(document.getElementById("camMirrorChk")?.checked ? -1 : 1, document.getElementById("camFlipChk")?.checked ? -1 : 1);
  ctx.drawImage(v, 0, 0);
  const a = document.createElement("a");
  a.href = c.toDataURL("image/png");
  a.download = `fantech-c30-${Date.now()}.png`;
  a.click();
});
document.getElementById("btnCamRefreshUvc")?.addEventListener("click", () => postJson("/api/camera/refresh", {}));
document.getElementById("btnCamResetUvc")?.addEventListener("click", async () => {
  const res = await postJson("/api/camera/reset", {});
  if (res.snapshot) updateCameraTelemetry(res.snapshot);
});
document.querySelectorAll(".cam-preset-btn").forEach((b) => {
  b.addEventListener("click", async () => {
    const res = await postJson("/api/camera/preset", { preset: b.dataset.preset });
    if (res.snapshot) updateCameraTelemetry(res.snapshot);
  });
});
document.getElementById("btnCamMicToggle")?.addEventListener("click", async () => {
  const btn = document.getElementById("btnCamMicToggle");
  if (state.micStream) {
    cancelAnimationFrame(state.micRaf);
    state.micStream.getTracks().forEach((t) => t.stop());
    state.micStream = null;
    document.getElementById("camMicBar").style.width = "0%";
    document.getElementById("camMicStatus").textContent = "Idle";
    btn.textContent = "Test Mic";
    return;
  }
  try {
    state.micStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
    const ac = new AudioContext();
    const src = ac.createMediaStreamSource(state.micStream);
    const analyser = ac.createAnalyser();
    analyser.fftSize = 256;
    src.connect(analyser);
    const buf = new Uint8Array(analyser.frequencyBinCount);
    btn.textContent = "Stop Mic";
    document.getElementById("camMicStatus").textContent = "Listening…";
    const tickMic = () => {
      if (!state.micStream) return;
      analyser.getByteTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i++) {
        const d = (buf[i] - 128) / 128;
        sum += d * d;
      }
      const pct = Math.min(100, Math.sqrt(sum / buf.length) * 320);
      document.getElementById("camMicBar").style.width = `${pct.toFixed(1)}%`;
      state.micRaf = requestAnimationFrame(tickMic);
    };
    tickMic();
  } catch (err) {
    document.getElementById("camMicStatus").textContent = `Mic error: ${err.message}`;
  }
});

function startStream() {
  const es = new EventSource("/api/stream");
  es.onmessage = (evt) => {
    try {
      const snap = JSON.parse(evt.data);
      updateTelemetry(snap);
    } catch (_) {}
  };
  es.onerror = () => {
    setTimeout(() => {
      if (es.readyState === EventSource.CLOSED) startStream();
    }, 1500);
  };
}

loadStatus(false);
startStream();
