const DEFAULT_HEALTH_URL = 'https://marketlens-backend-abv8.onrender.com/health';
const ALARM_NAME = 'marketlens-keep-alive';

async function getConfig() {
  const data = await chrome.storage.local.get({
    enabled: true,
    healthUrl: DEFAULT_HEALTH_URL,
    intervalSeconds: 15,
  });
  return data;
}

async function pingBackend() {
  const { enabled, healthUrl } = await getConfig();
  if (!enabled) return;

  const start = Date.now();
  try {
    const res = await fetch(healthUrl, {
      method: 'GET',
      cache: 'no-store',
    });
    const latencyMs = Date.now() - start;
    const prev = await chrome.storage.local.get({ pingCount: 0 });
    await chrome.storage.local.set({
      lastStatus: res.ok ? 'Online' : `HTTP ${res.status}`,
      lastOk: res.ok,
      lastLatencyMs: latencyMs,
      lastPingAt: new Date().toISOString(),
      pingCount: prev.pingCount + 1,
    });
  } catch (err) {
    const latencyMs = Date.now() - start;
    await chrome.storage.local.set({
      lastStatus: 'Waking / Unreachable',
      lastOk: false,
      lastLatencyMs: latencyMs,
      lastPingAt: new Date().toISOString(),
      lastError: err?.message || 'Network error',
    });
  }
}

async function setupAlarm() {
  await chrome.alarms.clear(ALARM_NAME);
  const { enabled, intervalSeconds } = await getConfig();
  if (!enabled) return;

  // Chrome 120+ / Edge 120+ supports 0.5 min (30s) minimum alarm period; fallback to 1 min on older builds
  const periodMinutes = Math.max(0.5, intervalSeconds / 60);
  try {
    chrome.alarms.create(ALARM_NAME, {
      delayInMinutes: 0.1,
      periodInMinutes: periodMinutes,
    });
  } catch {
    chrome.alarms.create(ALARM_NAME, {
      delayInMinutes: 0.5,
      periodInMinutes: 1,
    });
  }
}

chrome.runtime.onInstalled.addListener(async () => {
  await setupAlarm();
  await pingBackend();
});

chrome.runtime.onStartup.addListener(async () => {
  await setupAlarm();
  await pingBackend();
});

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name !== ALARM_NAME) return;
  const { enabled, intervalSeconds } = await getConfig();
  if (!enabled) return;

  await pingBackend();

  // If user chose 15s, also fire one follow-up ping 15s later within the 30s alarm cycle
  if (intervalSeconds <= 15) {
    setTimeout(() => {
      pingBackend();
    }, 15000);
  }
});

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === 'PING_NOW') {
    pingBackend().then(() => sendResponse({ ok: true }));
    return true;
  }
  if (msg?.type === 'UPDATE_CONFIG') {
    chrome.storage.local.set(msg.payload || {}).then(async () => {
      await setupAlarm();
      if (msg.payload?.enabled !== false) {
        await pingBackend();
      }
      sendResponse({ ok: true });
    });
    return true;
  }
  return false;
});
