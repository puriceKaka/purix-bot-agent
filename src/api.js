const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/+$/, '');

async function get(path) {
  const response = await fetch(`${API_BASE_URL}${path}`, { headers: { Accept: 'application/json' } });
  if (response.status === 204) return null;
  if (!response.ok) throw new Error(`API request failed (${response.status})`);
  return response.json();
}

export const getHealth = () => get('/health');
export const getSymbols = () => get('/symbols');
export const getBars = (params) => {
  const query = new URLSearchParams(params);
  return get(`/bars?${query.toString()}`);
};
export const getRawBars = (symbol, timeframe = 'M5', limit = 500) => {
  const query = new URLSearchParams({ symbol, timeframe, limit: String(limit) });
  return get(`/raw-bars?${query.toString()}`);
};
export const getIngestionRuns = () => get('/ingestion-runs');
export const getExperiments = () => get('/experiments');
export const getCandleBaseline = () => get('/research/candle-baseline?symbol=EURUSD&timeframe=M5');
export const getLatestIntegrity = () => get('/integrity/latest');
