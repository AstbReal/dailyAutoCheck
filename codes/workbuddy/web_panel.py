# encoding=utf8
from __future__ import annotations

import argparse
import base64
import json
import os
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .gen_data import DEFAULT_PREFIX, build_line, var_suffix
from .web_login import (
    CONSOLE_URL,
    DEFAULT_OUTPUT,
    LOGIN_PROBE_JS,
    PROFILE_ROOT,
    append_line,
    cookie_header,
    verify,
)

VIEWPORT = {"width": 1180, "height": 820}
FRAME_INTERVAL = 0.9
DEFAULT_TIMEOUT = 600
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
)

PANEL_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WorkBuddy 网页版凭据</title>
<style>
  :root { --bg:#0f1115; --card:#171a21; --line:#262b36; --text:#e6e9ef;
          --muted:#8b93a3; --accent:#4c8dff; --ok:#35c07a; --warn:#f0b429; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--text);
         font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif; }
  .wrap { max-width: 1000px; margin:0 auto; padding:32px 20px 80px; }
  h1 { font-size:20px; margin:0 0 6px; }
  p.sub { color:var(--muted); margin:0 0 20px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px; margin-bottom:16px; }
  .row { display:flex; gap:10px; flex-wrap:wrap; align-items:center; }
  input[type=text] { flex:1 1 220px; background:#0c0e12; color:var(--text);
    border:1px solid var(--line); border-radius:8px; padding:9px 12px; font:inherit; }
  button { border:0; border-radius:8px; padding:9px 14px; font:inherit; cursor:pointer;
    background:var(--accent); color:#fff; }
  button.ghost { background:transparent; border:1px solid var(--line); color:var(--text); }
  button:disabled { opacity:.45; cursor:not-allowed; }
  .status { display:flex; gap:10px; align-items:center; color:var(--muted); margin-top:12px; }
  .dot { width:9px; height:9px; border-radius:50%; background:var(--muted); }
  .dot.running { background:var(--warn); animation:pulse 1.2s infinite; }
  .dot.done { background:var(--ok); }
  .dot.error { background:#e5484d; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.3} }
  .screenbox { background:#0c0e12; border:1px solid var(--line); border-radius:10px;
               overflow:hidden; position:relative; min-height:200px; display:flex;
               align-items:center; justify-content:center; }
  .screenbox img { width:100%; display:block; cursor:crosshair; }
  .screenbox .placeholder { color:var(--muted); padding:60px 0; }
  .log { margin:14px 0 0; padding:12px; background:#0c0e12; border:1px solid var(--line);
         border-radius:8px; height:110px; overflow:auto; color:var(--muted); font-size:12px; }
  .result { display:none; }
  .result.show { display:block; }
  textarea { width:100%; height:120px; resize:vertical; background:#0c0e12; color:var(--text);
    border:1px solid var(--line); border-radius:8px; padding:12px; font:12px/1.5 Consolas,monospace; }
  .meta { color:var(--muted); font-size:12px; margin:8px 0; }
  .hint { color:var(--warn); font-size:12px; }
</style>
</head>
<body>
<div class="wrap">
  <h1>WorkBuddy 网页版凭据</h1>
  <p class="sub">登录页内嵌在下面，扫码或用手机号都行，不弹浏览器窗口。登录成功后凭据直接显示在这里。</p>

  <div class="card">
    <div class="row">
      <input id="name" type="text" placeholder="账号名，例如 Jiay">
      <button id="start" onclick="start()">打开登录页</button>
      <button class="ghost" onclick="reset()">重置</button>
    </div>
    <div class="row" style="margin-top:10px">
      <input id="typed" type="text" placeholder="先点页面里的输入框，再在这里输入内容">
      <button class="ghost" onclick="sendText()">输入</button>
      <button class="ghost" onclick="sendKey('Enter')">回车</button>
      <button class="ghost" onclick="sendKey('Backspace')">退格</button>
    </div>
    <div class="status"><span id="dot" class="dot"></span><span id="stateText">未开始</span></div>
    <pre class="log" id="log"></pre>
  </div>

  <div class="card">
    <div class="screenbox" id="screenbox">
      <div class="placeholder" id="placeholder">点「打开登录页」开始</div>
      <img id="screen" alt="" style="display:none">
    </div>
  </div>

  <div class="card result" id="result">
    <div class="row">
      <button onclick="copyLine()">复制整行</button>
      <button class="ghost" onclick="saveLine()">保存到文件</button>
      <span class="meta" id="saveMsg"></span>
    </div>
    <div class="meta" id="meta"></div>
    <textarea id="line" readonly></textarea>
    <div class="hint">凭据等同账号登录态，别截图外传；Cookie 与 UA 绑定，两个字段要一起用。</div>
  </div>
</div>

<script>
const $ = (id) => document.getElementById(id);
let timer = null, lastShot = '';

function setState(state, text) {
  $('dot').className = 'dot ' + state;
  $('stateText').textContent = text;
}

function post(url, body) {
  return fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body||{})});
}

async function start() {
  const name = $('name').value.trim();
  if (!name) { $('name').focus(); return; }
  $('start').disabled = true;
  $('result').classList.remove('show');
  lastShot = '';
  const r = await post('/api/start', {name});
  if (!r.ok) {
    const err = await r.json();
    setState('error', err.error || '启动失败');
    $('start').disabled = false;
    return;
  }
  setState('running', '正在打开登录页…');
  poll();
}

$('screen').addEventListener('click', (ev) => {
  const img = $('screen');
  const rect = img.getBoundingClientRect();
  const x = Math.round((ev.clientX - rect.left) * (img.naturalWidth / rect.width));
  const y = Math.round((ev.clientY - rect.top) * (img.naturalHeight / rect.height));
  post('/api/click', {x, y});
});

function sendText() {
  const text = $('typed').value;
  if (!text) return;
  post('/api/type', {text});
  $('typed').value = '';
  $('typed').focus();
}

function sendKey(key) { post('/api/key', {key}); }

async function poll() {
  clearTimeout(timer);
  const r = await fetch('/api/status');
  const s = await r.json();
  $('log').textContent = (s.log || []).join('\\n');
  $('log').scrollTop = $('log').scrollHeight;

  if (s.screen) {
    if (s.screen !== lastShot) {
      lastShot = s.screen;
      $('screen').src = s.screen;
      $('screen').style.display = 'block';
      $('placeholder').style.display = 'none';
    }
  } else {
    $('screen').style.display = 'none';
    $('placeholder').style.display = 'block';
  }

  if (s.state === 'running') {
    setState('running', '登录页已载入，直接在上面操作');
    timer = setTimeout(poll, 900);
  } else if (s.state === 'done') {
    setState('done', '已获取凭据');
    $('start').disabled = false;
    if (s.result) {
      $('line').value = s.result.line;
      $('meta').textContent = '账号 ' + s.result.name + ' → 变量 ' + s.result.var_name +
        '（今日已签到=' + s.result.checked_in + '，连续 ' + s.result.streak + ' 天）';
      $('result').classList.add('show');
    }
  } else if (s.state === 'error') {
    setState('error', s.message || '失败');
    $('start').disabled = false;
  } else {
    setState('', '未开始');
    $('start').disabled = false;
  }
}

async function copyLine() {
  const text = $('line').value;
  try { await navigator.clipboard.writeText(text); $('saveMsg').textContent = '已复制'; }
  catch (e) { $('line').select(); document.execCommand('copy'); $('saveMsg').textContent = '已复制'; }
}

async function saveLine() {
  const r = await post('/api/save', {line: $('line').value});
  const data = await r.json();
  $('saveMsg').textContent = data.ok ? '已写入 ' + data.path : (data.error || '保存失败');
}

function reset() {
  clearTimeout(timer);
  lastShot = '';
  $('screen').style.display = 'none';
  $('placeholder').style.display = 'block';
  $('log').textContent = '';
  $('result').classList.remove('show');
  $('start').disabled = false;
  $('saveMsg').textContent = '';
  setState('', '未开始');
}

poll();
</script>
</body>
</html>
"""

STATE = {
    "state": "idle",
    "message": "",
    "log": [],
    "result": None,
    "screen": "",
    "commands": [],
}
LOCK = threading.Lock()


def add_log(message: str) -> None:
    with LOCK:
        if STATE["state"] != "running":
            return
        STATE["log"].append(message)
        if len(STATE["log"]) > 200:
            STATE["log"] = STATE["log"][-200:]


def fail(message: str) -> None:
    with LOCK:
        STATE.update(state="error", message=message, screen="")


def take_commands() -> list[dict]:
    with LOCK:
        commands = list(STATE["commands"])
        STATE["commands"].clear()
    return commands


def apply_command(page, cmd: dict) -> None:
    kind = cmd.get("type")
    try:
        if kind == "click":
            page.mouse.click(float(cmd.get("x") or 0), float(cmd.get("y") or 0))
        elif kind == "type":
            page.keyboard.type(str(cmd.get("text") or ""), delay=25)
        elif kind == "key":
            page.keyboard.press(str(cmd.get("key") or "Enter"))
    except PlaywrightError:
        pass


def login_ready(page) -> bool:
    try:
        state = page.evaluate(LOGIN_PROBE_JS)
    except PlaywrightError:
        return False
    return state.get("status") == 200 and state.get("code") in (0, 10001)


def push_screen(page) -> None:
    try:
        shot = page.screenshot(type="jpeg", quality=70, timeout=8000)
    except PlaywrightError:
        return
    data = "data:image/jpeg;base64," + base64.b64encode(shot).decode()
    with LOCK:
        if STATE["state"] == "running":
            STATE["screen"] = data


def finalize(name: str, cookies: list[dict], user_agent: str) -> None:
    cookie = cookie_header(cookies)
    if not cookie:
        fail("没有取到 workbuddy.cn 的 Cookie")
        return
    status = verify(cookie, user_agent)
    if not status or status.get("code") != 0:
        fail(f"Cookie 校验失败: {status}")
        return
    data_field = status.get("data") or {}
    var_name = f"{DEFAULT_PREFIX}{var_suffix(name)}"
    payload = {"name": name, "cookie": cookie, "user_agent": user_agent}
    with LOCK:
        STATE.update(state="done", message="", screen="", result={
            "name": name,
            "var_name": var_name,
            "line": build_line(var_name, payload),
            "checked_in": data_field.get("today_checked_in"),
            "streak": data_field.get("streak_days"),
        })


def worker(name: str, timeout: int) -> None:
    profile_dir = os.path.abspath(os.path.join(PROFILE_ROOT, var_suffix(name)))
    os.makedirs(profile_dir, exist_ok=True)
    add_log(f"浏览器 profile: {profile_dir}")
    add_log("以无头模式打开登录页，画面会实时同步到网页")

    try:
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                profile_dir,
                channel="chrome",
                headless=True,
                locale="zh-CN",
                viewport=VIEWPORT,
                user_agent=BROWSER_UA,
            )
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(CONSOLE_URL, wait_until="domcontentloaded", timeout=60000)

            deadline = time.time() + timeout
            while time.time() < deadline:
                for cmd in take_commands():
                    apply_command(page, cmd)
                if login_ready(page):
                    cookies = context.cookies()
                    user_agent = page.evaluate("navigator.userAgent")
                    context.close()
                    add_log("登录成功，正在校验 Cookie")
                    finalize(name, cookies, user_agent)
                    return
                push_screen(page)
                time.sleep(FRAME_INTERVAL)
            context.close()
    except Exception as exc:
        fail(f"浏览器异常: {type(exc).__name__}: {exc}")
        return
    fail("登录超时，未拿到有效凭据")


class Handler(BaseHTTPRequestHandler):
    server_version = "WorkBuddyPanel/1.0"

    def log_message(self, fmt, *args):
        return

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except ValueError:
            return {}

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            body = PANEL_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/api/status":
            with LOCK:
                payload = {
                    "state": STATE["state"],
                    "message": STATE["message"],
                    "log": list(STATE["log"]),
                    "screen": STATE["screen"],
                    "result": None if STATE["result"] is None else {
                        "name": STATE["result"]["name"],
                        "var_name": STATE["result"]["var_name"],
                        "line": STATE["result"]["line"],
                        "checked_in": STATE["result"].get("checked_in"),
                        "streak": STATE["result"].get("streak"),
                    },
                }
            self.send_json(payload)
            return
        self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        if self.path == "/api/start":
            data = self.read_json()
            name = (data.get("name") or "").strip()
            if not name:
                self.send_json({"error": "缺少账号名"}, 400)
                return
            with LOCK:
                if STATE["state"] == "running":
                    self.send_json({"error": "已有登录进行中"}, 409)
                    return
                STATE.update(state="running", message="", log=[], result=None, screen="", commands=[])
            threading.Thread(target=worker, args=(name, DEFAULT_TIMEOUT), daemon=True).start()
            self.send_json({"ok": True})
            return

        if self.path == "/api/click":
            data = self.read_json()
            with LOCK:
                STATE["commands"].append({"type": "click", "x": data.get("x"), "y": data.get("y")})
            self.send_json({"ok": True})
            return

        if self.path == "/api/type":
            data = self.read_json()
            with LOCK:
                STATE["commands"].append({"type": "type", "text": data.get("text") or ""})
            self.send_json({"ok": True})
            return

        if self.path == "/api/key":
            data = self.read_json()
            with LOCK:
                STATE["commands"].append({"type": "key", "key": data.get("key") or "Enter"})
            self.send_json({"ok": True})
            return

        if self.path == "/api/save":
            data = self.read_json()
            line = (data.get("line") or "").strip()
            if not line or "=" not in line:
                self.send_json({"error": "内容为空"}, 400)
                return
            var_name = line.split("=", 1)[0].strip()
            path = os.path.abspath(DEFAULT_OUTPUT)
            try:
                append_line(path, line, var_name)
            except OSError as exc:
                self.send_json({"error": f"写入失败: {exc}"}, 500)
                return
            self.send_json({"ok": True, "path": path})
            return

        self.send_json({"error": "not found"}, 404)


def main():
    parser = argparse.ArgumentParser(description="本地网页面板：内嵌登录页并输出 WorkBuddy 凭据")
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"面板已启动: {url}")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
