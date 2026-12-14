const statusBadge = document.getElementById('statusBadge');
const statusText = document.getElementById('statusText');
const latencyText = document.getElementById('latencyText');
const lastPingText = document.getElementById('lastPingText');
const countText = document.getElementById('countText');
const enabledToggle = document.getElementById('enabledToggle');
const intervalSelect = document.getElementById('intervalSelect');
const pingNowBtn = document.getElementById('pingNowBtn');

async function renderState() {
  const state = await chrome.storage.local.get({
    enabled: true,
    intervalSeconds: 15,
    lastStatus: 'Not pinged yet',
    lastOk: true,
    lastLatencyMs: null,
    lastPingAt: null,
    pingCount: 0,
  });

  enabledToggle.checked = state.enabled;
  intervalSelect.value = String(state.intervalSeconds);
  statusText.textContent = state.lastStatus;
  latencyText.textContent = state.lastLatencyMs != null ? `${state.lastLatencyMs} ms` : '—';
  lastPingText.textContent = state.lastPingAt ? new Date(state.lastPingAt).toLocaleTimeString() : '—';
  countText.textContent = String(state.pingCount || 0);

  if (!state.enabled) {
    statusBadge.textContent = 'Paused';
    statusBadge.className = 'badge badge-err';
  } else if (state.lastOk) {
    statusBadge.textContent = 'Awake';
    statusBadge.className = 'badge badge-ok';
  } else {
    statusBadge.textContent = 'Waking';
    statusBadge.className = 'badge badge-err';
  }
}

enabledToggle.addEventListener('change', () => {
  chrome.runtime.sendMessage(
    { type: 'UPDATE_CONFIG', payload: { enabled: enabledToggle.checked } },
    () => renderState()
  );
});

intervalSelect.addEventListener('change', () => {
  chrome.runtime.sendMessage(
    { type: 'UPDATE_CONFIG', payload: { intervalSeconds: Number(intervalSelect.value) } },
    () => renderState()
  );
});

pingNowBtn.addEventListener('click', () => {
  pingNowBtn.textContent = 'Pinging...';
  chrome.runtime.sendMessage({ type: 'PING_NOW' }, () => {
    pingNowBtn.textContent = 'Ping Now';
    renderState();
  });
});

renderState();
