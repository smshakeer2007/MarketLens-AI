# MarketLens AI Keep-Alive Browser Extension

Keeps the Render backend (`https://marketlens-backend-abv8.onrender.com/health`) warm in the background while your browser is open so MarketLens AI loads immediately without waiting for a cold start.

## How to Install (Chrome / Edge / Brave)

1. Open `chrome://extensions` (or `edge://extensions` in Microsoft Edge).
2. Turn **ON** **Developer mode** (toggle in the top-right corner).
3. Click **Load unpacked** and select this folder:
   `keep-alive-extension`

## Features
- Pings `/health` automatically every **15 seconds** (configurable: 15s, 30s, 1m, 5m).
- Shows live backend status, latency (`ms`), last ping time, and total ping count.
- Includes a **Ping Now** button, an **Enable/Pause** toggle, and a quick **Open MarketLens AI** button.
