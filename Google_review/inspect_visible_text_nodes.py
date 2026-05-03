#!/usr/bin/env python3
import json
import os
import socket
import struct
import base64
import urllib.parse
import urllib.request
import time

CDP_HOST = "127.0.0.1"
CDP_PORT = 9222


def http_json(url):
    with urllib.request.urlopen(url, timeout=5) as res:
        return json.loads(res.read().decode("utf-8"))


class CDP:
    def __init__(self, ws):
        p = urllib.parse.urlparse(ws)
        self.host, self.port = p.hostname, p.port or 80
        self.path = p.path + (("?" + p.query) if p.query else "")
        self.sock = socket.create_connection((self.host, self.port), timeout=10)
        self.next_id = 1
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = f"GET {self.path} HTTP/1.1\r\nHost: {self.host}:{self.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        self.sock.sendall(req.encode("ascii"))
        self.sock.recv(4096)

    def send(self, text):
        data = text.encode("utf-8")
        h = bytearray([0x81])
        if len(data) < 126:
            h.append(0x80 | len(data))
        else:
            h.append(0x80 | 126)
            h.extend(struct.pack("!H", len(data)))
        mask = os.urandom(4)
        h.extend(mask)
        self.sock.sendall(h + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def readn(self, n):
        out = b""
        while len(out) < n:
            out += self.sock.recv(n - len(out))
        return out

    def recv(self):
        while True:
            h = self.readn(2)
            n = h[1] & 0x7f
            if n == 126:
                n = struct.unpack("!H", self.readn(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self.readn(8))[0]
            mask = self.readn(4) if h[1] & 0x80 else b""
            data = self.readn(n) if n else b""
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if h[0] & 0xf == 1:
                return json.loads(data.decode("utf-8"))

    def call(self, method, params=None):
        i = self.next_id
        self.next_id += 1
        self.send(json.dumps({"id": i, "method": method, "params": params or {}}))
        while True:
            m = self.recv()
            if m.get("id") == i:
                return m.get("result", {})


tabs = http_json(f"http://{CDP_HOST}:{CDP_PORT}/json")
page = next(t for t in tabs if "play.google.com/console" in t.get("url", ""))
cdp = CDP(page["webSocketDebuggerUrl"])
js = r"""
(() => {
  window.scrollTo(0, 0);
  const out = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const visible = el => {
    const s = getComputedStyle(el);
    return s.display !== 'none' && s.visibility !== 'hidden';
  };
  let n;
  while (n = walker.nextNode()) {
    const t = n.nodeValue.replace(/\s+/g, ' ').trim();
    if (!t || t.length < 2) continue;
    const el = n.parentElement;
    if (!el || !visible(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0 || r.y < -50 || r.y > innerHeight + 800 || r.x < 280) continue;
    out.push({text: t, x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), tag: el.tagName});
  }
  out.sort((a,b) => a.y - b.y || a.x - b.x);
  return out.slice(0, 160);
})()
"""
result = cdp.call("Runtime.evaluate", {"expression": js, "returnByValue": True})
print(json.dumps(result.get("result", {}).get("value"), ensure_ascii=False, indent=2))
