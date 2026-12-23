// SPDX-License-Identifier: MIT
import http from "node:http";
import { createHash, timingSafeEqual } from "node:crypto";
import { getCache } from "@vercel/functions";
import Redis from "ioredis";
import { WebSocketServer, WebSocket } from "ws";

const SESSION = /^[0-9a-f]{32}$/;
const MAX_BUFFER = 4 * 1024 * 1024;
const MAX_FRAME = 65536;
const MAX_TUNNELS = 8;
const READY = Buffer.from([0]);
const CLOSED = Buffer.from([2]);

function authorized(request, channelHash) {
  if (!/^[0-9a-f]{64}$/.test(channelHash || "")) return false;
  const header = request.headers.authorization || "";
  if (!/^Bearer [0-9a-f]{64}$/.test(header)) return false;
  const actual = createHash("sha256").update(header.slice(7)).digest();
  return timingSafeEqual(actual, Buffer.from(channelHash, "hex"));
}

function json(response, code, data) {
  response.writeHead(code, { "Content-Type": "application/json", "Cache-Control": "no-store" });
  response.end(JSON.stringify(data));
}

/** Only rendezvous metadata is cached. The relayed binary stream is inner mTLS. */
export function createRelay({ secret, channelHash, cache, redisUrl } = {}) {
  channelHash ||= secret ? createHash("sha256").update(secret).digest("hex") : "";
  const sessions = new Map();
  const waiting = new Set();
  const key = "remote:" + channelHash;
  let publisher = null;
  const broker = () => {
    if (!redisUrl) return null;
    if (!publisher) {
      publisher = new Redis(redisUrl, { lazyConnect: true, maxRetriesPerRequest: 1, enableOfflineQueue: false });
      publisher.on("error", () => {});
    }
    return publisher;
  };

  const server = http.createServer(async (request, response) => {
    const path = new URL(request.url, "http://localhost").pathname;
    if (path !== "/api/relay") return json(response, 404, { error: "Unknown endpoint" });
    if (!authorized(request, channelHash)) return json(response, 403, { error: "Unauthorized" });
    try {
      if (request.method === "GET") {
        const pending = await cache.get(key);
        return json(response, 200, { session: SESSION.test(pending || "") ? pending : null });
      }
      if (request.method === "POST") {
        const id = request.headers["x-niebla-session"];
        if (typeof id !== "string" || !SESSION.test(id)) return json(response, 400, { error: "Invalid session" });
        await cache.set(key, id, { ttl: 25 });
        return json(response, 200, { ready: true });
      }
      return json(response, 405, { error: "Unsupported method" });
    } catch {
      return json(response, 503, { error: "Rendezvous unavailable" });
    }
  });
  const wss = new WebSocketServer({ noServer: true, maxPayload: MAX_FRAME, perMessageDeflate: false });

  function dispose(entry, notify = true) {
    if (entry.closed) return;
    entry.closed = true;
    clearInterval(entry.announce);
    clearTimeout(entry.deadline);
    waiting.delete(entry);
    const pair = sessions.get(entry.id);
    if (pair?.[entry.role] === entry) delete pair[entry.role];
    if (pair && !pair.listen && !pair.connect) sessions.delete(entry.id);
    if (notify && entry.route === "local") entry.peer?.ws.close(1000, "Tunnel closed");
    if (notify && entry.route === "broker") {
      broker()?.publish(entry.otherTopic, CLOSED).catch(() => {});
    }
    entry.subscriber?.disconnect();
  }

  function paired(entry, route) {
    if (entry.closed || entry.route) return;
    entry.route = route;
    waiting.delete(entry);
    clearInterval(entry.announce);
    clearTimeout(entry.deadline);
    if (route === "local") entry.subscriber?.disconnect();
    entry.ws.send("OK");
    // Reopen before the Vercel Function reaches its configured lifetime.
    entry.deadline = setTimeout(() => entry.ws.close(1000, "Renew tunnel"), 700_000);
  }

  function forward(entry, bytes) {
    if (entry.ws.readyState !== WebSocket.OPEN) return;
    if (entry.ws.bufferedAmount + bytes.length > MAX_BUFFER) {
      entry.ws.close(1013, "Receiver too slow");
      return;
    }
    entry.ws.send(bytes, { binary: true });
  }

  async function crossInstance(entry) {
    const pub = broker();
    if (!pub) return;
    try {
      if (pub.status === "wait") await pub.connect();
      if (entry.closed || entry.route) return;
      const subscriber = pub.duplicate({ lazyConnect: true, enableOfflineQueue: true });
      entry.subscriber = subscriber;
      subscriber.on("error", () => {});
      subscriber.on("messageBuffer", (_topic, message) => {
        if (entry.closed || entry.route === "local" || !message.length) return;
        if (message[0] === READY[0]) {
          if (!entry.route) {
            pub.publish(entry.otherTopic, READY).then(() => paired(entry, "broker")).catch(() => entry.ws.close(1011));
          }
        } else if (message[0] === CLOSED[0]) {
          if (entry.route === "broker") entry.ws.close(1000, "Tunnel closed");
        } else if (message[0] === 1 && entry.route === "broker") {
          forward(entry, message.subarray(1));
        }
      });
      await subscriber.connect();
      await subscriber.subscribe(entry.topic);
      if (entry.closed || entry.route) { subscriber.disconnect(); return; }
      const announce = () => {
        if (!entry.closed && !entry.route) pub.publish(entry.otherTopic, READY).catch(() => {});
      };
      announce();
      entry.announce = setInterval(announce, 500);
    } catch {
      entry.subscriber?.disconnect();
      // A local pair may still arrive; fail closed at the rendezvous deadline.
    }
  }

  wss.on("connection", (ws, request, id, role) => {
    const otherRole = role === "listen" ? "connect" : "listen";
    const pair = sessions.get(id) || {};
    if (pair[role] || sessions.size >= MAX_TUNNELS && !sessions.has(id)) {
      ws.close(1013, "Tunnel unavailable");
      return;
    }
    const entry = {
      ws, id, role, route: null, closed: false, pending: 0,
      topic: `${key}:${id}:${role}`, otherTopic: `${key}:${id}:${otherRole}`
    };
    sessions.set(id, pair);
    pair[role] = entry;
    waiting.add(entry);
    entry.deadline = setTimeout(() => ws.close(1013, "Peer unavailable"), 22_000);
    ws.on("error", () => dispose(entry));
    ws.on("close", () => dispose(entry));
    ws.on("message", (data, binary) => {
      if (!binary || !entry.route || entry.closed) { ws.close(1008, "Invalid tunnel message"); return; }
      if (entry.route === "local") {
        if (!entry.peer?.closed) forward(entry.peer, data);
        return;
      }
      const length = data.length;
      if (entry.pending + length > MAX_BUFFER) { ws.close(1013, "Relay backlog"); return; }
      entry.pending += length;
      broker().publish(entry.otherTopic, Buffer.concat([Buffer.from([1]), data]))
        .then((receivers) => { if (!receivers) ws.close(1013, "Peer unavailable"); })
        .catch(() => ws.close(1011, "Relay unavailable"))
        .finally(() => { entry.pending -= length; });
    });

    if (pair[otherRole] && !pair[otherRole].route && !pair[otherRole].closed) {
      entry.peer = pair[otherRole];
      entry.peer.peer = entry;
      paired(entry.peer, "local");
      paired(entry, "local");
    } else {
      // Allow same-instance pairing before starting the cross-instance subscription.
      setTimeout(() => { if (!entry.route && !entry.closed) void crossInstance(entry); }, 350);
    }
  });

  server.on("upgrade", (request, socket, head) => {
    const path = new URL(request.url, "http://localhost").pathname;
    const id = request.headers["x-niebla-session"];
    const role = request.headers["x-niebla-role"];
    if (path !== "/api/relay" || !authorized(request, channelHash) ||
        typeof id !== "string" || !SESSION.test(id) || !["listen", "connect"].includes(role)) {
      socket.write("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
      socket.destroy();
      return;
    }
    wss.handleUpgrade(request, socket, head, ws => wss.emit("connection", ws, request, id, role));
  });
  return server;
}

export default createRelay({
  channelHash: process.env.NIEBLA_RELAY_CHANNEL_HASH,
  cache: getCache({ namespace: "niebla-remote" }),
  redisUrl: process.env.REDIS_URL || process.env.KV_URL,
});
