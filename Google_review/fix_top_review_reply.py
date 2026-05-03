#!/usr/bin/env python3
import base64
import json
import os
import socket
import struct
import time
import urllib.parse
import urllib.request


ROOT = os.path.dirname(os.path.abspath(__file__))
SCREENSHOT_PATH = os.path.join(ROOT, "google_review_fixed_top_screen.png")
CDP_HOST = "127.0.0.1"
CDP_PORT = 9222
REVIEWS_URL = "https://play.google.com/console/u/0/developers/6773405528986136291/app/4973437845295956389/user-feedback/reviews"
REPLY = (
    "Seung hyun Kim님, 소중한 리뷰 감사합니다. 원하는 이미지를 만들 때 기본 프롬프트와 제작 흐름이 도움이 되었고, "
    "결과물 퀄리티도 만족스러우셨다니 정말 기쁩니다. 앞으로도 프롬프트 구성과 이미지 품질을 계속 다듬어 "
    "더 좋은 결과를 만들 수 있도록 개선하겠습니다."
)


def http_json(url):
    with urllib.request.urlopen(url, timeout=5) as res:
        return json.loads(res.read().decode("utf-8"))


class CDP:
    def __init__(self, ws_url):
        parsed = urllib.parse.urlparse(ws_url)
        self.host = parsed.hostname
        self.port = parsed.port or 80
        self.path = parsed.path + (("?" + parsed.query) if parsed.query else "")
        self.sock = socket.create_connection((self.host, self.port), timeout=10)
        self.next_id = 1
        self._handshake()

    def _handshake(self):
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {self.path} HTTP/1.1\r\n"
            f"Host: {self.host}:{self.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        data = self.sock.recv(4096)
        if b" 101 " not in data:
            raise RuntimeError(data[:200])

    def _send_frame(self, text):
        data = text.encode("utf-8")
        header = bytearray([0x81])
        if len(data) < 126:
            header.append(0x80 | len(data))
        elif len(data) < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", len(data)))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", len(data)))
        mask = os.urandom(4)
        header.extend(mask)
        self.sock.sendall(header + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _recv_exact(self, n):
        chunks = []
        while n:
            chunk = self.sock.recv(n)
            if not chunk:
                raise RuntimeError("socket closed")
            chunks.append(chunk)
            n -= len(chunk)
        return b"".join(chunks)

    def recv(self):
        while True:
            h = self._recv_exact(2)
            opcode = h[0] & 0x0F
            masked = h[1] & 0x80
            n = h[1] & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else b""
            payload = self._recv_exact(n) if n else b""
            if masked:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 1:
                return json.loads(payload.decode("utf-8"))

    def call(self, method, params=None, timeout=30):
        msg_id = self.next_id
        self.next_id += 1
        self._send_frame(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
        start = time.time()
        while time.time() - start < timeout:
            msg = self.recv()
            if msg.get("id") == msg_id:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result", {})
        raise TimeoutError(method)

    def close(self):
        self.sock.close()


def get_page():
    tabs = http_json(f"http://{CDP_HOST}:{CDP_PORT}/json")
    for tab in tabs:
        if tab.get("type") == "page" and "play.google.com/console" in tab.get("url", ""):
            return tab
    raise RuntimeError("No Play Console CDP tab found")


def main():
    cdp = CDP(get_page()["webSocketDebuggerUrl"])
    try:
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        cdp.call("Page.navigate", {"url": REVIEWS_URL})
        time.sleep(4)
        js = r"""
async ({reply}) => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const visible = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const text = el => (el.innerText || el.textContent || el.value || '').replace(/\s+/g, ' ').trim();
  const click = el => {
    el.scrollIntoView({block: 'center', inline: 'center'});
    el.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, cancelable: true, view: window}));
    el.dispatchEvent(new MouseEvent('mouseup', {bubbles: true, cancelable: true, view: window}));
    el.click();
  };
  window.scrollTo(0, 0);
  await sleep(700);
  const firstEdit = Array.from(document.querySelectorAll('button,[role="button"]'))
    .filter(visible)
    .find(b => text(b) === '답변 수정' || text(b) === '답글 업데이트');
  if (firstEdit && text(firstEdit) === '답변 수정') {
    click(firstEdit);
    await sleep(800);
  }
  const box = Array.from(document.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')).filter(visible)[0];
  if (!box) return {ok: false, reason: 'top reply textbox not found'};
  click(box);
  box.focus();
  if ('value' in box) {
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    setter.call(box, '');
    box.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'deleteContentBackward'}));
    setter.call(box, reply);
    box.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText', data: reply}));
    box.dispatchEvent(new Event('change', {bubbles: true}));
    box.dispatchEvent(new KeyboardEvent('keyup', {bubbles: true, key: ' '}));
  } else {
    box.textContent = reply;
    box.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText', data: reply}));
  }
  await sleep(700);
  const br = box.getBoundingClientRect();
  const update = Array.from(document.querySelectorAll('button')).filter(visible).find(b => {
    const t = text(b);
    const r = b.getBoundingClientRect();
    return /답글 업데이트|답글 게시|저장/.test(t) && r.x > 280 && r.top >= br.bottom - 80 && r.top <= br.bottom + 220;
  });
  if (!update) return {ok: false, reason: 'update button not found', reply};
  if (update.disabled || update.getAttribute('aria-disabled') === 'true') {
    return {ok: false, reason: 'update button disabled', buttonText: text(update), boxValue: box.value || text(box), reply};
  }
  click(update);
  await sleep(1500);
  return {ok: true, clicked: text(update), reply};
}
"""
        expr = f"({js})({json.dumps({'reply': REPLY}, ensure_ascii=True)})"
        result = cdp.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True}, timeout=60)
        value = result.get("result", {}).get("value")
        cdp.call("Page.reload", {"ignoreCache": False})
        time.sleep(4)
        shot = cdp.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False}, timeout=30)
        with open(SCREENSHOT_PATH, "wb") as f:
            f.write(base64.b64decode(shot["data"]))
        print(json.dumps({"result": value, "screenshot": SCREENSHOT_PATH}, ensure_ascii=False, indent=2))
    finally:
        cdp.close()


if __name__ == "__main__":
    main()
