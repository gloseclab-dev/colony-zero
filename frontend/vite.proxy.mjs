const portText = process.env.COLONY_PORT ?? '8000';
if (!/^\d+$/.test(portText) || Number(portText) < 1 || Number(portText) > 65535) {
  throw new Error('COLONY_PORT must be a valid loopback port number.');
}
const port = Number(portText);
export const colonyProxy = {
  '/health': `http://127.0.0.1:${port}`,
  '/api': `http://127.0.0.1:${port}`,
  '/ws': { target: `ws://127.0.0.1:${port}`, ws: true },
};
