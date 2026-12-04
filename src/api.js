async function get(path) {
  const response = await fetch(`/api${path}`, { headers: { Accept: 'application/json' } });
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
export const getIngestionRuns = () => get('/ingestion-runs');
export const getLatestIntegrity = () => get('/integrity/latest');
