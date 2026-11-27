import { useState, useEffect, useRef } from 'react';

export interface LiveTickData {
  price: number;
  change: number;
  changePercent: number;
  volume: number;
  direction: 'up' | 'down' | 'flat';
  lastTickTime: number;
  isConnected: boolean;
  isMarketOpen: boolean;
  marketStatus: string;
  tickCount: number;
}

/**
 * Checks whether the exchange corresponding to the ticker is currently open.
 * - Crypto (-USD, BTC, ETH): 24/7
 * - Indian Equities (.NS, .BO, ^NSEI, ^BSESN): Mon-Fri 09:15 - 15:30 IST
 * - US Equities (default): Mon-Fri 09:30 - 16:00 ET
 */
export const checkClientMarketOpen = (ticker: string): boolean => {
  if (!ticker) return false;
  const t = ticker.toUpperCase();
  if (t.includes('-USD') || t === 'BTC' || t === 'ETH' || t === 'SOL') return true;

  const now = new Date();

  // Indian Stock Market (NSE / BSE)
  if (t.endsWith('.NS') || t.endsWith('.BO') || t.startsWith('^NSE') || t.startsWith('^BSE')) {
    try {
      const istString = now.toLocaleString('en-US', { timeZone: 'Asia/Kolkata' });
      const istDate = new Date(istString);
      const day = istDate.getDay(); // 0 = Sunday, 6 = Saturday
      if (day === 0 || day === 6) return false;
      const totalMinutes = istDate.getHours() * 60 + istDate.getMinutes();
      // 9:15 AM (555 mins) to 3:30 PM (930 mins)
      return totalMinutes >= 555 && totalMinutes <= 930;
    } catch {
      return false;
    }
  }

  // US Equities (NYSE / NASDAQ)
  try {
    const nyString = now.toLocaleString('en-US', { timeZone: 'America/New_York' });
    const nyDate = new Date(nyString);
    const day = nyDate.getDay();
    if (day === 0 || day === 6) return false;
    const totalMinutes = nyDate.getHours() * 60 + nyDate.getMinutes();
    // 9:30 AM (570 mins) to 4:00 PM (960 mins)
    return totalMinutes >= 570 && totalMinutes <= 960;
  } catch {
    return false;
  }
};

export const useLiveTicker = (
  ticker: string,
  initialPrice?: number,
  initialChange?: number,
  initialChangePercent?: number,
  initialVolume?: number
): LiveTickData => {
  const initialOpen = checkClientMarketOpen(ticker);

  const [price, setPrice] = useState<number>(initialPrice ?? 0);
  const [change, setChange] = useState<number>(initialChange ?? 0);
  const [changePercent, setChangePercent] = useState<number>(initialChangePercent ?? 0);
  const [volume, setVolume] = useState<number>(initialVolume ?? 0);
  const [direction, setDirection] = useState<'up' | 'down' | 'flat'>('flat');
  const [lastTickTime, setLastTickTime] = useState<number>(Date.now());
  const [isConnected, setIsConnected] = useState<boolean>(false);
  const [isMarketOpen, setIsMarketOpen] = useState<boolean>(initialOpen);
  const [marketStatus, setMarketStatus] = useState<string>(initialOpen ? 'Market Open' : 'Market Closed');
  const [tickCount, setTickCount] = useState<number>(0);

  const socketRef = useRef<WebSocket | null>(null);

  // Sync with initial props if loaded
  useEffect(() => {
    if (initialPrice && price === 0) setPrice(initialPrice);
    if (initialChange !== undefined && change === 0) setChange(initialChange);
    if (initialChangePercent !== undefined && changePercent === 0) setChangePercent(initialChangePercent);
    if (initialVolume && volume === 0) setVolume(initialVolume);
  }, [initialPrice, initialChange, initialChangePercent, initialVolume, price, change, changePercent, volume]);

  useEffect(() => {
    if (!ticker) return;

    // Periodically evaluate market hours status
    const currentOpen = checkClientMarketOpen(ticker);
    setIsMarketOpen(currentOpen);
    setMarketStatus(currentOpen ? 'Market Open' : 'Market Closed');

    let isMounted = true;
    let reconnectTimeout: any = null;

    const connectWebSocket = () => {
      // Determine ws protocol and host
      const isHttps = window.location.protocol === 'https:';
      const wsProtocol = isHttps ? 'wss:' : 'ws:';
      // In dev backend runs on port 8000, in prod uses live Render backend
      const wsHost =
        import.meta.env.VITE_WS_URL ||
        (import.meta.env.DEV ? '127.0.0.1:8000' : 'marketlens-backend-abv8.onrender.com');
      const wsUrl = `${wsProtocol}//${wsHost}/api/v1/stocks/${encodeURIComponent(ticker)}/live-ws`;

      try {
        const socket = new WebSocket(wsUrl);
        socketRef.current = socket;

        socket.onopen = () => {
          if (!isMounted) return;
          setIsConnected(true);
        };

        socket.onmessage = (event) => {
          if (!isMounted) return;
          try {
            const data = JSON.parse(event.data);
            if (data) {
              const marketIsOpen = data.is_market_open !== undefined ? Boolean(data.is_market_open) : checkClientMarketOpen(ticker);
              setIsMarketOpen(marketIsOpen);
              setMarketStatus(data.market_status || (marketIsOpen ? 'Market Open' : 'Market Closed'));

              // When market is closed, DO NOT accept simulated price fluctuation; keep static official closing price
              if (!marketIsOpen) {
                if (data.price !== undefined) {
                  setPrice(data.price);
                  setChange(data.change ?? 0);
                  setChangePercent(data.change_percent ?? 0);
                  setVolume(data.volume ?? 0);
                }
                setDirection('flat');
                setLastTickTime(data.timestamp || Date.now());
                return;
              }

              // Active market open: accept live updates
              if (data.price !== undefined) {
                setPrice(data.price);
                setChange(data.change);
                setChangePercent(data.change_percent);
                setVolume(data.volume);
                setDirection(data.direction || 'flat');
                setLastTickTime(data.timestamp || Date.now());
                setTickCount((prev) => prev + 1);
              }
            }
          } catch (e) {
            console.error('Error parsing live tick message:', e);
          }
        };

        socket.onclose = () => {
          if (!isMounted) return;
          setIsConnected(false);
          reconnectTimeout = setTimeout(connectWebSocket, 3000);
        };

        socket.onerror = () => {
          if (socket.readyState === WebSocket.OPEN) {
            socket.close();
          }
        };
      } catch (err) {
        console.error('Failed to create WebSocket connection:', err);
        reconnectTimeout = setTimeout(connectWebSocket, 4000);
      }
    };

    connectWebSocket();

    return () => {
      isMounted = false;
      if (reconnectTimeout) clearTimeout(reconnectTimeout);
      if (socketRef.current) {
        socketRef.current.close();
      }
    };
  }, [ticker]);

  return {
    price,
    change,
    changePercent,
    volume,
    direction,
    lastTickTime,
    isConnected,
    isMarketOpen,
    marketStatus,
    tickCount,
  };
};
