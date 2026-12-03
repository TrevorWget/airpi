const state = { metric: "co2", range: "24h", live: null, points: [] };

const $ = (id) => document.getElementById(id);

function text(id, value) {
  $(id).textContent = value;
}

async function refreshLive() {
  const response = await fetch("/api/live");
  if (!response.ok) throw new Error("Live readings are unavailable.");
  const live = await response.json();
  state.live = live;
  $("mark").className = "mark " + (live.status || "unknown");
  const deviceName = live.device_name || "AirPi";
  text("device-name", deviceName);
  document.title = deviceName;
  const unit = live.unit === "C" ? "°C" : "°F";
  if (live.warming_up || live.co2_ppm == null) {
    $("co2").innerHTML = "—<small>ppm</small>";
    $("temp").textContent = "—";
    $("humidity").innerHTML = "—<small>%</small>";
    $("status").className = "pill unknown";
    $("status").textContent = "Warming up";
    $("age").textContent = "The SCD41 publishes its first sample about 5 seconds after power-up.";
  } else {
    $("co2").innerHTML = `${live.co2_ppm}<small>ppm</small>`;
    const temp = live.unit === "C" ? live.temp_c : live.temp_f;
    $("temp").textContent = `${Number(temp).toFixed(1)}${unit}`;
    $("humidity").innerHTML = `${Number(live.humidity_pct).toFixed(0)}<small>%</small>`;
    $("status").className = "pill " + live.status;
    $("status").textContent = live.status_label;
    const age = live.age_s == null ? "" : `Updated ${Math.round(live.age_s)}s ago.`;
    const stale = live.stale ? " Reading is stale." : "";
    $("age").textContent = `${age}${stale} ${live.night ? "Night schedule is active." : ""}`.trim();
  }
  $("temp-note").textContent = live.unit === "C" ? "Celsius." : "Fahrenheit.";
  const banner = $("banner");
  if (live.error) {
    banner.hidden = false;
    banner.textContent = live.error;
  } else {
    banner.hidden = true;
  }
  $("screen-label").textContent = live.screen_title || "Panel";
  $("dial").hidden = !live.simulate;
  const subtitle = [];
  if (live.simulate) subtitle.push("Simulated");
  if (live.ip) subtitle.push(live.url.replace(/\/$/, ""));
  $("subtitle").textContent = subtitle.join(" · ") || "Desk air";
}

async function refreshHistory() {
  const response = await fetch(`/api/history?range=${encodeURIComponent(state.range)}`);
  if (!response.ok) throw new Error("History is unavailable.");
  const payload = await response.json();
  state.points = payload.points || [];
  drawChart();
}

function metricValue(point) {
  if (state.metric === "temp") {
    return state.live && state.live.unit === "C" ? point.temp_c : point.temp_f;
  }
  if (state.metric === "humidity") return point.humidity;
  return point.co2;
}

function metricColor(value) {
  if (state.metric === "temp") return "#fb923c";
  if (state.metric === "humidity") return "#60a5fa";
  const bands = (state.live && state.live.bands) || { good_below_ppm: 800, moderate_below_ppm: 1200 };
  if (value < bands.good_below_ppm) return "#34d399";
  if (value <= bands.moderate_below_ppm) return "#fbbf24";
  return "#f87171";
}

function drawChart() {
  const canvas = $("chart");
  const empty = $("chart-empty");
  const points = state.points;
  if (!points.length) {
    canvas.hidden = true;
    empty.hidden = false;
    return;
  }
  canvas.hidden = false;
  empty.hidden = true;
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(320, rect.width || 960);
  const height = 280;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(height * dpr);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);

  const values = points.map(metricValue);
  let min = Math.min(...values);
  let max = Math.max(...values);
  if (state.metric === "co2" && state.live) {
    min = Math.min(min, state.live.bands.good_below_ppm);
    max = Math.max(max, state.live.bands.moderate_below_ppm);
  }
  const pad = Math.max(1, (max - min) * 0.12);
  min -= pad;
  max += pad;

  const left = 54;
  const right = width - 16;
  const top = 16;
  const bottom = height - 32;
  const xAt = (index) => left + ((right - left) * index) / Math.max(1, points.length - 1);
  const yAt = (value) => bottom - ((value - min) / (max - min)) * (bottom - top);

  ctx.strokeStyle = "#2a3140";
  ctx.lineWidth = 1;
  ctx.font = "12px DejaVu Sans, sans-serif";
  ctx.fillStyle = "#9aa3b2";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let tick = 0; tick < 4; tick += 1) {
    const value = min + ((max - min) * (3 - tick)) / 3;
    const y = yAt(value);
    ctx.beginPath();
    ctx.moveTo(left, y);
    ctx.lineTo(right, y);
    ctx.stroke();
    ctx.fillText(formatTickValue(value), left - 8, y);
  }

  if (state.metric === "co2" && state.live) {
    for (const limit of [state.live.bands.good_below_ppm, state.live.bands.moderate_below_ppm]) {
      if (limit < min || limit > max) continue;
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = limit === state.live.bands.good_below_ppm ? "rgba(52,211,153,0.7)" : "rgba(251,191,36,0.7)";
      ctx.beginPath();
      const y = yAt(limit);
      ctx.moveTo(left, y);
      ctx.lineTo(right, y);
      ctx.stroke();
      ctx.restore();
    }
  }

  ctx.lineWidth = 2;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  for (let index = 1; index < points.length; index += 1) {
    ctx.strokeStyle = metricColor(values[index]);
    ctx.beginPath();
    ctx.moveTo(xAt(index - 1), yAt(values[index - 1]));
    ctx.lineTo(xAt(index), yAt(values[index]));
    ctx.stroke();
  }

  ctx.fillStyle = "#9aa3b2";
  ctx.textBaseline = "top";
  const stamps = [0, Math.floor(points.length / 2), points.length - 1];
  for (const index of stamps) {
    let x = xAt(index);
    ctx.textAlign = "center";
    if (index === 0) {
      ctx.textAlign = "left";
      x = left;
    } else if (index === points.length - 1) {
      ctx.textAlign = "right";
      x = right;
    }
    ctx.fillText(formatTime(points[index].t), x, bottom + 10);
  }
}

function formatTickValue(value) {
  if (state.metric === "co2") return String(Math.round(value));
  return value.toFixed(1);
}

function formatTime(unix) {
  const date = new Date(unix * 1000);
  if (state.range === "7d") {
    return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }
  return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hour12: false });
}

function localInput(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function wire() {
  for (const button of document.querySelectorAll("#metric button")) {
    button.addEventListener("click", () => {
      state.metric = button.dataset.metric;
      for (const peer of document.querySelectorAll("#metric button")) peer.classList.toggle("active", peer === button);
      drawChart();
    });
  }
  for (const button of document.querySelectorAll("#range button")) {
    button.addEventListener("click", async () => {
      state.range = button.dataset.range;
      for (const peer of document.querySelectorAll("#range button")) peer.classList.toggle("active", peer === button);
      await refreshHistory();
    });
  }
  const now = new Date();
  const start = new Date(now.getTime() - 24 * 3600 * 1000);
  $("from").value = localInput(start);
  $("to").value = localInput(now);
  $("export").addEventListener("submit", (event) => {
    event.preventDefault();
    const from = new Date($("from").value);
    const to = new Date($("to").value);
    if (!(from < to)) {
      $("export-error").textContent = "The end has to be after the start.";
      return;
    }
    $("export-error").textContent = "";
    window.location = `/api/export.csv?start=${Math.floor(from.getTime() / 1000)}&end=${Math.floor(to.getTime() / 1000)}`;
  });
  $("turn-back").addEventListener("click", () => turn(-1));
  $("turn-forward").addEventListener("click", () => turn(1));
  window.addEventListener("resize", drawChart);
}

async function turn(steps) {
  const response = await fetch("/api/sim/turn", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ steps }),
  });
  if (!response.ok) return;
  const payload = await response.json();
  $("screen-label").textContent = payload.title;
  $("panel").src = `/frame.png?t=${Date.now()}`;
}

async function tick() {
  try {
    await refreshLive();
    $("panel").src = `/frame.png?t=${Date.now()}`;
  } catch (error) {
    $("banner").hidden = false;
    $("banner").textContent = error.message;
  }
}

wire();
refreshHistory().catch((error) => {
  $("banner").hidden = false;
  $("banner").textContent = error.message;
});
tick();
setInterval(tick, 5000);
setInterval(() => {
  refreshHistory().catch(() => {});
}, 60000);
