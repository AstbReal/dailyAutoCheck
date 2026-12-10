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

from .web_login import (
    DEFAULT_PREFIX,
    build_line,
    var_suffix,
    CONSOLE_URL,
    DEFAULT_OUTPUT,
    LOGIN_PROBE_JS,
    PROFILE_ROOT,
    append_line,
    cookie_header,
    verify,
)

VIEWPORT = {"width": 1180, "height": 820}
POLL_INTERVAL = 0.8
QR_INTERVAL = 2.5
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
  .wrap { max-width: 900px; margin:0 auto; padding:32px 20px 80px; }
  h1 { font-size:20px; margin:0 0 6px; }
  h2 { font-size:15px; margin:0 0 14px; color:var(--muted); font-weight:600; }
  p.sub { color:var(--muted); margin:0 0 20px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px; margin-bottom:16px; }
  .row { display:flex; gap:10px; flex-wrap:wrap; align-items:center; }
  input[type=text] { flex:1 1 200px; background:#0c0e12; color:var(--text);
    border:1px solid var(--line); border-radius:8px; padding:9px 12px; font:inherit; }
  button { border:0; border-radius:8px; padding:9px 14px; font:inherit; cursor:pointer;
    background:var(--accent); color:#fff; }
  button.ghost { background:transparent; border:1px solid var(--line); color:var(--text); }
  button:disabled { opacity:.45; cursor:not-allowed; }
  .grid { display:grid; grid-template-columns: 1fr 1fr; gap:16px; }
  @media (max-width: 720px) { .grid { grid-template-columns: 1fr; } }
  .qr { display:flex; justify-content:center; min-height:212px; align-items:center; }
  .qr img { width:212px; height:212px; background:#fff; padding:8px; border-radius:10px; }
  .status { display:flex; gap:10px; align-items:center; color:var(--muted); margin-top:12px; }
  .dot { width:9px; height:9px; border-radius:50%; background:var(--muted); }
  .dot.running { background:var(--warn); animation:pulse 1.2s infinite; }
  .dot.done { background:var(--ok); }
  .dot.error { background:#e5484d; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.3} }
  .log { margin:14px 0 0; padding:12px; background:#0c0e12; border:1px solid var(--line);
         border-radius:8px; height:96px; overflow:auto; color:var(--muted); font-size:12px; }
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
  <p class="sub">后台无头浏览器登录，扫码或手机号都行，不弹窗口；登录成功直接给出可粘贴到 Secrets 的 JSON。</p>

  <div class="card">
    <div class="row">
      <input id="name" type="text" placeholder="账号名，例如 Jiay">
      <input id="notice" type="text" list="noticeOptions" value="思木云枢" placeholder="通知渠道，如 思木云枢">
      <datalist id="noticeOptions">
        <option value="思木云枢"></option>
        <option value="企业微信"></option>
      </datalist>
      <button id="start" onclick="start()">开始登录</button>
      <button class="ghost" onclick="reset()">重置</button>
    </div>
    <div class="status"><span id="dot" class="dot"></span><span id="stateText">未开始</span></div>
    <pre class="log" id="log"></pre>
  </div>

  <div class="card" id="chooser" style="display:none">
    <h2>登录方式</h2>
    <div class="row">
      <button onclick="pickMode('qr')">微信扫码</button>
      <button class="ghost" onclick="pickMode('phone')">手机号登录</button>
    </div>
    <div class="meta">点按钮后才会去加载对应的登录方式，没选之前后台不渲染任何登录页。</div>
  </div>

  <div class="grid">
    <div class="card" id="qrCard" style="display:none">
      <h2>微信扫码</h2>
      <div class="qr"><img id="qr" alt="" style="display:none"><span id="qrTip" class="meta">未开始</span></div>
      <div class="row" style="margin-top:12px"><button class="ghost" onclick="reloadQr()">刷新二维码</button></div>
    </div>

    <div class="card" id="phoneCard" style="display:none">
      <h2>手机号登录</h2>
      <div class="row"><input id="phone" type="text" placeholder="手机号"></div>
      <div class="row" style="margin-top:10px">
        <button class="ghost" onclick="getCode()">获取验证码</button>
        <input id="code" type="text" placeholder="验证码">
      </div>
      <div class="row" style="margin-top:10px"><button onclick="loginPhone()">登录</button></div>
      <div class="meta">会先切到登录页的手机号模式；如果出现滑块验证，页面上会提示，需要改用镜像模式。</div>
    </div>
  </div>

  <div class="card result" id="result">
    <div class="row">
      <button onclick="copyLine()">复制 JSON</button>
      <button class="ghost" onclick="saveLine()">保存到文件</button>
      <span class="meta" id="saveMsg"></span>
    </div>
    <div class="meta" id="meta"></div>
    <textarea id="line" readonly></textarea>
    <div class="hint">框里就是 Secrets 的值，直接粘；凭据等同登录态，别截图外传。</div>
  </div>
</div>

<script>
const $ = (id) => document.getElementById(id);
let timer = null, lastQr = '';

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
  lastQr = '';
  const notice = $('notice').value.trim();
  const r = await post('/api/start', {name, notice});
  if (!r.ok) {
    const err = await r.json();
    setState('error', err.error || '启动失败');
    $('start').disabled = false;
    return;
  }
  setState('running', '正在打开登录页…');
  poll();
}

function pickMode(mode) { post('/api/mode', {mode}); }

function reloadQr() { post('/api/reload_qr', {}); }

function getCode() {
  const phone = $('phone').value.trim();
  if (!phone) { $('phone').focus(); return; }
  post('/api/phone_code', {phone});
}

function loginPhone() {
  const code = $('code').value.trim();
  if (!code) { $('code').focus(); return; }
  post('/api/phone_login', {code});
}

async function poll() {
  clearTimeout(timer);
  const r = await fetch('/api/status');
  const s = await r.json();

  $('log').textContent = (s.log || []).join('\\n');
  $('log').scrollTop = $('log').scrollHeight;

  $('chooser').style.display = s.state === 'running' ? 'block' : 'none';
  $('qrCard').style.display = s.mode === 'qr' ? 'block' : 'none';
  $('phoneCard').style.display = s.mode === 'phone' ? 'block' : 'none';

  if (s.qr && s.qr !== lastQr) {
    lastQr = s.qr;
    $('qr').src = s.qr;
    $('qr').style.display = 'block';
    $('qrTip').style.display = 'none';
  } else if (!s.qr) {
    $('qr').style.display = 'none';
    $('qrTip').style.display = 'block';
    $('qrTip').textContent = s.state === 'running' ? '二维码加载中…' : '未开始';
  }

  if (s.state === 'running') {
    setState('running', s.mode ? (s.mode === 'qr' ? '请用微信扫码' : '请输入手机号登录') : '请选择登录方式');
    timer = setTimeout(poll, 1000);
  } else if (s.state === 'done') {
    setState('done', '已获取凭据');
    $('start').disabled = false;
    if (s.result) {
      $('line').value = s.result.json;
      window.__varName = s.result.var_name;
      $('meta').textContent = '变量名 ' + s.result.var_name + '（今日已签到=' +
        s.result.checked_in + '，连续 ' + s.result.streak + ' 天）';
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
  const r = await post('/api/save', {line: $('line').value, var_name: window.__varName || ''});
  const data = await r.json();
  $('saveMsg').textContent = data.ok ? '已写入 ' + data.path : (data.error || '保存失败');
}

function reset() {
  clearTimeout(timer);
  lastQr = '';
  $('qr').style.display = 'none';
  $('qrTip').style.display = 'block';
  $('qrTip').textContent = '未开始';
  $('chooser').style.display = 'none';
  $('qrCard').style.display = 'none';
  $('phoneCard').style.display = 'none';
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
    "qr": "",
    "mode": "",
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
        STATE.update(state="error", message=message, qr="")


def take_commands() -> list[dict]:
    with LOCK:
        commands = list(STATE["commands"])
        STATE["commands"].clear()
    return commands


def login_ready(page) -> bool:
    try:
        state = page.evaluate(LOGIN_PROBE_JS)
    except PlaywrightError:
        return False
    return state.get("status") == 200 and state.get("code") in (0, 10001)


def push_qr(page) -> None:
    try:
        shot = page.locator(".wb-login-v3-qrcode").first.screenshot(timeout=5000)
    except Exception:
        return
    if not shot or len(shot) < 4000:
        return
    data = "data:image/png;base64," + base64.b64encode(shot).decode()
    with LOCK:
        if STATE["state"] == "running":
            STATE["qr"] = data


def apply_command(page, cmd: dict) -> None:
    if page is None:
        return
    kind = cmd.get("type")
    try:
        if kind == "phone_code":
            page.fill("input[placeholder='请输入手机号']", str(cmd.get("phone") or ""))
            page.click("button:has-text('获取验证码')")
            add_log("已提交手机号，等待验证码")
        elif kind == "phone_login":
            page.fill("input[placeholder='请输入验证码']", str(cmd.get("code") or ""))
            box = page.locator("input[type=checkbox]").first
            try:
                if not box.is_checked():
                    box.check(force=True)
            except Exception:
                pass
            page.click("button:has-text('登录')")
            add_log("已提交验证码")
        elif kind == "reload_qr":
            page.reload(wait_until="domcontentloaded")
            with LOCK:
                STATE["qr"] = ""
    except PlaywrightError as exc:
        add_log(f"操作失败: {str(exc)[:120]}")


def finalize(name: str, notice: str, cookies: list[dict], user_agent: str) -> None:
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
    notice = (notice or "").strip()
    if notice:
        try:
            payload["notice"] = json.loads(notice) if notice.startswith("{") else notice
        except ValueError:
            payload["notice"] = notice
    with LOCK:
        STATE.update(state="done", message="", qr="", result={
            "name": name,
            "var_name": var_name,
            "json": json.dumps(payload, ensure_ascii=False),
            "line": build_line(var_name, payload),
            "checked_in": data_field.get("today_checked_in"),
            "streak": data_field.get("streak_days"),
        })


def worker(name: str, notice: str, timeout: int) -> None:
    profile_dir = os.path.abspath(os.path.join(PROFILE_ROOT, var_suffix(name)))
    os.makedirs(profile_dir, exist_ok=True)
    add_log(f"浏览器 profile: {profile_dir}")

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
            page = None
            mode = ""
            deadline = time.time() + timeout
            last_qr = 0.0
            while time.time() < deadline:
                for cmd in take_commands():
                    if cmd.get("type") == "mode":
                        new_mode = cmd.get("mode")
                        if new_mode not in ("qr", "phone"):
                            continue
                        try:
                            if page is None:
                                page = context.new_page()
                            page.goto(CONSOLE_URL, wait_until="domcontentloaded", timeout=60000)
                            if new_mode == "phone":
                                page.click(".wb-login-v3-methods__item.is-phone", timeout=20000)
                            mode = new_mode
                            with LOCK:
                                STATE.update(mode=mode, qr="")
                            add_log("微信扫码登录" if mode == "qr" else "手机号登录")
                        except PlaywrightError as exc:
                            add_log(f"切换登录方式失败: {str(exc)[:120]}")
                        continue
                    apply_command(page, cmd)

                if page is not None and login_ready(page):
                    cookies = context.cookies()
                    user_agent = page.evaluate("navigator.userAgent")
                    context.close()
                    add_log("登录成功，正在校验 Cookie")
                    finalize(name, notice, cookies, user_agent)
                    return
                if mode == "qr" and page is not None and time.time() - last_qr > QR_INTERVAL:
                    last_qr = time.time()
                    push_qr(page)
                time.sleep(POLL_INTERVAL)
            context.close()
    except Exception as exc:
        fail(f"浏览器异常: {type(exc).__name__}: {exc}")
        return
    fail("登录超时，未拿到有效凭据")


class Handler(BaseHTTPRequestHandler):
    server_version = "WorkBuddyPanel/2.0"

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
                    "qr": STATE["qr"],
                    "mode": STATE["mode"],
                    "result": None if STATE["result"] is None else {
                        "name": STATE["result"]["name"],
                        "var_name": STATE["result"]["var_name"],
                        "json": STATE["result"]["json"],
                        "line": STATE["result"]["line"],
                        "checked_in": STATE["result"].get("checked_in"),
                        "streak": STATE["result"].get("streak"),
                    },
                }
            self.send_json(payload)
            return
        self.send_json({"error": "not found"}, 404)

    def queue(self, cmd: dict) -> None:
        with LOCK:
            STATE["commands"].append(cmd)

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
                STATE.update(state="running", message="", log=[], result=None, qr="", mode="", commands=[])
            threading.Thread(target=worker, args=(name, data.get("notice") or "", DEFAULT_TIMEOUT), daemon=True).start()
            self.send_json({"ok": True})
            return

        if self.path == "/api/phone_code":
            data = self.read_json()
            if not (data.get("phone") or "").strip():
                self.send_json({"error": "缺少手机号"}, 400)
                return
            self.queue({"type": "phone_code", "phone": data.get("phone")})
            self.send_json({"ok": True})
            return

        if self.path == "/api/phone_login":
            data = self.read_json()
            if not (data.get("code") or "").strip():
                self.send_json({"error": "缺少验证码"}, 400)
                return
            self.queue({"type": "phone_login", "code": data.get("code")})
            self.send_json({"ok": True})
            return

        if self.path == "/api/mode":
            data = self.read_json()
            mode = (data.get("mode") or "").strip()
            if mode not in ("qr", "phone"):
                self.send_json({"error": "不支持的登录方式"}, 400)
                return
            self.queue({"type": "mode", "mode": mode})
            self.send_json({"ok": True})
            return

        if self.path == "/api/reload_qr":
            self.queue({"type": "reload_qr"})
            self.send_json({"ok": True})
            return

        if self.path == "/api/save":
            data = self.read_json()
            line = (data.get("line") or "").strip()
            if not line or "=" not in line:
                self.send_json({"error": "内容为空"}, 400)
                return
            var_name = (data.get("var_name") or "").strip()
            if not var_name and line.startswith("{"):
                var_name = "WORKBUDDY_USER_WEB"
            if "=" not in line:
                line = f"{var_name}={line}"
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
    parser = argparse.ArgumentParser(description="本地网页面板：扫码/手机号登录 WorkBuddy 并输出凭据")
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
