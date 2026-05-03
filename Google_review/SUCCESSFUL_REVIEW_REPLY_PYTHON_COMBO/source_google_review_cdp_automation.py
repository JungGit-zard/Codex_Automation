#!/usr/bin/env python3
import argparse
import base64
import hashlib
import json
import os
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


REVIEWS_URL = "https://play.google.com/console/u/0/developers/6773405528986136291/app/4973437845295956389/user-feedback/reviews"
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "google_review_reply_db.json")
SCREENSHOT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "google_review_current_screen.png")
CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
CDP_HOST = "127.0.0.1"
CDP_PORT = 9222


def http_json(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as res:
        return json.loads(res.read().decode("utf-8"))


def is_cdp_ready():
    try:
        http_json(f"http://{CDP_HOST}:{CDP_PORT}/json/version", timeout=2)
        return True
    except Exception:
        return False


def launch_chrome():
    profile = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chrome-cdp-profile")
    os.makedirs(profile, exist_ok=True)
    args = [
        CHROME_PATH,
        f"--remote-debugging-port={CDP_PORT}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        REVIEWS_URL,
    ]
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_cdp(timeout=30):
    start = time.time()
    while time.time() - start < timeout:
        if is_cdp_ready():
            return True
        time.sleep(0.5)
    return False


def load_db():
    if not os.path.exists(DB_PATH):
        return {"reviews": {}, "runs": []}
    with open(DB_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_db(db):
    tmp = DB_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DB_PATH)


class CDPWebSocket:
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
            raise RuntimeError(f"WebSocket handshake failed: {data[:200]!r}")

    def _send_frame(self, payload):
        data = payload.encode("utf-8")
        header = bytearray([0x81])
        n = len(data)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", n))
        mask = os.urandom(4)
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(header + masked)

    def _recv_exact(self, n):
        chunks = []
        remaining = n
        while remaining:
            chunk = self.sock.recv(remaining)
            if not chunk:
                raise RuntimeError("WebSocket closed")
            chunks.append(chunk)
            remaining -= len(chunk)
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
            if opcode == 0x8:
                raise RuntimeError("WebSocket close frame received")
            if opcode == 0x9:
                continue
            if opcode == 0x1:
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
                    raise RuntimeError(f"CDP error for {method}: {msg['error']}")
                return msg.get("result")
        raise TimeoutError(method)

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def get_or_create_page():
    tabs = http_json(f"http://{CDP_HOST}:{CDP_PORT}/json", timeout=5)
    for tab in tabs:
        if tab.get("type") == "page" and "/user-feedback/reviews" in tab.get("url", ""):
            return tab
    for tab in tabs:
        if tab.get("type") == "page" and "play.google.com/console" in tab.get("url", ""):
            return tab
    new_url = f"http://{CDP_HOST}:{CDP_PORT}/json/new?{urllib.parse.quote(REVIEWS_URL, safe='')}"
    try:
        return http_json(new_url, timeout=5)
    except urllib.error.HTTPError:
        req = urllib.request.Request(new_url, method="PUT")
        with urllib.request.urlopen(req, timeout=5) as res:
            return json.loads(res.read().decode("utf-8"))


AUTOMATION_JS = r"""
async ({publish, known}) => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const now = new Date().toISOString();
  const visible = el => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const text = el => (el?.innerText || el?.textContent || '').replace(/\s+/g, ' ').trim();
  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  const hash = s => {
    let h = 2166136261;
    for (let i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h += (h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24);
    }
    return (h >>> 0).toString(16);
  };
  const click = el => {
    el.scrollIntoView({block: 'center', inline: 'center'});
    el.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, cancelable: true, view: window}));
    el.dispatchEvent(new MouseEvent('mouseup', {bubbles: true, cancelable: true, view: window}));
    el.click();
  };
  const editableSelector = 'textarea, [contenteditable="true"], [role="textbox"]';
  const buttonSelector = 'button, [role="button"]';
  const all = sel => Array.from(document.querySelectorAll(sel)).filter(visible);
  const hasStar = s => /★|별표|stars?|star rating|평점|rating/i.test(s);
  const hasReplyCue = s => /답글|회신|reply|respond|response/i.test(s);
  const hasReviewCue = s => /리뷰|review|사용자|user/i.test(s);
  const cards = [];
  for (const el of all('article, mat-card, c-wiz, tr, div[role="row"], div[role="listitem"], section, div')) {
    const s = text(el);
    if (s.length < 20 || s.length > 6000) continue;
    if ((hasReplyCue(s) || el.querySelector(editableSelector)) && (hasStar(s) || hasReviewCue(s))) {
      const r = el.getBoundingClientRect();
      cards.push({el, y: r.top + window.scrollY, s});
    }
  }
  cards.sort((a, b) => a.y - b.y);
  const unique = [];
  for (const c of cards) {
    if (!unique.some(u => u.el.contains(c.el) || c.el.contains(u.el))) unique.push(c);
    if (unique.length >= 10) break;
  }
  const replyFor = ({author, rating, review}) => {
    const low = review.toLowerCase();
    if ((rating && Number(rating) <= 2) || /오류|안됨|불편|환불|버그|실행|멈춤|error|bug|crash|not work|refund/.test(low)) {
      return `${author ? author + '님, ' : ''}소중한 리뷰 감사합니다. 이용 중 불편을 드려 죄송합니다. 남겨주신 내용을 확인해 개선하겠습니다. 문제가 계속되면 앱 내 문의로 상세 내용을 보내주시면 더 빠르게 확인하겠습니다.`;
    }
    if ((rating && Number(rating) >= 4) || /좋|최고|감사|편리|good|great|best|love/.test(low)) {
      return `${author ? author + '님, ' : ''}소중한 리뷰 감사합니다. 더 안정적이고 편리하게 이용하실 수 있도록 계속 개선하겠습니다.`;
    }
    return `${author ? author + '님, ' : ''}소중한 리뷰 감사합니다. 남겨주신 의견을 참고해 더 나은 서비스를 만들겠습니다.`;
  };
  const results = [];
  for (const item of unique) {
    const card = item.el;
    const s = item.s;
    const lines = s.split(/(?<=[.!?。]|다\.?)\s+|\n/).map(norm).filter(Boolean);
    const author = (lines.find(v => v.length <= 40 && !hasReplyCue(v) && !hasStar(v) && !hasReviewCue(v)) || '').slice(0, 40);
    const ratingMatch = s.match(/([1-5])\s*(?:개|점|star|stars|별)/i) || s.match(/별표\s*([1-5])/) || s.match(/([1-5])\/5/);
    const rating = ratingMatch ? ratingMatch[1] : '';
    const edited = /수정됨|edited|modified/i.test(s);
    const reviewText = lines.filter(v => !hasReplyCue(v) && !hasStar(v) && !/게시|취소|저장|수정|삭제|작성|developer/i.test(v)).slice(-4).join(' ').slice(0, 1200);
    const key = hash([author, rating, reviewText].join('|'));
    const previous = known[key];
    const changed = !!previous && (previous.reviewText !== reviewText || previous.rating !== rating || edited);
    let editables = Array.from(card.querySelectorAll(editableSelector)).filter(visible);
    let target = editables.find(e => !norm(e.value || e.innerText || e.textContent));
    const needsReply = !!target || changed;
    const reply = replyFor({author, rating, review: reviewText});
    const record = {key, author, rating, edited, changed, reviewText, reply, needsReply, posted: false, publishClicked: false, reason: ''};
    if (!needsReply) {
      record.reason = 'no empty visible reply block and not detected as changed';
      results.push(record);
      continue;
    }
    if (!target) {
      const replyButtons = Array.from(card.querySelectorAll(buttonSelector)).filter(b => /답글|회신|reply|respond|수정|edit/i.test(text(b) || b.getAttribute('aria-label') || ''));
      if (replyButtons.length) {
        click(replyButtons[0]);
        await sleep(800);
        editables = Array.from(card.querySelectorAll(editableSelector)).filter(visible);
        target = editables.find(e => !norm(e.value || e.innerText || e.textContent)) || editables[0];
      }
    }
    if (!target) {
      record.reason = 'reply textbox not found';
      results.push(record);
      continue;
    }
    click(target);
    target.focus();
    if ('value' in target) {
      target.value = reply;
      target.dispatchEvent(new Event('input', {bubbles: true}));
      target.dispatchEvent(new Event('change', {bubbles: true}));
    } else {
      target.textContent = reply;
      target.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText', data: reply}));
    }
    await sleep(500);
    const targetRect = target.getBoundingClientRect();
    const buttons = Array.from(document.querySelectorAll(buttonSelector)).filter(visible);
    const publishButton = buttons.find(b => {
      const t = text(b) || b.getAttribute('aria-label') || '';
      const r = b.getBoundingClientRect();
      return t === '답글 게시' && r.x > 280 && r.top >= targetRect.bottom - 20 && r.top <= targetRect.bottom + 180;
    }) || buttons.find(b => {
      const t = text(b) || b.getAttribute('aria-label') || '';
      const r = b.getBoundingClientRect();
      return /답글 게시|submit reply|publish reply|post reply/i.test(t) && r.x > 280;
    });
    if (!publishButton) {
      record.reason = 'reply filled but publish button not found';
      results.push(record);
      continue;
    }
    if (publish) {
      click(publishButton);
      record.publishClicked = true;
      await sleep(1200);
      const confirm = all(buttonSelector).find(b => {
        const t = text(b) || b.getAttribute('aria-label') || '';
        const tag = b.tagName.toLowerCase();
        const r = b.getBoundingClientRect();
        return tag === 'button' && r.x > 280 && ['게시', '확인', '등록', '답글 게시'].includes(t);
      });
      if (confirm) {
        click(confirm);
        record.posted = true;
        await sleep(1200);
      } else {
        record.reason = 'publish clicked; confirmation button not found';
      }
    } else {
      record.reason = 'dry run: reply filled only, publish not clicked';
    }
    results.push(record);
  }
  return {ok: true, url: location.href, title: document.title, now, reviewCount: unique.length, results};
}
"""


def run_cdp(publish=False, timeout=120):
    if not is_cdp_ready():
        launch_chrome()
        if not wait_cdp(30):
            raise RuntimeError("Chrome CDP did not start on port 9222")
    page = get_or_create_page()
    ws = CDPWebSocket(page["webSocketDebuggerUrl"])
    try:
        ws.call("Page.enable")
        ws.call("Runtime.enable")
        ws.call("Page.navigate", {"url": REVIEWS_URL})
        time.sleep(5)
        ws.call("Page.reload", {"ignoreCache": False})
        time.sleep(10)
        location = ws.call("Runtime.evaluate", {"expression": "location.href", "returnByValue": True}, timeout=10)
        current_url = location.get("result", {}).get("value", "")
        title_result = ws.call("Runtime.evaluate", {"expression": "document.title", "returnByValue": True}, timeout=10)
        current_title = title_result.get("result", {}).get("value", "")
        if "accounts.google.com" in current_url:
            shot = ws.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False}, timeout=30)
            with open(SCREENSHOT_PATH, "wb") as f:
                f.write(base64.b64decode(shot["data"]))
            value = {
                "ok": False,
                "needsLogin": True,
                "url": current_url,
                "title": current_title,
                "now": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "reviewCount": 0,
                "results": [],
                "message": "CDP Chrome is on Google sign-in. Complete login/2FA in that Chrome window, then run again.",
                "screenshot": SCREENSHOT_PATH,
            }
            db = load_db()
            db.setdefault("runs", []).append(value)
            save_db(db)
            return value
        db = load_db()
        known = db.get("reviews", {})
        expr = f"({AUTOMATION_JS})({json.dumps({'publish': publish, 'known': known}, ensure_ascii=False)})"
        result = ws.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True}, timeout=timeout)
        value = result.get("result", {}).get("value")
        if not value:
            raise RuntimeError(f"No automation result: {result}")
        for r in value.get("results", []):
            known[r["key"]] = {
                "author": r.get("author", ""),
                "rating": r.get("rating", ""),
                "reviewText": r.get("reviewText", ""),
                "reply": r.get("reply", ""),
                "edited": r.get("edited", False),
                "lastSeenAt": value.get("now"),
                "lastPostedAt": value.get("now") if r.get("posted") else known.get(r["key"], {}).get("lastPostedAt"),
            }
        db["reviews"] = known
        db.setdefault("runs", []).append({
            "at": value.get("now"),
            "publish": publish,
            "url": value.get("url"),
            "title": value.get("title"),
            "reviewCount": value.get("reviewCount"),
            "results": value.get("results", []),
        })
        save_db(db)
        return value
    finally:
        ws.close()


def main():
    parser = argparse.ArgumentParser(description="Google Play Console review reply automation over Chrome CDP.")
    parser.add_argument("--publish", action="store_true", help="Click publish/confirmation buttons. Without this, fills/detects only.")
    parser.add_argument("--launch-only", action="store_true", help="Only launch Chrome with CDP and open the reviews page.")
    parser.add_argument("--screenshot", action="store_true", help="Capture the current CDP tab to google_review_current_screen.png.")
    parser.add_argument("--inspect", action="store_true", help="Print visible textboxes and buttons from the current CDP tab.")
    parser.add_argument("--click-visible-publish", action="store_true", help="Click the currently visible Korean reply publish button and confirmation button.")
    args = parser.parse_args()
    if args.launch_only:
        if not is_cdp_ready():
            launch_chrome()
        print(json.dumps({"cdpReady": wait_cdp(30), "url": REVIEWS_URL}, ensure_ascii=False, indent=2))
        return
    if args.screenshot:
        if not is_cdp_ready():
            launch_chrome()
            wait_cdp(30)
        page = get_or_create_page()
        ws = CDPWebSocket(page["webSocketDebuggerUrl"])
        try:
            ws.call("Page.enable")
            shot = ws.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False}, timeout=30)
            with open(SCREENSHOT_PATH, "wb") as f:
                f.write(base64.b64decode(shot["data"]))
            print(json.dumps({"screenshot": SCREENSHOT_PATH}, ensure_ascii=False, indent=2))
        finally:
            ws.close()
        return
    if args.inspect:
        if not is_cdp_ready():
            launch_chrome()
            wait_cdp(30)
        page = get_or_create_page()
        ws = CDPWebSocket(page["webSocketDebuggerUrl"])
        try:
            expr = r"""
(() => {
  const visible = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const text = el => (el.innerText || el.textContent || el.value || el.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
  const info = el => {
    const r = el.getBoundingClientRect();
    return {
      tag: el.tagName,
      role: el.getAttribute('role') || '',
      type: el.getAttribute('type') || '',
      aria: el.getAttribute('aria-label') || '',
      text: text(el).slice(0, 180),
      disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
      rect: {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}
    };
  };
  return {
    url: location.href,
    title: document.title,
    buttons: Array.from(document.querySelectorAll('button,[role="button"],a')).filter(visible).map(info),
    textboxes: Array.from(document.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')).filter(visible).map(info)
  };
})()
"""
            result = ws.call("Runtime.evaluate", {"expression": expr, "returnByValue": True}, timeout=30)
            print(json.dumps(result.get("result", {}).get("value"), ensure_ascii=False, indent=2))
        finally:
            ws.close()
        return
    if args.click_visible_publish:
        if not is_cdp_ready():
            raise RuntimeError("Chrome CDP is not running. Run --launch-only first.")
        page = get_or_create_page()
        ws = CDPWebSocket(page["webSocketDebuggerUrl"])
        try:
            expr = r"""
(async () => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const visible = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const text = el => (el.innerText || el.textContent || el.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
  const click = el => {
    el.scrollIntoView({block: 'center', inline: 'center'});
    el.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, cancelable: true, view: window}));
    el.dispatchEvent(new MouseEvent('mouseup', {bubbles: true, cancelable: true, view: window}));
    el.click();
  };
  const buttons = Array.from(document.querySelectorAll('button,[role="button"]')).filter(visible);
  const textbox = Array.from(document.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')).filter(visible)
    .find(el => (el.value || el.innerText || el.textContent || '').trim());
  if (textbox) {
    click(textbox);
    textbox.focus();
    if ('value' in textbox) {
      const value = textbox.value;
      textbox.value = '';
      textbox.dispatchEvent(new Event('input', {bubbles: true}));
      textbox.value = value;
      textbox.dispatchEvent(new Event('input', {bubbles: true}));
      textbox.dispatchEvent(new Event('change', {bubbles: true}));
    } else {
      textbox.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText'}));
    }
    await sleep(500);
  }
  const buttonsAfterFocus = Array.from(document.querySelectorAll('button,[role="button"]')).filter(visible);
  const publish = buttonsAfterFocus.find(b => text(b) === '답글 게시') || buttonsAfterFocus.find(b => /답글 게시|게시|등록|publish|post/i.test(text(b)));
  if (!publish) return {ok: false, reason: 'visible publish button not found'};
  click(publish);
  await sleep(1200);
  const after = Array.from(document.querySelectorAll('button,[role="button"]')).filter(visible);
  const confirm = after.find(b => {
    const t = text(b);
    const tag = b.tagName.toLowerCase();
    const rect = b.getBoundingClientRect();
    return tag === 'button' && rect.x > 280 && ['게시', '확인', '등록', '답글 게시'].includes(t);
  });
  if (confirm && confirm !== publish) {
    click(confirm);
    await sleep(1200);
    return {ok: true, clicked: 'publish+confirm', confirmText: text(confirm), url: location.href};
  }
  return {ok: true, clicked: 'publish', url: location.href};
})()
"""
            result = ws.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True}, timeout=60)
            print(json.dumps(result.get("result", {}).get("value"), ensure_ascii=False, indent=2))
            shot = ws.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False}, timeout=30)
            with open(SCREENSHOT_PATH, "wb") as f:
                f.write(base64.b64decode(shot["data"]))
        finally:
            ws.close()
        return
    result = run_cdp(publish=args.publish)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"\nDB saved: {DB_PATH}")


if __name__ == "__main__":
    main()
