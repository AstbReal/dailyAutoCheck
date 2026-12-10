# encoding=utf8
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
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
<title>WorkBuddy 凭据</title>
<style>
  :root {
    --bg: oklch(15.5% 0.008 255);
    --panel: oklch(18.8% 0.010 255);
    --line: oklch(31% 0.012 255);
    --ink: oklch(93% 0.008 255);
    --dim: oklch(63% 0.012 255);
    --accent: oklch(74% 0.135 62);
    --accent-ink: oklch(20% 0.03 62);
    --ok: oklch(75% 0.13 155);
    --bad: oklch(64% 0.19 25);
    --mono: ui-monospace, "SF Mono", "Cascadia Mono", "JetBrains Mono", Consolas, monospace;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: var(--bg); color: var(--ink);
    font: 14px/1.65 "Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
    background-image:
      linear-gradient(to right, oklch(23% 0.01 255 / .55) 1px, transparent 1px),
      linear-gradient(to bottom, oklch(23% 0.01 255 / .35) 1px, transparent 1px);
    background-size: 72px 72px, 72px 72px;
    background-position: center top;
  }
  .shell { max-width: 880px; margin: 0 auto; padding: 44px 24px 96px; }

  header { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 34px; }
  .brand { font-family: var(--mono); font-size: 12px; letter-spacing: .22em; color: var(--dim); text-transform: uppercase; }
  .brand b { color: var(--ink); font-weight: 700; }
  .brand span { color: var(--accent); }
  .status { display: flex; align-items: center; gap: 8px; font-family: var(--mono); font-size: 11.5px;
            letter-spacing: .08em; color: var(--dim); border: 1px solid var(--line);
            padding: 5px 10px; background: var(--panel); }
  .dot { width: 6px; height: 6px; background: var(--dim); }
  .dot.running { background: var(--accent); animation: blink 1.1s steps(2, jump-none) infinite; }
  .dot.done { background: var(--ok); }
  .dot.error { background: var(--bad); }
  @keyframes blink { 50% { opacity: .18; } }

  .block { border-top: 1px solid var(--line); padding: 22px 0 4px; }
  .block-head { display: flex; align-items: baseline; gap: 12px; margin-bottom: 16px; }
  .num { font-family: var(--mono); font-size: 11px; color: var(--accent); letter-spacing: .12em; }
  h2 { font-size: 13px; font-weight: 600; letter-spacing: .16em; text-transform: uppercase;
       font-family: var(--mono); color: var(--dim); margin: 0; }

  .fields { display: flex; flex-wrap: wrap; gap: 14px; align-items: flex-end; }
  label { display: flex; flex-direction: column; gap: 7px; flex: 1 1 220px;
          font-family: var(--mono); font-size: 11px; letter-spacing: .1em; color: var(--dim); }
  input[type=text] {
    width: 100%; background: transparent; color: var(--ink); border: 0;
    border-bottom: 1px solid var(--line); padding: 8px 2px; font: 15px/1.4 inherit;
    font-family: "Segoe UI", "PingFang SC", sans-serif; outline: none;
    transition: border-color .18s ease;
  }
  input[type=text]:focus { border-bottom-color: var(--accent); }
  input::placeholder { color: oklch(48% 0.01 255); }

  .actions { display: flex; gap: 10px; flex: 0 0 auto; }
  button {
    font-family: var(--mono); font-size: 12px; letter-spacing: .1em; text-transform: uppercase;
    background: var(--accent); color: var(--accent-ink); border: 1px solid var(--accent);
    padding: 10px 18px; cursor: pointer; transition: transform .12s ease, filter .18s ease;
  }
  button:hover { filter: brightness(1.08); }
  button:active { transform: translateY(1px); }
  button:disabled { opacity: .38; cursor: not-allowed; }
  button.ghost { background: transparent; color: var(--dim); border-color: var(--line); }
  button.ghost:hover { color: var(--ink); border-color: var(--dim); }

  .combo { position: relative; display: flex; align-items: center; }
  .combo input { padding-right: 26px; }
  .chev { background: transparent; border: 0; border-left: 1px solid var(--line);
          color: var(--dim); padding: 0 0 0 10px; height: 30px; font-size: 10px;
          cursor: pointer; flex: 0 0 auto; margin-left: -26px; }
  .chev:hover { color: var(--accent); }
  .menu { position: absolute; top: calc(100% + 6px); left: 0; right: 0; z-index: 20;
          list-style: none; margin: 0; padding: 4px; background: var(--panel);
          border: 1px solid var(--line); display: none; }
  .menu.open { display: block; }
  .menu li { padding: 8px 10px; font-family: "Segoe UI", "PingFang SC", sans-serif;
             font-size: 14px; color: var(--ink); cursor: pointer; }
  .menu li:hover { background: oklch(24% 0.012 255); color: var(--accent); }

  .idle { border-left: 2px solid var(--accent); padding: 4px 0 4px 18px; margin-bottom: 8px; }
  .idle-title { font-family: var(--mono); font-size: 12px; letter-spacing: .18em;
                text-transform: uppercase; color: var(--accent); margin: 0 0 10px; }
  .idle ol { margin: 0; padding-left: 18px; color: var(--dim); font-size: 13px; }
  .idle li { margin: 4px 0; }

  .modes { display: none; gap: 10px; margin-bottom: 18px; }
  .mode { flex: 1 1 0; padding: 12px 18px; }

  .stage { display: none; border: 1px solid var(--line); background: var(--panel); padding: 20px; gap: 22px; }
  #qrCard { grid-template-columns: 208px 1fr; align-items: center; }
  #qrCard #qr { width: 208px; height: 208px; background: #fff; padding: 8px; display: none; }
  .stage-side { display: flex; flex-direction: column; gap: 14px; align-items: flex-start; }
  .stage-side p { margin: 0; color: var(--dim); font-size: 13px; }
  #phoneCard { flex-direction: column; gap: 18px; align-items: stretch; }
  #phoneCard label { flex: 0 0 auto; }
  #phoneCard .row { display: flex; gap: 12px; align-items: flex-end; flex-wrap: wrap; }
  #phoneCard .row label { flex: 1 1 160px; }
  #phoneCard .row button { align-self: flex-end; }
  #phoneCard .row button { flex: 0 0 auto; }

  pre#log {
    margin: 0; padding: 14px 16px; background: oklch(13% 0.008 255); border: 1px solid var(--line);
    height: 108px; overflow: auto; color: var(--dim); font-family: var(--mono);
    font-size: 11.5px; line-height: 1.7; white-space: pre-wrap;
  }
  #logBlock { display: none; }

  .result { display: none; }
  .result.show { display: block; }
  #meta { font-family: var(--mono); font-size: 11.5px; color: var(--accent);
          letter-spacing: .06em; margin-bottom: 10px; word-break: break-all; }
  textarea {
    width: 100%; height: 118px; resize: vertical; background: oklch(13% 0.008 255);
    color: var(--ink); border: 1px solid var(--line); padding: 14px;
    font: 12.5px/1.65 var(--mono); outline: none;
  }
  textarea:focus { border-color: var(--accent); }
  .result .row { display: flex; gap: 10px; align-items: center; margin-top: 12px; flex-wrap: wrap; }
  .warn { color: oklch(72% 0.08 62); font-size: 12px; margin: 14px 0 0; }

  @media (max-width: 640px) {
    .shell { padding: 30px 16px 70px; }
    #qrCard { grid-template-columns: 1fr; justify-items: center; }
    .actions { width: 100%; }
    .actions button { flex: 1; }
  }
</style>
</head>
<body>
<div class="shell">
  <header>
    <div class="brand">WorkBuddy<span>/</span><b>Credential</b></div>
    <div class="status"><span id="dot" class="dot"></span><span id="stateText">未开始</span></div>
  </header>

  <section class="block">
    <div class="block-head"><span class="num">01</span><h2>账号</h2></div>
    <div class="fields">
      <label>账号名
        <input id="name" type="text" placeholder="Jiay" autocomplete="off">
      </label>
      <label>通知渠道
        <div class="combo">
          <input id="notice" type="text" value="思木云枢" autocomplete="off" spellcheck="false">
          <button class="chev" type="button" onclick="toggleMenu(event)">▾</button>
          <ul id="noticeMenu" class="menu">
            <li onclick="pickNotice('思木云枢')">思木云枢</li>
            <li onclick="pickNotice('企业微信')">企业微信</li>
          </ul>
        </div>
      </label>
      <div class="actions">
        <button id="start" onclick="start()">开始登录</button>
        <button class="ghost" onclick="reset()">重置</button>
      </div>
    </div>
  </section>

  <section class="block">
    <div class="block-head"><span class="num">02</span><h2>登录</h2></div>
    <div class="idle" id="idleHint">
      <p class="idle-title">等待开始</p>
      <ol>
        <li>填入账号名，通知渠道可下拉选择或直接输入</li>
        <li>点「开始登录」，再选微信扫码或手机号</li>
        <li>登录成功后凭据出现在下方，复制粘到 Secrets</li>
      </ol>
    </div>

    <div class="modes" id="chooser">
      <button id="modeQr" class="mode" onclick="pickMode('qr')">微信扫码</button>
      <button id="modePhone" class="mode ghost" onclick="pickMode('phone')">手机号</button>
    </div>

    <div class="stage" id="qrCard">
      <img id="qr" alt="微信登录二维码">
      <div class="stage-side">
        <p id="qrTip">二维码加载中…</p>
        <button class="ghost" onclick="reloadQr()">刷新二维码</button>
      </div>
    </div>

    <div class="stage" id="phoneCard">
      <label>手机号<input id="phone" type="text" placeholder="13800000000" autocomplete="off"></label>
      <div class="row">
        <label>验证码<input id="code" type="text" placeholder="6 位数字" autocomplete="off"></label>
        <button id="codeBtn" class="ghost" onclick="getCode()">获取验证码</button>
        <button onclick="loginPhone()">登录</button>
      </div>
      <p class="warn" id="phoneMsg">出现滑块验证时，面板无法代答，需要改用扫码。</p>
    </div>
  </section>

  <section class="block" id="logBlock">
    <div class="block-head"><span class="num">03</span><h2>日志</h2></div>
    <pre id="log"></pre>
  </section>

  <section class="block result" id="result">
    <div class="block-head"><span class="num">04</span><h2>凭据</h2></div>
    <div id="meta"></div>
    <textarea id="line" readonly></textarea>
    <div class="row">
      <button onclick="copyLine()">复制 JSON</button>
      <button class="ghost" onclick="saveLine()">保存到文件</button>
      <span id="saveMsg" style="font-family:var(--mono);font-size:11.5px;color:var(--dim);"></span>
    </div>
    <p class="warn">凭据等同账号登录态，不要截图外传；cookie 与 user_agent 必须成对使用。</p>
  </section>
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

function toggleMenu(ev) {
  ev.stopPropagation();
  $('noticeMenu').classList.toggle('open');
}

function pickNotice(name) {
  $('notice').value = name;
  $('noticeMenu').classList.remove('open');
}

document.addEventListener('click', (ev) => {
  if (!ev.target.closest('.combo')) $('noticeMenu').classList.remove('open');
});
$('notice').addEventListener('focus', () => $('noticeMenu').classList.add('open'));

const saved = JSON.parse(localStorage.getItem('wb-panel') || '{}');
if (saved.name) $('name').value = saved.name;
if (saved.notice) $('notice').value = saved.notice;

async function start() {
  const name = $('name').value.trim();
  if (!name) { $('name').focus(); return; }
  localStorage.setItem('wb-panel', JSON.stringify({name, notice: $('notice').value.trim()}));
  $('start').disabled = true;
  $('result').classList.remove('show');
  lastQr = '';
  const r = await post('/api/start', {name, notice: $('notice').value.trim()});
  if (!r.ok) {
    const err = await r.json();
    setState('error', err.error || '启动失败');
    $('start').disabled = false;
    return;
  }
  setState('running', '请选择登录方式');
  poll();
}

function pickMode(mode) { post('/api/mode', {mode}); }
function reloadQr() { post('/api/reload_qr', {}); }

let codeTimer = null, codeLeft = 0;

function startCooldown(seconds) {
  const btn = $('codeBtn');
  codeLeft = seconds;
  btn.disabled = true;
  btn.textContent = '重新获取 ' + codeLeft + 's';
  clearInterval(codeTimer);
  codeTimer = setInterval(() => {
    codeLeft -= 1;
    if (codeLeft <= 0) {
      clearInterval(codeTimer);
      codeLeft = 0;
      btn.disabled = false;
      btn.textContent = '获取验证码';
    } else {
      btn.textContent = '重新获取 ' + codeLeft + 's';
    }
  }, 1000);
}

function getCode() {
  if (codeLeft > 0) return;
  const phone = $('phone').value.trim();
  if (!/^1\\d{10}$/.test(phone)) {
    $('phoneMsg').textContent = '手机号格式不对，需要 11 位';
    $('phone').focus();
    return;
  }
  $('phoneMsg').textContent = '';
  post('/api/phone_code', {phone});
  startCooldown(60);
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
  $('logBlock').style.display = (s.state === 'idle') ? 'none' : 'block';

  $('chooser').style.display = s.state === 'running' ? 'flex' : 'none';
  $('idleHint').style.display = s.state === 'running' ? 'none' : 'block';
  $('modeQr').className = s.mode === 'qr' ? 'mode' : 'mode ghost';
  $('modePhone').className = s.mode === 'phone' ? 'mode' : 'mode ghost';
  $('qrCard').style.display = s.mode === 'qr' ? 'grid' : 'none';
  $('phoneCard').style.display = s.mode === 'phone' ? 'flex' : 'none';

  if (s.qr && s.qr !== lastQr) {
    lastQr = s.qr;
    $('qr').src = s.qr;
    $('qr').style.display = 'block';
    $('qrTip').textContent = '用微信扫描二维码，或切到手机号登录';
  } else if (!s.qr) {
    $('qr').style.display = 'none';
    $('qrTip').textContent = s.mode === 'qr' ? '二维码加载中…' : '未选择登录方式';
  }

  if (s.state === 'running') {
    setState('running', s.mode ? (s.mode === 'qr' ? '等待扫码' : '等待验证码') : '请选择登录方式');
    timer = setTimeout(poll, 1000);
  } else if (s.state === 'done') {
    setState('done', '已获取凭据');
    $('start').disabled = false;
    if (s.result) {
      $('line').value = s.result.json;
      window.__varName = s.result.var_name;
      $('meta').textContent = '变量名 ' + s.result.var_name +
        ' · 今日已签到=' + s.result.checked_in + ' · 连续 ' + s.result.streak + ' 天';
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
  $('saveMsg').textContent = data.ok ? '已写入 workbuddy_web_users.txt' : (data.error || '保存失败');
}

function reset() {
  post('/api/reset', {}).then(async (r) => {
    const data = await r.json();
    if (data.ok) {
      const parts = [];
      if (data.deleted) parts.push('凭据文件');
      if (data.profile) parts.push('浏览器 profile');
      setState('', parts.length ? '已重置，删除 ' + parts.join(' + ') : '已重置');
    }
  });
  clearInterval(codeTimer);
  codeLeft = 0;
  $('codeBtn').disabled = false;
  $('codeBtn').textContent = '获取验证码';
  clearTimeout(timer);
  lastQr = '';
  $('qr').style.display = 'none';
  $('qrTip').textContent = '未选择登录方式';
  $('chooser').style.display = 'none';
  $('idleHint').style.display = 'block';
  $('qrCard').style.display = 'none';
  $('phoneCard').style.display = 'none';
  $('log').textContent = '';
  $('logBlock').style.display = 'none';
  $('result').classList.remove('show');
  $('start').disabled = false;
  $('saveMsg').textContent = '';
  setState('', '未开始');
}

$('name').addEventListener('keydown', (e) => { if (e.key === 'Enter') start(); });
poll();
</script>
</body>
</html>
"""

STATE = {
    "state": "idle",
    "name": "",
    "message": "",
    "log": [],
    "result": None,
    "qr": "",
    "mode": "",
    "commands": [],
    "run_id": 0,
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


def remove_path(path: str, attempts: int = 12, delay: float = 0.4) -> bool:
    if not path:
        return True
    for _ in range(attempts):
        if not os.path.exists(path):
            return True
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        else:
            try:
                os.remove(path)
            except OSError:
                pass
        if not os.path.exists(path):
            return True
        time.sleep(delay)
    return not os.path.exists(path)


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


def worker(name: str, notice: str, timeout: int, run_id: int) -> None:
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
                with LOCK:
                    if STATE["run_id"] != run_id or STATE["state"] != "running":
                        context.close()
                        return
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
        with LOCK:
            cancelled = STATE["run_id"] != run_id
        if not cancelled:
            fail(f"浏览器异常: {type(exc).__name__}: {exc}")
        return
    with LOCK:
        cancelled = STATE["run_id"] != run_id or STATE["state"] != "running"
    if not cancelled:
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
                STATE.update(state="running", name=name, message="", log=[], result=None,
                             qr="", mode="", commands=[])
                run_id = STATE["run_id"] + 1
                STATE["run_id"] = run_id
            threading.Thread(target=worker, args=(name, data.get("notice") or "", DEFAULT_TIMEOUT, run_id), daemon=True).start()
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

        if self.path == "/api/reset":
            with LOCK:
                name = STATE.get("name") or ""
                STATE.update(state="idle", message="", log=[], result=None, qr="", mode="",
                             commands=[], run_id=STATE["run_id"] + 1)
            time.sleep(0.6)
            file_path = os.path.abspath(DEFAULT_OUTPUT)
            deleted_file = remove_path(file_path)
            profile_dir = ""
            if name:
                profile_dir = os.path.abspath(os.path.join(PROFILE_ROOT, var_suffix(name)))
            deleted_profile = remove_path(profile_dir) if profile_dir else True
            self.send_json({
                "ok": True,
                "deleted": deleted_file,
                "profile": deleted_profile,
                "file_path": file_path,
                "profile_path": profile_dir,
            })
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
