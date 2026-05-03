#!/usr/bin/env python3
import argparse
import base64
import json
import os
import re
import socket
import struct
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request


ROOT = os.path.dirname(os.path.abspath(__file__))
REVIEWS_URL = "https://play.google.com/console/u/0/developers/6773405528986136291/app/4973437845295956389/user-feedback/reviews"
CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
CDP_HOST = "127.0.0.1"
CDP_PORT = 9222
PROFILE_DIR = os.path.join(ROOT, "chrome-cdp-profile")
DB_PATH = os.path.join(ROOT, "google_review_combo_db.json")
SCREENSHOT_PATH = os.path.join(ROOT, "google_review_combo_screen.png")
REPORT_PATH = os.path.join(ROOT, "google_review_combo_report.json")


def http_json(url, timeout=5, method=None):
    req = urllib.request.Request(url, method=method) if method else url
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read().decode("utf-8"))


def cdp_ready():
    try:
        http_json(f"http://{CDP_HOST}:{CDP_PORT}/json/version", timeout=2)
        return True
    except Exception:
        return False


def launch_chrome():
    os.makedirs(PROFILE_DIR, exist_ok=True)
    subprocess.Popen([
        CHROME_PATH,
        f"--remote-debugging-port={CDP_PORT}",
        f"--user-data-dir={PROFILE_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
        REVIEWS_URL,
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ensure_cdp():
    if cdp_ready():
        return
    launch_chrome()
    start = time.time()
    while time.time() - start < 30:
        if cdp_ready():
            return
        time.sleep(0.5)
    raise RuntimeError("Chrome CDP did not start on port 9222")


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
            raise RuntimeError(f"WebSocket handshake failed: {data[:200]!r}")

    def _send_frame(self, text):
        data = text.encode("utf-8")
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
        self.sock.sendall(header + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _recv_exact(self, n):
        out = []
        while n:
            chunk = self.sock.recv(n)
            if not chunk:
                raise RuntimeError("WebSocket closed")
            out.append(chunk)
            n -= len(chunk)
        return b"".join(out)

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
                return msg.get("result", {})
        raise TimeoutError(method)

    def close(self):
        self.sock.close()


def get_page():
    tabs = http_json(f"http://{CDP_HOST}:{CDP_PORT}/json", timeout=5)
    for tab in tabs:
        if tab.get("type") == "page" and "/user-feedback/reviews" in tab.get("url", ""):
            return tab
    for tab in tabs:
        if tab.get("type") == "page" and "play.google.com/console" in tab.get("url", ""):
            return tab
    url = f"http://{CDP_HOST}:{CDP_PORT}/json/new?{urllib.parse.quote(REVIEWS_URL, safe='')}"
    try:
        return http_json(url, timeout=5)
    except urllib.error.HTTPError:
        return http_json(url, timeout=5, method="PUT")


def load_db():
    if not os.path.exists(DB_PATH):
        return {"reviews": {}, "runs": []}
    with open(DB_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def clean_text(text):
    text = re.sub(r"\s+", " ", text or "").strip()
    junk = [
        "리뷰 신고", "리뷰 링크 복사", "답변 수정", "답글 게시", "게시 가이드라인 읽기",
        "원본 리뷰 표시", "표시 expand_more", "flag", "link", "thumb_up", "thumb_down",
    ]
    for item in junk:
        text = text.replace(item, " ")
    return re.sub(r"\s+", " ", text).strip()


def diagnose(review):
    body = clean_text(review.get("reviewText", ""))
    rating = int(review.get("rating") or 0)
    low = body.lower()
    issues = []
    positives = []

    if any(w in low for w in ["프롬프트", "prompt"]):
        positives.append("프롬프트 품질")
    if any(w in low for w in ["이미지", "image"]):
        positives.append("이미지 생성 결과")
    if any(w in low for w in ["고퀄", "퀄리티", "quality"]):
        positives.append("결과물 퀄리티")
    if any(w in low for w in ["괜찮", "좋", "최고", "만족", "fun", "good", "great", "love"]):
        positives.append("전반적 만족")
    if any(w in low for w in ["광고", "ad"]):
        issues.append("광고 경험")
    if any(w in low for w in ["오류", "버그", "멈춤", "실행", "crash", "bug", "error", "not work"]):
        issues.append("오류/안정성")
    if any(w in low for w in ["환불", "결제", "구매", "refund", "payment"]):
        issues.append("결제/환불")
    if any(w in low for w in ["불편", "어려", "복잡", "느림"]):
        issues.append("사용성")

    if rating >= 4 and positives:
        tone = "positive_specific"
    elif rating >= 4:
        tone = "positive_general"
    elif issues:
        tone = "problem"
    else:
        tone = "neutral"
    return {"tone": tone, "positives": positives, "issues": issues, "body": body}


def make_reply(review):
    author = clean_text(review.get("author", ""))
    name = f"{author}님, " if author else ""
    d = diagnose(review)
    positives = list(dict.fromkeys(d["positives"]))
    issues = list(dict.fromkeys(d["issues"]))

    if d["tone"] == "positive_specific":
        if "프롬프트 품질" in positives and "이미지 생성 결과" in positives:
            return (
                f"{name}소중한 리뷰 감사합니다. 원하는 이미지를 만들 때 기본 프롬프트와 제작 흐름이 도움이 되었고 "
                "결과물 퀄리티도 만족스러우셨다니 정말 기쁩니다. 앞으로도 프롬프트 구성, 이미지 품질, 사용 편의성을 계속 다듬어 더 좋은 결과를 만들 수 있도록 개선하겠습니다."
            )
        detail = ", ".join(positives[:3])
        return f"{name}소중한 리뷰 감사합니다. {detail} 부분을 좋게 봐주셔서 큰 힘이 됩니다. 앞으로도 만족스럽게 이용하실 수 있도록 품질과 편의성을 꾸준히 개선하겠습니다."

    if d["tone"] == "positive_general":
        return f"{name}소중한 리뷰 감사합니다. 좋게 이용해주셔서 큰 힘이 됩니다. 앞으로도 더 안정적이고 만족스러운 경험을 드릴 수 있도록 계속 개선하겠습니다."

    if d["tone"] == "problem":
        target = ", ".join(issues[:2]) if issues else "남겨주신 문제"
        return f"{name}소중한 리뷰 감사합니다. {target}로 불편을 드렸다면 죄송합니다. 남겨주신 내용을 바탕으로 원인을 확인하고 개선하겠습니다. 문제가 계속되면 앱 내 문의로 상세 상황을 보내주시면 더 빠르게 확인하겠습니다."

    return f"{name}소중한 리뷰 감사합니다. 남겨주신 의견을 꼼꼼히 확인해 서비스 개선에 반영하겠습니다."


EXTRACT_JS = r"""
(() => {
  const visible = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const text = el => (el.innerText || el.textContent || el.value || '').replace(/\s+/g, ' ').trim();
  const reviewStart = el => {
    let p = el;
    for (let i = 0; i < 10 && p && p !== document.body; i++, p = p.parentElement) {
      const s = text(p);
      if (s.includes('기기:') && s.includes('앱 버전') && /★|별표|thumb_up|thumb_down/.test(s)) return p;
    }
    return el.closest('div') || el;
  };
  const controls = Array.from(document.querySelectorAll('button,[role="button"]'))
    .filter(visible)
    .filter(b => /답변 수정|답글 게시/.test(text(b)));
  const seen = new Set();
  const reviews = [];
  for (const control of controls) {
    const card = reviewStart(control);
    if (seen.has(card)) continue;
    seen.add(card);
    const raw = text(card);
    const lines = raw.split(/\n|(?<=\.)\s+/).map(v => v.trim()).filter(Boolean);
    const authorLine = lines.find(v =>
      !v.includes('기기:') &&
      !v.includes('앱 버전') &&
      !v.includes('답변') &&
      !v.includes('리뷰') &&
      !/^\d+$/.test(v) &&
      v.length > 0 &&
      v.length <= 80
    ) || '';
    const stars = (raw.match(/★/g) || []).length;
    let rating = stars >= 1 && stars <= 5 ? String(stars) : '';
    const bodyLines = lines.filter(v =>
      !v.includes('기기:') &&
      !v.includes('기기 언어:') &&
      !v.includes('앱 버전') &&
      !v.includes('답변 수정') &&
      !v.includes('답글 게시') &&
      !v.includes('게시 가이드라인') &&
      !v.includes('리뷰 신고') &&
      !v.includes('리뷰 링크') &&
      !/^\d+$/.test(v) &&
      !/^★+$/.test(v) &&
      v !== authorLine
    );
    const currentReplyIdx = bodyLines.findIndex(v => /님,\s*소중한 리뷰/.test(v) || /소중한 리뷰 감사합니다/.test(v));
    const reviewText = (currentReplyIdx >= 0 ? bodyLines.slice(0, currentReplyIdx) : bodyLines).join(' ').trim();
    const currentReply = (currentReplyIdx >= 0 ? bodyLines.slice(currentReplyIdx).join(' ') : '').trim();
    const r = card.getBoundingClientRect();
    reviews.push({
      index: reviews.length,
      author: authorLine,
      rating,
      reviewText,
      currentReply,
      hasEdit: /답변 수정/.test(text(control)),
      hasPublish: /답글 게시/.test(text(control)),
      top: Math.round(r.top + window.scrollY),
      controlText: text(control)
    });
    if (reviews.length >= 10) break;
  }
  return {url: location.href, title: document.title, reviews};
})()
"""


def eval_js(cdp, expression, timeout=30):
    result = cdp.call("Runtime.evaluate", {"expression": expression, "awaitPromise": True, "returnByValue": True}, timeout=timeout)
    return result.get("result", {}).get("value")


def navigate_and_extract(cdp):
    cdp.call("Page.enable")
    cdp.call("Runtime.enable")
    cdp.call("Page.navigate", {"url": REVIEWS_URL})
    time.sleep(5)
    cdp.call("Page.reload", {"ignoreCache": False})
    time.sleep(8)
    data = eval_js(cdp, EXTRACT_JS, timeout=30)
    if data and "accounts.google.com" in data.get("url", ""):
        capture(cdp)
        return {"ok": False, "needsLogin": True, **data}
    return {"ok": True, **(data or {})}


def capture(cdp):
    shot = cdp.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False}, timeout=30)
    with open(SCREENSHOT_PATH, "wb") as f:
        f.write(base64.b64decode(shot["data"]))
    return SCREENSHOT_PATH


def reply_needs_fix(review, desired):
    current = clean_text(review.get("currentReply", ""))
    author = clean_text(review.get("author", ""))
    body = clean_text(review.get("reviewText", ""))
    if not body or not author:
        return False
    if any(bad in author for bad in ["소중한 리뷰", "소중한 응원", "불편을 드려", "보답할 수 있게"]):
        return False
    if not current:
        return True
    desired_core = clean_text(desired)
    bad_negative = any(w in current for w in ["불편", "죄송", "문제가 계속", "원인을 확인"]) and int(review.get("rating") or 0) >= 4
    missing_prompt_specific = any(w in review.get("reviewText", "") for w in ["프롬프트", "이미지", "고퀄"]) and not any(w in current for w in ["프롬프트", "이미지", "퀄리티", "결과"])
    too_different = len(set(desired_core.split()) & set(current.split())) < 4
    return bad_negative or missing_prompt_specific or too_different


ACTION_JS = r"""
async ({index, reply, publish}) => {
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
  const reviewStart = el => {
    let p = el;
    for (let i = 0; i < 10 && p && p !== document.body; i++, p = p.parentElement) {
      const s = text(p);
      if (s.includes('기기:') && s.includes('앱 버전') && /★|별표|thumb_up|thumb_down/.test(s)) return p;
    }
    return el.closest('div') || el;
  };
  const controls = Array.from(document.querySelectorAll('button,[role="button"]'))
    .filter(visible)
    .filter(b => /답변 수정|답글 게시/.test(text(b)));
  if (index >= controls.length) return {ok: false, reason: 'review control index not found'};
  const control = controls[index];
  const card = reviewStart(control);
  if (/답변 수정/.test(text(control))) {
    click(control);
    await sleep(800);
  }
  let box = Array.from(card.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')).filter(visible)[0];
  if (!box) {
    box = Array.from(document.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')).filter(visible)[0];
  }
  if (!box) return {ok: false, reason: 'reply box not found after edit/publish open'};
  click(box);
  box.focus();
  if ('value' in box) {
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')?.set;
    if (setter) {
      setter.call(box, '');
      box.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'deleteContentBackward'}));
      setter.call(box, reply);
      box.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText', data: reply}));
    } else {
      box.value = '';
      box.dispatchEvent(new Event('input', {bubbles: true}));
      box.value = reply;
      box.dispatchEvent(new Event('input', {bubbles: true}));
    }
    box.dispatchEvent(new Event('change', {bubbles: true}));
  } else {
    box.textContent = reply;
    box.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText', data: reply}));
  }
  await sleep(800);
  const br = box.getBoundingClientRect();
  const buttons = Array.from(document.querySelectorAll('button,[role="button"]')).filter(visible);
  const submit = buttons.find(b => {
    const t = text(b);
    const r = b.getBoundingClientRect();
    return /답글 업데이트|답글 게시|업데이트|저장|게시|등록/.test(t) && r.x > 280 && r.top >= br.bottom - 80 && r.top <= br.bottom + 240;
  }) || buttons.find(b => {
    const t = text(b);
    const r = b.getBoundingClientRect();
    return /답글 업데이트|답글 게시|업데이트|저장/.test(t) && r.x > 280;
  });
  if (!submit) return {ok: false, reason: 'submit button not found', reply};
  if (!publish) return {ok: true, dryRun: true, reply};
  click(submit);
  await sleep(1200);
  const confirms = Array.from(document.querySelectorAll('button')).filter(visible);
  const confirm = confirms.find(b => {
    const t = text(b);
    const r = b.getBoundingClientRect();
    return /^(확인|게시|등록|저장|업데이트|답글 업데이트)$/.test(t) && r.x > 280;
  });
  if (confirm) {
    click(confirm);
    await sleep(1200);
    return {ok: true, clicked: 'submit+confirm', reply};
  }
  return {ok: true, clicked: 'submit', reply};
}
"""


def run_combo(publish=False, limit=10):
    ensure_cdp()
    page = get_page()
    cdp = CDP(page["webSocketDebuggerUrl"])
    try:
        extracted = navigate_and_extract(cdp)
        report = {
            "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "publish": publish,
            "extracted": extracted,
            "actions": [],
        }
        if not extracted.get("ok"):
            save_json(REPORT_PATH, report)
            return report

        reviews = extracted.get("reviews", [])[:limit]
        for review in reviews:
            desired = make_reply(review)
            diagnosis = diagnose(review)
            needs = reply_needs_fix(review, desired)
            action = {
                "index": review.get("index"),
                "author": review.get("author"),
                "rating": review.get("rating"),
                "reviewText": review.get("reviewText"),
                "currentReply": review.get("currentReply"),
                "diagnosis": diagnosis,
                "desiredReply": desired,
                "needsFix": needs,
            }
            if not review.get("reviewText") or any(bad in str(review.get("author", "")) for bad in ["소중한 리뷰", "소중한 응원", "불편을 드려", "보답할 수 있게"]):
                action["result"] = {"ok": True, "skipped": "quality gate blocked unreliable extraction"}
                report["actions"].append(action)
                continue
            if needs:
                if publish:
                    expr = f"({ACTION_JS})({json.dumps({'index': review.get('index'), 'reply': desired, 'publish': True}, ensure_ascii=True)})"
                    action["result"] = eval_js(cdp, expr, timeout=60)
                    time.sleep(1)
                else:
                    action["result"] = {"ok": True, "dryRun": True, "plannedOnly": True}
            else:
                action["result"] = {"ok": True, "skipped": "current reply already matches diagnosis"}
            report["actions"].append(action)

        report["screenshot"] = capture(cdp)
        report["finishedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        db = load_db()
        db.setdefault("runs", []).append(report)
        for action in report["actions"]:
            key = f"{action.get('author')}|{action.get('rating')}|{action.get('reviewText')}"
            db.setdefault("reviews", {})[key] = action
        save_json(DB_PATH, db)
        save_json(REPORT_PATH, report)
        return report
    finally:
        cdp.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    report = run_combo(publish=args.publish, limit=args.limit)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\nReport: {REPORT_PATH}")
    print(f"Screenshot: {SCREENSHOT_PATH}")


if __name__ == "__main__":
    main()
