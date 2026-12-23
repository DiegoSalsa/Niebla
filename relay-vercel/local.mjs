import { createRelay } from "./api/relay.js";
const values = new Map();
const cache = {
  async get(key) { const entry = values.get(key); return entry && entry.expiry > Date.now() ? entry.value : null; },
  async set(key, value, options) { values.set(key, { value, expiry: Date.now() + options.ttl * 1000 }); },
};
createRelay({ secret: process.env.NIEBLA_RELAY_CHANNEL, cache, redisUrl: process.env.REDIS_URL })
  .listen(8080, "127.0.0.1");
