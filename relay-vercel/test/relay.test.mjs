import test from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";
import { WebSocket } from "ws";
import { createRelay } from "../api/relay.js";

const secret = "a".repeat(64);
const id = "b".repeat(32);

function socket(url, role) {
  return new WebSocket(url, {
    headers: { Authorization: "Bearer " + secret, "X-Niebla-Session": id, "X-Niebla-Role": role }
  });
}

test("rendezvous is authenticated and relays opaque binary frames in both directions", async () => {
  const values = new Map();
  const cache = { get: async key => values.get(key), set: async (key, value) => values.set(key, value) };
  const server = createRelay({ secret, cache });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const address = "127.0.0.1:" + server.address().port;
  const url = "http://" + address + "/api/relay";
  const authorization = { Authorization: "Bearer " + secret };
  let host, phone;
  try {
    assert.equal((await fetch(url)).status, 403);
    assert.equal((await fetch(url, { method: "POST", headers: { ...authorization, "X-Niebla-Session": "invalid" } })).status, 400);
    assert.equal((await fetch(url, { method: "POST", headers: { ...authorization, "X-Niebla-Session": id } })).status, 200);
    assert.deepEqual(await (await fetch(url, { headers: authorization })).json(), { session: id });
    const bad = new WebSocket("ws://" + address + "/api/relay");
    const [failure] = await once(bad, "error");
    assert.match(failure.message, /403/);

    host = socket("ws://" + address + "/api/relay", "listen");
    phone = socket("ws://" + address + "/api/relay", "connect");
    const [[hostReady], [phoneReady]] = await Promise.all([once(host, "message"), once(phone, "message")]);
    assert.equal(hostReady.toString(), "OK");
    assert.equal(phoneReady.toString(), "OK");
    const payload = Buffer.from([0, 1, 2, 255]);
    const fromPhone = once(host, "message");
    phone.send(payload);
    assert.deepEqual((await fromPhone)[0], payload);
    const fromHost = once(phone, "message");
    host.send(payload);
    assert.deepEqual((await fromHost)[0], payload);
    assert.equal(values.size, 1); // no media bytes are written to the rendezvous cache
  } finally {
    if (host) host.terminate();
    if (phone) phone.terminate();
    await new Promise(resolve => server.close(resolve));
  }
});

test("two function instances relay encrypted frames in order via expiring mailboxes", async () => {
  const values = new Map();
  const cache = {
    get: async key => values.get(key),
    set: async (key, value, options) => {
      assert.equal(options.ttl, 25);
      values.set(key, value);
    },
  };
  const servers = [createRelay({ secret, cache }), createRelay({ secret, cache })];
  await Promise.all(servers.map(async server => {
    server.listen(0, "127.0.0.1");
    await once(server, "listening");
  }));
  const [host, phone] = servers.map((server, index) =>
    socket("ws://127.0.0.1:" + server.address().port + "/api/relay", index ? "connect" : "listen")
  );
  try {
    const [[a], [b]] = await Promise.all([once(host, "message"), once(phone, "message")]);
    assert.equal(a.toString(), "OK");
    assert.equal(b.toString(), "OK");
    const received = [];
    const complete = new Promise(resolve => host.on("message", (buffer, binary) => {
      assert(binary);
      received.push(buffer);
      if (received.length === 3) resolve();
    }));
    const chunks = [Buffer.alloc(65536, 23), Buffer.from([255, 0]), Buffer.from("ciphertext")];
    chunks.forEach(chunk => phone.send(chunk));
    await complete;
    assert.deepEqual(received, chunks);
    const answer = once(phone, "message");
    host.send(Buffer.from("ciphertext response"));
    assert.equal((await answer)[0].toString(), "ciphertext response");
  } finally {
    host.terminate();
    phone.terminate();
    await Promise.all(servers.map(server => new Promise(resolve => server.close(resolve))));
  }
});
