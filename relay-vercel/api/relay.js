// SPDX-License-Identifier: MIT
import http from "node:http";
import { createHash, timingSafeEqual } from "node:crypto";
import { getCache } from "@vercel/functions";
import { WebSocketServer, WebSocket } from "ws";

const SESSION = /^[0-9a-f]{32}$/;
const MAX_BUFFER = 4 * 1024 * 1024;
const MAX_FRAME = 65536;
const MAX_TUNNELS = 8;
const KEEP_ALIVE = 700_000;
const MAILBOX_TTL = 25;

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

function frame(entry, bytes) {
  if (entry.ws.readyState !== WebSocket.OPEN) return;
  if (entry.ws.bufferedAmount + bytes.length > MAX_BUFFER) {
    entry.ws.close(1013, "Receiver too slow");
    return;
  }
  entry.ws.send(bytes, { binary: true });
}

/** Same-instance pairs forward directly. Other pairs exchange short-lived mTLS ciphertext. */
export function createRelay({ secret, channelHash, cache } = {}) {
  channelHash ||= secret ? createHash("sha256").update(secret).digest("hex") : "";
  const sessions = new Map();
  const key = "remote:" + channelHash;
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
        await cache.set(key, id, { ttl: MAILBOX_TTL });
        return json(response, 200, { ready: true });
      }
      return json(response, 405, { error: "Unsupported method" });
    } catch {
      return json(response, 503, { error: "Rendezvous unavailable" });
    }
  });
  const wss = new WebSocketServer({ noServer: true, maxPayload: MAX_FRAME, perMessageDeflate: false });

  function append(entry, value, length = 0) {
    entry.pending += length;
    const sequence = entry.outgoing++;
    entry.writes = entry.writes.then(() => cache.set(
      `${entry.mine}:${sequence}`, value, { ttl: MAILBOX_TTL }
    )).finally(() => { entry.pending -= length; });
    entry.writes.catch(() => entry.ws.close(1011, "Relay unavailable"));
  }

  function dispose(entry) {
    if (entry.closed) return;
    entry.closed = true;
    clearTimeout(entry.deadline);
    clearTimeout(entry.poll);
    const pair = sessions.get(entry.id);
    if (pair?.[entry.role] === entry) delete pair[entry.role];
    if (pair && !pair.listen && !pair.connect) sessions.delete(entry.id);
    if (entry.route === "local") entry.peer?.ws.close(1000, "Tunnel closed");
    if (entry.route === "cache") append(entry, "closed");
  }

  function pair(entry, route) {
    if (entry.closed || entry.route) return;
    entry.route = route;
    clearTimeout(entry.deadline);
    entry.ws.send("OK");
    entry.deadline = setTimeout(() => entry.ws.close(1000, "Renew tunnel"), KEEP_ALIVE);
  }

  async function receive(entry) {
    let delay = entry.route ? 80 : 220;
    try {
      if (entry.closed || entry.route === "local") return;
      if (!entry.route) {
        const present = await cache.get(`${entry.other}:ready`);
        if (entry.closed || entry.route) return;
        if (present === true) pair(entry, "cache");
      }
      if (entry.route === "cache") {
        // Drain a few contiguous chunks per wakeup, preserving TCP byte order.
        for (let i = 0; i < 8 && !entry.closed; i++) {
          const next = `${entry.other}:${entry.incoming}`;
          const value = await cache.get(next);
          if (entry.closed || value === null || value === undefined) break;
          if (value === "closed") { entry.ws.close(1000, "Tunnel closed"); return; }
          if (typeof value !== "string" || value.length > Math.ceil(MAX_FRAME / 3) * 4) {
            entry.ws.close(1011, "Invalid relay frame");
            return;
          }
          entry.incoming++;
          forwardFrame(entry, value);
          delay = 5;
        }
      }
      if (!entry.closed && entry.route !== "local") entry.poll = setTimeout(() => void receive(entry), delay);
    } catch {
      if (!entry.closed) entry.ws.close(1011, "Rendezvous unavailable");
    }
  }

  function forwardFrame(entry, value) {
    const buffer = Buffer.from(value, "base64");
    if (!buffer.length || buffer.length > MAX_FRAME) entry.ws.close(1011, "Invalid relay frame");
    else frame(entry, buffer);
  }

  async function announce(entry) {
    if (entry.closed || entry.route) return;
    try {
      await cache.set(`${entry.mine}:ready`, true, { ttl: MAILBOX_TTL });
      if (!entry.closed && !entry.route) await receive(entry);
    } catch {
      if (!entry.closed && !entry.route) entry.ws.close(1011, "Rendezvous unavailable");
    }
  }

  wss.on("connection", (ws, id, role) => {
    const otherRole = role === "listen" ? "connect" : "listen";
    const session = sessions.get(id) || {};
    if (session[role] || sessions.size >= MAX_TUNNELS && !sessions.has(id)) {
      ws.close(1013, "Tunnel unavailable");
      return;
    }
    const entry = {
      ws, id, role, route: null, closed: false, pending: 0,
      mine: `${key}:${id}:${role}`, other: `${key}:${id}:${otherRole}`,
      incoming: 0, outgoing: 0, writes: Promise.resolve(),
    };
    sessions.set(id, session);
    session[role] = entry;
    entry.deadline = setTimeout(() => ws.close(1013, "Peer unavailable"), 22_000);
    ws.on("error", () => dispose(entry));
    ws.on("close", () => dispose(entry));
    ws.on("message", (data, binary) => {
      if (!binary || !entry.route || entry.closed) { ws.close(1008, "Invalid tunnel message"); return; }
      if (!data.length) return;
      if (entry.route === "local") {
        if (!entry.peer?.closed) frame(entry.peer, data);
        return;
      }
      if (entry.pending + data.length > MAX_BUFFER) { ws.close(1013, "Relay backlog"); return; }
      append(entry, data.toString("base64"), data.length);
    });

    const other = session[otherRole];
    if (other && !other.route && !other.closed) {
      entry.peer = other;
      other.peer = entry;
      pair(other, "local");
      pair(entry, "local");
    } else {
      entry.poll = setTimeout(() => void announce(entry), 350);
    }
  });

  server.on("upgrade", (request, socket, head) => {
    const path = new URL(request.url, "http://localhost").pathname;
    const id = request.headers["x-niebla-session"];
    const role = request.headers["x-niebla-role"];
    if (path !== "/api/relay" || !authorized(request, channelHash) ||
        typeof id !== "string" || !SESSION.test(id) || !["listen", "connect"].includes(role)) {
      socket.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
      return;
    }
    wss.handleUpgrade(request, socket, head, ws => wss.emit("connection", ws, id, role));
  });
  return server;
}

export default createRelay({
  channelHash: process.env.NIEBLA_RELAY_CHANNEL_HASH,
  cache: getCache({ namespace: "niebla-remote" }),
});
