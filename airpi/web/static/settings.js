const $ = (id) => document.getElementById(id);

function val(id) {
  return $(id).value.trim();
}

function num(id) {
  return Number($(id).value);
}

function on(id) {
  return $(id).checked;
}

function showList(id, items, className) {
  const node = $(id);
  if (!items.length) {
    node.hidden = true;
    node.textContent = "";
    return;
  }
  node.hidden = false;
  node.className = className;
  node.textContent = items.join(" ");
}

function payloadFromForm() {
  return {
    device: { name: val("device-name") },
    units: { temperature: val("unit") },
    bands: {
      good_below_ppm: num("band-good"),
      moderate_below_ppm: num("band-moderate"),
    },
    display: {
      brightness: num("day-lcd") / 100,
      rotation: num("rotation"),
    },
    encoder: { led_brightness: num("day-led") / 100 },
    night: {
      enabled: on("night-enabled"),
      start: val("night-start"),
      end: val("night-end"),
      fade_minutes: num("night-fade"),
      lcd_brightness: num("night-lcd") / 100,
      led_brightness: num("night-led") / 100,
    },
    sensor: {
      temperature_offset_c: num("offset"),
      altitude_m: num("altitude"),
      pressure_hpa: num("pressure"),
      asc_enabled: on("asc"),
      interval_s: num("interval"),
    },
    storage: {
      raw_retention_days: num("raw-days"),
      rollup_retention_days: num("rollup-days"),
    },
    mqtt: {
      enabled: on("mqtt-enabled"),
      host: val("mqtt-host"),
      port: num("mqtt-port"),
      username: val("mqtt-user"),
      password: val("mqtt-password"),
      topic_prefix: val("mqtt-prefix"),
      discovery_prefix: val("mqtt-discovery"),
    },
    alerts: {
      enabled: on("alerts-enabled"),
      threshold_ppm: num("threshold"),
      hysteresis_ppm: num("hysteresis"),
      cooldown_s: Math.round(num("cooldown-min") * 60),
      notify_recovery: on("recovery"),
      discord: { enabled: on("discord-enabled"), webhook_url: val("discord-url") },
      ntfy: {
        enabled: on("ntfy-enabled"),
        server: val("ntfy-server"),
        topic: val("ntfy-topic"),
        token: val("ntfy-token"),
      },
      webhook: { enabled: on("webhook-enabled"), url: val("webhook-url") },
    },
  };
}

function fill(config) {
  $("device-name").value = config.device.name;
  $("unit").value = config.units.temperature;
  $("band-good").value = config.bands.good_below_ppm;
  $("band-moderate").value = config.bands.moderate_below_ppm;
  $("night-enabled").checked = config.night.enabled;
  $("night-start").value = config.night.start;
  $("night-end").value = config.night.end;
  $("night-fade").value = config.night.fade_minutes;
  $("day-lcd").value = Math.round(config.display.brightness * 100);
  $("day-led").value = Math.round(config.encoder.led_brightness * 100);
  $("night-lcd").value = Math.round(config.night.lcd_brightness * 100);
  $("night-led").value = Math.round(config.night.led_brightness * 100);
  $("offset").value = config.sensor.temperature_offset_c;
  $("altitude").value = config.sensor.altitude_m;
  $("pressure").value = config.sensor.pressure_hpa;
  $("asc").checked = config.sensor.asc_enabled;
  $("interval").value = config.sensor.interval_s;
  $("raw-days").value = config.storage.raw_retention_days;
  $("rollup-days").value = config.storage.rollup_retention_days;
  $("rotation").value = String(config.display.rotation);
  $("alerts-enabled").checked = config.alerts.enabled;
  $("recovery").checked = config.alerts.notify_recovery;
  $("threshold").value = config.alerts.threshold_ppm;
  $("hysteresis").value = config.alerts.hysteresis_ppm;
  $("cooldown-min").value = Math.round(config.alerts.cooldown_s / 60);
  $("discord-enabled").checked = config.alerts.discord.enabled;
  $("discord-url").value = config.alerts.discord.webhook_url;
  $("ntfy-enabled").checked = config.alerts.ntfy.enabled;
  $("ntfy-server").value = config.alerts.ntfy.server;
  $("ntfy-topic").value = config.alerts.ntfy.topic;
  $("ntfy-token").value = config.alerts.ntfy.token;
  $("webhook-enabled").checked = config.alerts.webhook.enabled;
  $("webhook-url").value = config.alerts.webhook.url;
  $("mqtt-enabled").checked = config.mqtt.enabled;
  $("mqtt-host").value = config.mqtt.host;
  $("mqtt-port").value = config.mqtt.port;
  $("mqtt-user").value = config.mqtt.username;
  $("mqtt-password").value = config.mqtt.password;
  $("mqtt-prefix").value = config.mqtt.topic_prefix;
  $("mqtt-discovery").value = config.mqtt.discovery_prefix;
}

async function load() {
  const response = await fetch("/api/settings");
  if (!response.ok) throw new Error("Could not load settings.");
  fill(await response.json());
}

$("settings").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = $("save");
  button.disabled = true;
  $("save-note").textContent = "Saving…";
  try {
    const response = await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payloadFromForm()),
    });
    const body = await response.json();
    if (!response.ok) {
      showList("form-errors", (body.errors || []).map((item) => item.message), "banner error");
      showList("form-warnings", [], "banner");
      $("save-note").textContent = "Not saved.";
      return;
    }
    showList("form-errors", [], "banner error");
    showList("form-warnings", body.warnings || [], "banner");
    fill(body.config);
    $("save-note").textContent = "Saved.";
  } catch (error) {
    showList("form-errors", [error.message], "banner error");
    $("save-note").textContent = "Not saved.";
  } finally {
    button.disabled = false;
  }
});

$("test-alert").addEventListener("click", async () => {
  $("test-result").textContent = "Sending…";
  const response = await fetch("/api/alerts/test", { method: "POST" });
  const body = await response.json();
  const lines = (body.results || []).map((item) => `${item.channel}: ${item.ok ? "sent" : item.error}`);
  $("test-result").textContent = lines.join(" · ") || "No response.";
});

$("frc-button").addEventListener("click", async () => {
  $("frc-result").textContent = "Sending the command…";
  const response = await fetch("/api/sensor/recalibrate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target_ppm: num("frc-target"), confirm: on("frc-confirm") }),
  });
  const body = await response.json();
  if (!response.ok) {
    $("frc-result").textContent = (body.errors || []).map((item) => item.message).join(" ");
    return;
  }
  const note = body.simulated ? " Simulated sensor; nothing was written to hardware." : "";
  $("frc-result").textContent = `Recalibrated toward ${body.target_ppm} ppm. Correction ${body.correction}.${note}`;
});

load().catch((error) => {
  showList("form-errors", [error.message], "banner error");
});
