#!/usr/bin/env python3
"""Hourly Google Play review reply combo.

This is the single program entrypoint for the recurring review workflow:
read the reply guidance, reload the open Play Console reviews page once,
capture screenshots, inspect the first page, click empty reply boxes directly,
verify the blue publish button appears, write a review-specific reply, publish,
and verify the page is left with edit controls instead of empty publish blocks.
"""
from __future__ import annotations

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
from datetime import datetime, timedelta, timezone
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

CDP_HOST = "127.0.0.1"
CDP_PORT = 9222
REVIEWS_URL = "https://play.google.com/console/u/0/developers/6773405528986136291/app/4973437845295956389/user-feedback/reviews"

REFERENCE_PATH = ROOT / "google_review_refer.md"
PRIORITY_PATH = ROOT / "무조건_최우선_지침.md"
DESIGN_PATH = ROOT / "textbattle_essencial_design.md"
REVIEW_MEMORY_PATH = ROOT / "review_memory.md"

REPORT_PATH = ROOT / "google_review_hourly_combo_report.json"
DB_PATH = ROOT / "google_review_hourly_reply_db.json"
BEFORE_SCREENSHOT = ROOT / "google_review_hourly_before.png"
AFTER_SCREENSHOT = ROOT / "google_review_hourly_after.png"


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def read_required(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"Required guidance file is missing: {path}")
    return path.read_text(encoding="utf-8", errors="replace")


def ensure_review_memory() -> None:
    if REVIEW_MEMORY_PATH.exists():
        return
    REVIEW_MEMORY_PATH.write_text(
        "# Google Review Automation Memory\n\n"
        "## Rules\n"
        "- Every 3 hours, summarize the conversation/work state into this file.\n"
        "- When the Google review automation session resets, read this file first.\n"
        "- Before running review automation after a reset, check the most recent 2 days of entries.\n"
        "- Do not edit already posted replies shown as `답변 수정`.\n"
        "- Reply in the review's `기기 언어` and do not address the reviewer by name.\n\n",
        encoding="utf-8",
    )


def parse_memory_heading(line: str) -> datetime | None:
    if not line.startswith("## "):
        return None
    raw = line[3:].strip()
    tz = None
    if raw.endswith(" 대한민국 표준시"):
        raw = raw[: -len(" 대한민국 표준시")]
        tz = timezone(timedelta(hours=9), "KST")
    elif raw.endswith(" KST"):
        raw = raw[:-4]
        tz = timezone(timedelta(hours=9), "KST")
    elif raw.endswith(" UTC"):
        raw = raw[:-4]
        tz = timezone.utc
    for fmt in ("%Y-%m-%d %H:%M %Z", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S"):
        try:
            parsed = datetime.strptime(raw, fmt)
            if tz is not None:
                parsed = parsed.replace(tzinfo=tz)
            if parsed.tzinfo is None:
                parsed = parsed.astimezone()
            return parsed
        except ValueError:
            continue
    return None


def read_recent_review_memory(days: int = 2) -> str:
    ensure_review_memory()
    text = REVIEW_MEMORY_PATH.read_text(encoding="utf-8", errors="replace")
    cutoff = datetime.now().astimezone() - timedelta(days=days)
    sections = []
    current = []
    current_dt = None
    for line in text.splitlines():
        parsed = parse_memory_heading(line)
        if parsed is not None:
            if current and current_dt and current_dt >= cutoff:
                sections.append("\n".join(current))
            current = [line]
            current_dt = parsed
        elif current:
            current.append(line)
    if current and current_dt and current_dt >= cutoff:
        sections.append("\n".join(current))
    return "\n\n".join(sections).strip()


def latest_memory_time() -> datetime | None:
    ensure_review_memory()
    latest = None
    for line in REVIEW_MEMORY_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
        parsed = parse_memory_heading(line)
        if parsed and (latest is None or parsed > latest):
            latest = parsed
    return latest


def append_review_memory(summary: str, force: bool = False) -> None:
    ensure_review_memory()
    latest = latest_memory_time()
    now = datetime.now().astimezone()
    if not force and latest and now - latest < timedelta(hours=3):
        return
    with REVIEW_MEMORY_PATH.open("a", encoding="utf-8") as fh:
        fh.write(f"\n## {now.strftime('%Y-%m-%d %H:%M %Z')}\n{summary.strip()}\n")


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def http_json(url: str, timeout: int = 5):
    with urllib.request.urlopen(url, timeout=timeout) as res:
        return json.loads(res.read().decode("utf-8"))


def chrome_path() -> str:
    candidates = [
        os.environ.get("CHROME_PATH"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return "chrome"


def ensure_cdp_chrome() -> None:
    try:
        http_json(f"http://{CDP_HOST}:{CDP_PORT}/json/version", timeout=2)
        return
    except Exception:
        pass

    profile = ROOT / "chrome-cdp-profile"
    profile.mkdir(exist_ok=True)
    subprocess.Popen(
        [
            chrome_path(),
            f"--remote-debugging-port={CDP_PORT}",
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--no-default-browser-check",
            REVIEWS_URL,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            http_json(f"http://{CDP_HOST}:{CDP_PORT}/json/version", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("Chrome CDP did not start on port 9222")


class CDP:
    def __init__(self, ws_url: str):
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

    def _send_frame(self, text: str):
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

    def _recv_exact(self, size: int) -> bytes:
        chunks = []
        remaining = size
        while remaining:
            chunk = self.sock.recv(remaining)
            if not chunk:
                raise RuntimeError("socket closed")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def recv(self):
        while True:
            header = self._recv_exact(2)
            opcode = header[0] & 0x0F
            masked = header[1] & 0x80
            size = header[1] & 0x7F
            if size == 126:
                size = struct.unpack("!H", self._recv_exact(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else b""
            payload = self._recv_exact(size) if size else b""
            if masked:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 1:
                return json.loads(payload.decode("utf-8"))

    def call(self, method: str, params=None, timeout: int = 30):
        msg_id = self.next_id
        self.next_id += 1
        self._send_frame(json.dumps({"id": msg_id, "method": method, "params": params or {}}, ensure_ascii=False))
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


def get_or_create_reviews_tab() -> dict:
    tabs = http_json(f"http://{CDP_HOST}:{CDP_PORT}/json")
    for tab in tabs:
        if tab.get("type") == "page" and "/user-feedback/reviews" in tab.get("url", ""):
            return tab
    encoded = urllib.parse.quote(REVIEWS_URL, safe="")
    return http_json(f"http://{CDP_HOST}:{CDP_PORT}/json/new?{encoded}")


def capture_screenshot(cdp: CDP, path: Path) -> str:
    shot = cdp.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False}, timeout=30)
    path.write_bytes(base64.b64decode(shot["data"]))
    return str(path)


def review_key(review: dict) -> str:
    raw = "|".join(str(review.get(k, "")) for k in ["author", "rating", "deviceLanguage", "reviewText"])
    if not clean(review.get("author", "")) and not clean(review.get("reviewText", "")):
        raw = "|".join(str(review.get(k, "")) for k in ["index", "pageY", "controlText", "cardText"])
    return hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:16]


def review_snapshot(review: dict) -> dict:
    card_text = clean(review.get("cardText", ""))
    reply_text = ""
    if "brightness_1" in card_text:
        reply_text = card_text.split("brightness_1", 1)[1].strip()
    return {
        "index": review.get("index"),
        "author": normalize_author(review.get("author", "")),
        "deviceLanguage": review.get("deviceLanguage"),
        "rating": review.get("rating"),
        "reviewText": review.get("reviewText"),
        "controlText": review.get("controlText"),
        "replyText": reply_text[:800],
        "cardHash": hashlib.sha256(card_text.encode("utf-8", errors="replace")).hexdigest()[:16],
    }


def remember_visible_reviews(db: dict, controls: list[dict]) -> list[dict]:
    remembered = []
    review_store = db.setdefault("reviews", {})
    for review in controls[:10]:
        key = review_key(review)
        snapshot = review_snapshot(review)
        previous = review_store.get(key)
        changed = bool(previous) and any(
            previous.get(field) != snapshot.get(field)
            for field in ("rating", "reviewText", "replyText", "cardHash")
        )
        review_store[key] = {
            **(previous or {}),
            **snapshot,
            "key": key,
            "lastSeenAt": now_iso(),
            "changedSinceLastSeen": changed,
        }
        remembered.append({"key": key, "changedSinceLastSeen": changed, **snapshot})
    return remembered


def clean(value: str) -> str:
    return " ".join((value or "").split())


def normalize_author(value: str) -> str:
    author = clean(value).replace("expand_more ", "").replace("flag link", "").strip()
    if "최근 리뷰순" in author:
        author = author.split("최근 리뷰순", 1)[1].strip()
    return author


def reply_language(review: dict) -> str:
    language = clean(review.get("deviceLanguage", "")).lower()
    if "영어" in language or "english" in language:
        return "en"
    if "일본" in language or "japanese" in language or "日本" in language:
        return "ja"
    if "중국" in language or "chinese" in language or "中文" in language:
        return "zh"
    return "ko"


def build_reply(review: dict) -> str:
    # Do not address the reviewer by name. Start directly with the message body.
    rating = int(review.get("rating") or 0)
    text = clean(review.get("reviewText", ""))
    card_text = clean(review.get("cardText", ""))
    combined = f"{text} {card_text}"
    lower = combined.lower()
    lang = reply_language(review)

    def has_any(words: list[str]) -> bool:
        return any(word.lower() in lower for word in words)

    fixed_or_satisfied = has_any([
        "고쳤", "고쳐", "해결", "수정", "나아졌", "좋아졌", "괜찮아졌", "만족", "다행",
        "fixed", "resolved", "better now", "improved", "satisfied",
        "修正", "改善", "解決", "直った", "満足",
        "修复", "改善", "解决", "满意",
    ]) and (rating >= 4 or "수정됨" in combined or "edited" in lower)
    positive = rating >= 4 or has_any([
        "재밌", "좋", "괜찮", "고퀄", "만족", "흥미", "응원", "감사",
        "fun", "good", "great", "love", "enjoy", "thanks",
        "面白", "良い", "楽しい", "ありがとう",
        "好玩", "很好", "喜欢", "感谢",
    ])
    system_issue = has_any([
        "시스템", "기획", "수익", "광고", "티켓", "전투", "원정대", "카드", "능력", "발동",
        "가이드", "밸런스", "레벨", "점수", "오류", "버그", "프롬프트", "이미지", "제한",
        "system", "design", "monetization", "revenue", "ads", "ticket", "battle", "card",
        "ability", "guide", "balance", "level", "score", "bug", "error", "prompt", "image",
        "システム", "収益", "広告", "チケット", "バトル", "カード", "能力", "ガイド", "バランス", "不具合",
        "系统", "收益", "广告", "票券", "战斗", "卡牌", "能力", "指南", "平衡", "错误",
    ])
    negative = rating <= 2 or has_any([
        "불만", "별로", "최악", "실망", "짜증", "불편", "안됨", "문제", "환불", "싫", "아쉽", "어렵",
        "bad", "worse", "broken", "unhappy", "disappointed", "annoying", "not working", "refund",
        "不満", "残念", "問題", "使いにく", "悪い",
        "不满", "失望", "问题", "不能用", "糟糕",
    ])
    off_topic = "god" in lower or "jesus" in lower or "하나님" in text or "예수" in text

    replies = {
        "ko": {
            "fixed": "수정 후 다시 의견을 남겨주셔서 감사합니다. 불편하셨던 부분이 나아지고 만족하셨다니 다행입니다. 여기서 멈추지 않고 전투 흐름, 안내, 안정성을 계속 점검해 더 좋은 경험으로 이어가겠습니다.",
            "positive": "소중한 리뷰 감사합니다. 남겨주신 칭찬과 만족 의견은 큰 힘이 됩니다. 앞으로도 전투 재미, 콘텐츠 흐름, 이미지 품질을 꾸준히 다듬어 지금보다 더 안정적이고 즐거운 경험을 드리겠습니다.",
            "system": "구체적인 시스템 의견 감사합니다. 말씀해주신 내용은 기획서의 전투 흐름, 성장 구조, 편의성 기준과 함께 진지하게 검토하겠습니다. 수정 방향을 내부적으로 논의하고 업데이트에 반영할 수 있도록 살피겠습니다.",
            "off_topic": "메시지를 남겨주셔서 감사합니다. 이 리뷰 공간에서는 앱 사용 경험과 게임 개선에 집중해 확인하겠습니다. 더 안정적이고 즐거운 플레이 경험을 드릴 수 있도록 계속 다듬겠습니다.",
            "negative": "불편을 드려 죄송합니다. 남겨주신 불만과 문제 상황을 가볍게 보지 않고 원인을 확인하겠습니다. 개선 방향을 논의해 전투 흐름, 편의성, 안정성이 더 나아지도록 반영하겠습니다.",
            "neutral": "소중한 리뷰 감사합니다. 남겨주신 내용을 꼼꼼히 확인해 플레이 흐름, 콘텐츠, 편의성을 계속 개선하겠습니다. 앞으로도 더 안정적이고 즐거운 경험을 드릴 수 있도록 다듬어가겠습니다.",
        },
        "en": {
            "fixed": "Thank you for updating the review. We are glad the issue feels better now. We will keep checking battle flow, guidance, and stability so the experience continues to improve instead of stopping here.",
            "positive": "Thank you for the thoughtful review. Your positive feedback means a lot to us. We will keep improving battle flow, content, and image quality so the experience stays stable and becomes more enjoyable.",
            "system": "Thank you for the detailed system feedback. We will review it seriously against our design plan, including battle flow, progression, balance, and usability, then discuss the right direction for improvements.",
            "off_topic": "Thank you for leaving a message. This review space is focused on app experience and game improvements, so we will keep working to provide a more stable and enjoyable play experience.",
            "negative": "We are sorry the experience was frustrating. We will review the issue you described, identify the cause, and discuss improvements to battle flow, usability, and stability so the experience can get better.",
            "neutral": "Thank you for the review. We will carefully review your feedback and keep improving the play flow, content, and usability so the experience becomes more stable and enjoyable.",
        },
        "ja": {
            "fixed": "レビューを更新してくださりありがとうございます。不便だった点が改善され、満足いただけたなら何よりです。今後もバトルの流れ、案内、安定性を継続して見直します。",
            "positive": "レビューありがとうございます。満足していただけた内容は大きな励みになります。今後もバトルの楽しさ、コンテンツの流れ、画像品質を継続して改善していきます。",
            "system": "具体的なシステム面のご意見ありがとうございます。企画書のバトル進行、成長構造、使いやすさ、バランスと照らし合わせ、修正方向を真剣に検討します。",
            "off_topic": "メッセージありがとうございます。このレビュー欄ではアプリ体験とゲーム改善に集中して確認し、より安定して楽しめるプレイ体験を提供できるよう改善します。",
            "negative": "ご不便をおかけして申し訳ありません。いただいた不満や問題点を確認し、原因を見直したうえで、バトルの流れ、使いやすさ、安定性の改善を検討します。",
            "neutral": "レビューありがとうございます。いただいた内容を確認し、プレイの流れ、コンテンツ、使いやすさを継続して改善し、より安定して楽しめる体験を目指します。",
        },
        "zh": {
            "fixed": "感谢您更新评论。很高兴之前不便的部分已经改善，并让您感到满意。我们会继续检查战斗流程、说明和稳定性，让体验持续变好。",
            "positive": "感谢您的评价和肯定。看到您对体验感到满意，对我们很有帮助。我们会继续优化战斗乐趣、内容流程和图片质量，带来更稳定、更愉快的体验。",
            "system": "感谢具体的系统反馈。我们会结合设计文档，认真检查战斗流程、成长结构、平衡和易用性，并讨论合适的修改方向。",
            "off_topic": "感谢留言。此评论区主要用于查看应用体验和游戏改进意见，我们会继续优化，努力提供更稳定、更有趣的游玩体验。",
            "negative": "很抱歉带来了不便。我们会认真确认您提出的不满和问题，查明原因，并讨论战斗流程、易用性和稳定性的改进方向。",
            "neutral": "感谢评价。我们会仔细查看您的意见，持续改善游玩流程、内容和易用性，努力提供更稳定、更有趣的体验。",
        },
    }

    if fixed_or_satisfied:
        kind = "fixed"
    elif off_topic:
        kind = "off_topic"
    elif system_issue:
        kind = "system"
    elif negative:
        kind = "negative"
    elif positive:
        kind = "positive"
    else:
        kind = "neutral"
    return replies[lang][kind][:320]


EXTRACT_JS = r"""
async () => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const visible = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const text = el => (el.innerText || el.textContent || el.value || '').replace(/\s+/g, ' ').trim();
  const pageTextNodes = () => {
    const out = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while (n = walker.nextNode()) {
      const t = n.nodeValue.replace(/\s+/g, ' ').trim();
      if (!t || t.length < 2) continue;
      const el = n.parentElement;
      if (!el || !visible(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0 || r.x < 12) continue;
      out.push({text:t, pageY: Math.round(window.scrollY + r.top), x: Math.round(r.x)});
    }
    return out;
  };
  const reviewFromNearby = (nearby) => {
    let joined = nearby.map(n => n.text).join(' ');
    const authorMatches = [...joined.matchAll(/(?:^|\s|expand_more\s+)([^0-9]{1,80}?)\s+flag link\s+20\d{2}년/g)];
    const authorMatch = authorMatches.length ? authorMatches[authorMatches.length - 1] : null;
    const deviceLanguageMatch = joined.match(/기기 언어:\s*([^\s]+)/);
    const rating = Math.min(5, (joined.match(/\bstar\b/g) || []).length);
    let reviewText = joined
      .replace(/^.*?앱 버전 이름:\s*[-\d.]+/s, '')
      .replace(/\bbrightness_1\b.*$/s, '')
      .replace(/thumb_up|thumb_down|visibility_off|flag|link|expand_more|영어에서 번역됨|원본 리뷰 표시/g, ' ')
      .replace(/\bstar\b/g, ' ')
      .replace(/답글 게시|답변 수정|답글 업데이트|게시 가이드라인 읽기|기록\(\d+\)|표시/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
    return {
      author: authorMatch ? authorMatch[1].trim() : '',
      deviceLanguage: deviceLanguageMatch ? deviceLanguageMatch[1].trim() : '',
      rating,
      reviewText,
      cardText: joined.slice(0, 1800)
    };
  };
  const controls = [];
  const maxY = Math.min(Math.max(document.documentElement.scrollHeight, document.body.scrollHeight), 6500);
  for (let y = 0; y <= maxY; y += 520) {
    window.scrollTo(0, y);
    await sleep(200);
    const nodes = pageTextNodes();
    for (const control of Array.from(document.querySelectorAll('button,[role="button"]')).filter(visible)) {
      const label = text(control);
      if (!/답글 게시|답변 수정|답글 업데이트/.test(label)) continue;
      const cr = control.getBoundingClientRect();
      const pageY = Math.round(window.scrollY + cr.top);
      if (controls.some(c => Math.abs(c.pageY - pageY) < 35 && c.controlText === label)) continue;
      const nearby = nodes
        .filter(n => n.pageY >= pageY - 520 && n.pageY <= pageY + 80)
        .sort((a,b) => a.pageY - b.pageY || a.x - b.x);
      const parsed = reviewFromNearby(nearby);
      controls.push({
        index: controls.length,
        controlText: label,
        pageY,
        author: parsed.author,
        deviceLanguage: parsed.deviceLanguage,
        rating: parsed.rating,
        reviewText: parsed.reviewText,
        cardText: parsed.cardText
      });
    }
  }
  window.scrollTo(0, 0);
  return {
    url: location.href,
    title: document.title,
    controls: controls.sort((a,b) => a.pageY - b.pageY).slice(0, 10),
    publishCount: controls.filter(c => c.controlText.includes('답글 게시')).length,
    editCount: controls.filter(c => c.controlText.includes('답변 수정')).length,
    updateCount: controls.filter(c => c.controlText.includes('답글 업데이트')).length
  };
}
"""


ACTION_JS = r"""
async ({targetPageY, reply, publish}) => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const visible = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const text = el => (el.innerText || el.textContent || el.value || '').replace(/\s+/g, ' ').trim();
  const click = el => {
    el.scrollIntoView({block:'center', inline:'center'});
    el.dispatchEvent(new MouseEvent('mousedown', {bubbles:true, cancelable:true, view:window}));
    el.dispatchEvent(new MouseEvent('mouseup', {bubbles:true, cancelable:true, view:window}));
    el.click();
  };
  window.scrollTo(0, Math.max(0, targetPageY - 380));
  await sleep(300);
  const controls = Array.from(document.querySelectorAll('button,[role="button"]')).filter(visible)
    .map(el => ({el, label:text(el), r:el.getBoundingClientRect()}))
    .filter(x => /답글 게시/.test(x.label))
    .map(x => ({...x, pageY: Math.round(window.scrollY + x.r.top)}))
    .sort((a,b) => Math.abs(a.pageY - targetPageY) - Math.abs(b.pageY - targetPageY));
  const control = controls[0];
  if (!control || Math.abs(control.pageY - targetPageY) > 220) return {ok:false, reason:'target publish control not found'};
  click(control.el);
  await sleep(600);
  const boxes = Array.from(document.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')).filter(visible);
  const box = boxes.sort((a,b) => Math.abs((window.scrollY + a.getBoundingClientRect().top) - targetPageY) - Math.abs((window.scrollY + b.getBoundingClientRect().top) - targetPageY))[0];
  if (!box) return {ok:false, reason:'reply textbox not found after direct click', clicked:control.label};
  click(box);
  box.focus();
  if ('value' in box) {
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    setter.call(box, '');
    box.dispatchEvent(new InputEvent('input', {bubbles:true, inputType:'deleteContentBackward'}));
    setter.call(box, reply);
    box.dispatchEvent(new InputEvent('input', {bubbles:true, inputType:'insertText', data:reply}));
    box.dispatchEvent(new Event('change', {bubbles:true}));
  } else {
    box.textContent = reply;
    box.dispatchEvent(new InputEvent('input', {bubbles:true, inputType:'insertText', data:reply}));
  }
  await sleep(600);
  const br = box.getBoundingClientRect();
  const buttons = Array.from(document.querySelectorAll('button,[role="button"]')).filter(visible);
  const submit = buttons.find(b => {
    const t = text(b);
    const r = b.getBoundingClientRect();
    return /답글 게시|게시|등록/.test(t) && r.x > 250 && r.top >= br.bottom - 80 && r.top <= br.bottom + 240;
  }) || buttons.find(b => /답글 게시/.test(text(b)));
  if (!submit) return {ok:false, reason:'blue submit button did not appear', reply};
  const submitText = text(submit);
  if (!publish) return {ok:true, dryRun:true, clicked:control.label, blueButton:submitText, reply};
  if (submit.disabled || submit.getAttribute('aria-disabled') === 'true') return {ok:false, reason:'submit disabled', blueButton:submitText, reply};
  click(submit);
  await sleep(1300);
  const confirm = Array.from(document.querySelectorAll('button,[role="button"]')).filter(visible).find(b => /^(확인|게시|등록|저장)$/.test(text(b)));
  if (confirm && confirm !== submit) {
    click(confirm);
    await sleep(1300);
    return {ok:true, clicked:control.label, submitted:submitText, confirmed:text(confirm), reply};
  }
  return {ok:true, clicked:control.label, submitted:submitText, reply};
}
"""


def evaluate(cdp: CDP, js: str, args=None, timeout: int = 60):
    expr = f"({js})({json.dumps(args or {}, ensure_ascii=False)})"
    return cdp.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True}, timeout=timeout).get("result", {}).get("value")


def extract_when_ready(cdp: CDP, attempts: int = 4) -> dict:
    state = {}
    for attempt in range(attempts):
        state = evaluate(cdp, EXTRACT_JS, timeout=90) or {}
        if state.get("controls") or state.get("publishCount") or state.get("editCount") or state.get("updateCount"):
            return state
        if attempt < attempts - 1:
            time.sleep(2)
    return state


def run_combo(publish: bool) -> dict:
    ensure_review_memory()
    recent_memory = read_recent_review_memory(days=2)
    priority = read_required(PRIORITY_PATH)
    reference = read_required(REFERENCE_PATH)
    design = DESIGN_PATH.read_text(encoding="utf-8", errors="replace") if DESIGN_PATH.exists() else ""

    ensure_cdp_chrome()
    tab = get_or_create_reviews_tab()
    cdp = CDP(tab["webSocketDebuggerUrl"])
    db = load_json(DB_PATH, {"reviews": {}, "runs": []})
    report = {
        "startedAt": now_iso(),
        "publish": publish,
        "guidanceRead": [str(REVIEW_MEMORY_PATH), str(PRIORITY_PATH), str(REFERENCE_PATH), str(DESIGN_PATH)],
        "recentMemoryChecked": bool(recent_memory),
        "actions": [],
    }

    try:
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        cdp.call("Page.navigate", {"url": REVIEWS_URL}, timeout=30)
        time.sleep(3)
        cdp.call("Page.reload", {"ignoreCache": False}, timeout=30)
        time.sleep(5)

        report["beforeScreenshot"] = capture_screenshot(cdp, BEFORE_SCREENSHOT)
        extracted = extract_when_ready(cdp)
        report["beforeState"] = extracted
        report["rememberedReviews"] = remember_visible_reviews(db, extracted.get("controls", []))

        for review in extracted.get("controls", []):
            if not (review.get("controlText") or "").startswith("답글 게시"):
                continue
            reply = build_reply(review)
            key = review_key(review)
            action = {
                "key": key,
                "index": review.get("index"),
                "author": review.get("author"),
                "deviceLanguage": review.get("deviceLanguage"),
                "rating": review.get("rating"),
                "reviewText": review.get("reviewText"),
                "reply": reply,
            }
            result = evaluate(cdp, ACTION_JS, {"targetPageY": review.get("pageY"), "reply": reply, "publish": publish}, timeout=90)
            action["result"] = result
            report["actions"].append(action)
            db.setdefault("reviews", {})[key] = {
                **action,
                "lastSeenAt": now_iso(),
                "lastPostedAt": now_iso() if publish and result and result.get("ok") and not result.get("dryRun") else None,
            }
            time.sleep(1)

        report["afterScreenshot"] = capture_screenshot(cdp, AFTER_SCREENSHOT)
        report["afterState"] = extract_when_ready(cdp)
        report["finishedAt"] = now_iso()
        db.setdefault("runs", []).append({
            "at": report["finishedAt"],
            "publish": publish,
            "beforePublishCount": report.get("beforeState", {}).get("publishCount"),
            "afterPublishCount": report.get("afterState", {}).get("publishCount"),
            "actions": len(report["actions"]),
        })
        append_review_memory(
            "\n".join([
                f"- Combo run completed at {report['finishedAt']}.",
                f"- Mode: {'publish' if publish else 'dry-run'}.",
                f"- Before publish count: {report.get('beforeState', {}).get('publishCount')}.",
                f"- After publish count: {report.get('afterState', {}).get('publishCount')}.",
                f"- Actions performed: {len(report['actions'])}.",
                "- Required reset rule remains: read the most recent 2 days of `review_memory.md` before automation work.",
            ])
        )
        return report
    finally:
        cdp.close()
        save_json(DB_PATH, db)
        save_json(REPORT_PATH, report)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the hourly Google Play review reply combo.")
    parser.add_argument("--publish", action="store_true", help="Actually click publish/update buttons after verifying the blue button appears.")
    args = parser.parse_args()
    report = run_combo(publish=args.publish)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\nReport: {REPORT_PATH}")
    print(f"Before screenshot: {BEFORE_SCREENSHOT}")
    print(f"After screenshot: {AFTER_SCREENSHOT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
