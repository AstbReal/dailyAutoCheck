# encoding=utf8
from __future__ import annotations

import argparse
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
    CONSOLE_URL,
    DEFAULT_OUTPUT,
    DEFAULT_PREFIX,
    LOGIN_PROBE_JS,
    PROFILE_ROOT,
    append_line,
    build_line,
    cookie_header,
    var_suffix,
    verify,
)

DEFAULT_TIMEOUT = 600
POLL_INTERVAL = 1.0

PANEL_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WorkBuddy 凭据工作台</title>
<style>
  :root {
    --paper: oklch(96.6% 0.012 85);
    --paper-deep: oklch(94.6% 0.014 85);
    --surface: oklch(99.4% 0.004 85);
    --ink: oklch(24% 0.012 70);
    --ink-soft: oklch(38% 0.012 70);
    --muted: oklch(54% 0.014 75);
    --line: oklch(89% 0.012 82);
    --line-strong: oklch(82% 0.016 82);
    --accent: oklch(56% 0.185 38);
    --accent-deep: oklch(49% 0.17 38);
    --accent-wash: oklch(95% 0.028 45);
    --ok: oklch(55% 0.13 150);
    --bad: oklch(52% 0.19 28);
    --serif: "Songti SC", "Noto Serif SC", "Source Han Serif SC", STSong, Georgia, serif;
    --sans: "Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
    --mono: ui-monospace, "Cascadia Mono", "SF Mono", Consolas, monospace;
    --shadow: 0 1px 2px oklch(24% 0.02 70 / .05), 0 12px 32px oklch(24% 0.02 70 / .07);
  }
  * { box-sizing: border-box; }
  html { -webkit-text-size-adjust: 100%; }
  body {
    margin: 0; color: var(--ink); font: 14px/1.6 var(--sans);
    background:
      radial-gradient(1200px 420px at 82% -8%, oklch(92% 0.045 55 / .55), transparent 70%),
      radial-gradient(900px 480px at 0% 0%, oklch(94% 0.02 150 / .35), transparent 65%),
      var(--paper);
    min-height: 100vh;
  }
  .shell { max-width: 1060px; margin: 0 auto; padding: 52px 28px 96px; }

  .masthead { display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; margin-bottom: 34px; flex-wrap: wrap; }
  .kicker { font-family: var(--mono); font-size: 11px; letter-spacing: .2em; text-transform: uppercase; color: var(--accent); margin: 0 0 10px; }
  h1 { font-family: var(--serif); font-weight: 700; font-size: clamp(32px, 4vw, 44px); line-height: 1.1; letter-spacing: .01em; margin: 0 0 10px; }
  .lead { margin: 0; color: var(--muted); font-size: 14.5px; max-width: 560px; }
  .status {
    display: inline-flex; align-items: center; gap: 9px; height: 34px; padding: 0 14px;
    border: 1px solid var(--line); border-radius: 999px; background: var(--surface);
    font-family: var(--mono); font-size: 11.5px; letter-spacing: .04em; color: var(--ink-soft);
    box-shadow: 0 1px 0 oklch(100% 0 0 / .8) inset;
    white-space: nowrap;
  }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: oklch(76% 0.01 80); }
  .dot.running { background: var(--accent); animation: pulse 1.4s ease-in-out infinite; }
  .dot.done { background: var(--ok); }
  .dot.error { background: var(--bad); }
  @keyframes pulse { 0%,100% { box-shadow: 0 0 0 0 oklch(56% 0.185 38 / .35); } 50% { box-shadow: 0 0 0 5px oklch(56% 0.185 38 / 0); } }

  .grid { display: grid; grid-template-columns: minmax(0, 1.22fr) minmax(0, .95fr); gap: 24px; align-items: start; }

  .panel {
    background: var(--surface); border: 1px solid var(--line); border-radius: 18px;
    padding: 26px 28px 24px; box-shadow: var(--shadow);
  }
  .panel + .panel { margin-top: 24px; }
  .panel-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 20px; }
  h2 { font-size: 13px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; color: var(--ink-soft); margin: 0; font-family: var(--mono); }
  .tag { font-family: var(--mono); font-size: 10.5px; letter-spacing: .08em; color: var(--muted); border: 1px solid var(--line); border-radius: 999px; padding: 3px 9px; }

  .field { display: flex; flex-direction: column; gap: 8px; margin-bottom: 16px; }
  .field > span { font-size: 12.5px; font-weight: 600; color: var(--ink-soft); letter-spacing: .02em; }
  input[type=text] {
    width: 100%; height: 44px; padding: 0 13px; font: 15px/1 var(--sans); color: var(--ink);
    background: oklch(99.8% 0.002 85); border: 1px solid var(--line-strong); border-radius: 11px;
    outline: none; transition: border-color .16s ease, box-shadow .16s ease;
  }
  input[type=text]::placeholder { color: oklch(68% 0.012 80); }
  input[type=text]:hover { border-color: oklch(74% 0.014 80); }
  input[type=text]:focus { border-color: var(--accent); box-shadow: 0 0 0 3px oklch(56% 0.185 38 / .16); }

  .combo { position: relative; }
  .combo input { padding-right: 46px; }
  .chev {
    position: absolute; right: 5px; top: 5px; width: 34px; height: 34px; display: grid; place-items: center;
    border: 0; border-radius: 8px; background: transparent; color: var(--muted); cursor: pointer;
    transition: background .14s ease, color .14s ease;
  }
  .chev:hover { background: var(--paper-deep); color: var(--ink); }
  .chev svg { width: 14px; height: 14px; transition: transform .16s ease; }
  .combo.open .chev svg { transform: rotate(180deg); }
  .menu {
    position: absolute; z-index: 30; left: 0; right: 0; top: calc(100% + 6px); margin: 0; padding: 6px;
    list-style: none; background: var(--surface); border: 1px solid var(--line); border-radius: 12px;
    box-shadow: 0 10px 30px oklch(24% 0.02 70 / .14), 0 2px 6px oklch(24% 0.02 70 / .06);
    display: none;
  }
  .menu.open { display: block; animation: pop .12s ease-out; }
  @keyframes pop { from { opacity: 0; transform: translateY(-4px); } to { opacity: 1; transform: translateY(0); } }
  .menu li {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 9px 11px; border-radius: 8px; font-size: 14px; cursor: pointer; color: var(--ink);
  }
  .menu li:hover { background: var(--paper); }
  .menu li .check { width: 14px; height: 14px; color: var(--accent); opacity: 0; }
  .menu li.selected { font-weight: 600; }
  .menu li.selected .check { opacity: 1; }

  .actions { display: flex; gap: 10px; margin-top: 22px; }
  .btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 8px; height: 44px; padding: 0 20px;
    font: 600 14px/1 var(--sans); color: #fff; background: var(--accent); border: 1px solid var(--accent);
    border-radius: 11px; cursor: pointer; transition: background .14s ease, transform .1s ease, box-shadow .14s ease;
    box-shadow: 0 1px 0 oklch(100% 0 0 / .18) inset, 0 2px 8px oklch(56% 0.185 38 / .22);
  }
  .btn:hover { background: var(--accent-deep); border-color: var(--accent-deep); }
  .btn:active { transform: translateY(1px); }
  .btn:disabled { opacity: .45; cursor: not-allowed; transform: none; }
  .btn.ghost { color: var(--ink-soft); background: var(--surface); border-color: var(--line-strong); box-shadow: none; }
  .btn.ghost:hover { border-color: var(--ink-soft); color: var(--ink); background: var(--paper); }
  .btn.small { height: 38px; padding: 0 15px; font-size: 13px; border-radius: 9px; }
  .btn:focus-visible, .chev:focus-visible, input:focus-visible, textarea:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }

  .how { margin-top: 26px; padding-top: 20px; border-top: 1px dashed var(--line-strong); }
  .how-title { font-size: 12px; font-weight: 600; letter-spacing: .08em; color: var(--muted); margin: 0 0 12px; text-transform: uppercase; font-family: var(--mono); }
  .how ol { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
  .how li { display: flex; gap: 12px; align-items: flex-start; color: var(--ink-soft); font-size: 13.5px; }
  .how .n {
    flex: 0 0 22px; height: 22px; border-radius: 50%; display: grid; place-items: center;
    border: 1px solid var(--accent); color: var(--accent); font-family: var(--mono); font-size: 11px; font-weight: 700;
    margin-top: 1px;
  }
  .how b { color: var(--ink); font-weight: 600; }

  .side { position: sticky; top: 24px; }
  .empty {
    border: 1.5px dashed var(--line-strong); border-radius: 14px; padding: 34px 22px;
    text-align: center; color: var(--muted); background: oklch(98% 0.006 85);
  }
  .empty svg { width: 26px; height: 26px; color: oklch(74% 0.014 80); margin-bottom: 10px; }
  .empty p { margin: 0; font-size: 13.5px; }
  .empty .sub { margin-top: 4px; font-size: 12px; color: oklch(64% 0.012 80); }

  .result { display: none; }
  .result.show { display: block; }
  .varname {
    display: inline-block; font-family: var(--mono); font-size: 11.5px; letter-spacing: .04em;
    color: var(--accent-deep); background: var(--accent-wash); border-radius: 7px; padding: 5px 10px; margin-bottom: 12px;
  }
  textarea {
    width: 100%; height: 168px; resize: vertical; padding: 13px 14px;
    font: 12.5px/1.65 var(--mono); color: var(--ink); background: oklch(98.2% 0.006 85);
    border: 1px solid var(--line-strong); border-radius: 11px; outline: none;
  }
  textarea:focus { border-color: var(--accent); box-shadow: 0 0 0 3px oklch(56% 0.185 38 / .14); }
  .result-row { display: flex; gap: 10px; align-items: center; margin-top: 12px; flex-wrap: wrap; }
  .save-msg { font-family: var(--mono); font-size: 11.5px; color: var(--muted); }
  .warn { margin: 14px 0 0; font-size: 12px; line-height: 1.6; color: oklch(50% 0.06 55); }

  pre#log {
    margin: 0; padding: 14px 16px; height: 132px; overflow: auto;
    background: oklch(22% 0.01 70); color: oklch(88% 0.012 85); border-radius: 12px;
    font: 11.5px/1.75 var(--mono); white-space: pre-wrap; word-break: break-all;
  }
  pre#log:empty::before { content: "等待开始…"; color: oklch(58% 0.01 80); }

  @media (max-width: 900px) {
    .shell { padding: 36px 18px 72px; }
    .grid { grid-template-columns: 1fr; }
    .side { position: static; }
    .panel { padding: 22px 20px; }
  }
  @media (prefers-reduced-motion: reduce) {
    * { animation: none !important; transition: none !important; }
  }
</style>
</head>
<body>
<div class="shell">
  <header class="masthead">
    <div>
      <p class="kicker">WorkBuddy · Local Credential Tool</p>
      <h1>凭据工作台</h1>
      <p class="lead">在独立窗口里登录网页版，登录成功后把生成的 JSON 粘贴到 GitHub Secrets。</p>
    </div>
    <div class="status"><span id="dot" class="dot"></span><span id="stateText">未开始</span></div>
  </header>

  <main class="grid">
    <section class="panel">
      <div class="panel-head">
        <h2>账号与登录</h2>
        <span class="tag">INPUT</span>
      </div>

      <label class="field">
        <span>账号名</span>
        <input id="name" type="text" placeholder="例如 Jiay" autocomplete="off">
      </label>

      <label class="field">
        <span>通知渠道</span>
        <div class="combo" id="combo">
          <input id="notice" type="text" value="思木云枢" autocomplete="off" spellcheck="false">
          <button class="chev" type="button" aria-label="选择通知渠道" onclick="toggleMenu(event)">
            <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6l4 4 4-4"/></svg>
          </button>
          <ul id="noticeMenu" class="menu">
            <li data-v="思木云枢" onclick="pickNotice('思木云枢')"><span>思木云枢</span><svg class="check" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 8.5l3 3 6-7"/></svg></li>
            <li data-v="企业微信" onclick="pickNotice('企业微信')"><span>企业微信</span><svg class="check" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 8.5l3 3 6-7"/></svg></li>
          </ul>
        </div>
      </label>

      <div class="actions">
        <button id="start" class="btn" onclick="start()">开始登录</button>
        <button class="btn ghost" onclick="reset()">重置</button>
      </div>

      <div class="how">
        <p class="how-title">登录流程</p>
        <ol>
          <li><span class="n">1</span><span>点「开始登录」，弹出独立的 <b>Chrome 窗口</b> 并停在 WorkBuddy 登录页。</span></li>
          <li><span class="n">2</span><span>在窗口里微信扫码，或切到手机号用验证码登录。过程中<b>不要关闭窗口</b>。</span></li>
          <li><span class="n">3</span><span>登录成功后窗口自动关闭，右侧出现可复制的凭据。</span></li>
        </ol>
      </div>
    </section>

    <aside class="side">
      <section class="panel">
        <div class="panel-head">
          <h2>凭据</h2>
          <span class="tag">OUTPUT</span>
        </div>
        <div class="empty" id="empty">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="10" width="16" height="10" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>
          <p>还没有凭据</p>
          <p class="sub">完成登录后，这里会出现可直接粘贴的 JSON</p>
        </div>
        <div class="result" id="result">
          <div class="varname" id="meta"></div>
          <textarea id="line" readonly spellcheck="false"></textarea>
          <div class="result-row">
            <button class="btn small" onclick="copyLine()">复制 JSON</button>
            <button class="btn ghost small" onclick="saveLine()">保存到文件</button>
            <span class="save-msg" id="saveMsg"></span>
          </div>
          <p class="warn">凭据等同于账号登录态，不要截图外传；cookie 与 user_agent 必须成对使用。</p>
        </div>
      </section>

      <section class="panel">
        <div class="panel-head">
          <h2>运行日志</h2>
          <span class="tag">LOG</span>
        </div>
        <pre id="log"></pre>
      </section>
    </aside>
  </main>
</div>

<script>
const $ = (id) => document.getElementById(id);
let timer = null;

function setState(state, text) {
  $('dot').className = 'dot ' + state;
  $('stateText').textContent = text;
}

function post(url, body) {
  return fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})});
}

function syncCombo() {
  const value = $('notice').value.trim();
  document.querySelectorAll('#noticeMenu li').forEach((li) => {
    li.classList.toggle('selected', li.dataset.v === value);
  });
}

function toggleMenu(ev) {
  ev.stopPropagation();
  const open = $('noticeMenu').classList.toggle('open');
  $('combo').classList.toggle('open', open);
  syncCombo();
}

function closeMenu() {
  $('noticeMenu').classList.remove('open');
  $('combo').classList.remove('open');
}

function pickNotice(name) {
  $('notice').value = name;
  syncCombo();
  closeMenu();
}

document.addEventListener('click', (ev) => { if (!ev.target.closest('#combo')) closeMenu(); });
$('notice').addEventListener('input', syncCombo);
$('notice').addEventListener('focus', () => { syncCombo(); $('noticeMenu').classList.add('open'); $('combo').classList.add('open'); });

const saved = JSON.parse(localStorage.getItem('wb-panel') || '{}');
if (saved.name) $('name').value = saved.name;
if (saved.notice) $('notice').value = saved.notice;
syncCombo();

async function start() {
  const name = $('name').value.trim();
  if (!name) { $('name').focus(); return; }
  localStorage.setItem('wb-panel', JSON.stringify({name, notice: $('notice').value.trim()}));
  $('start').disabled = true;
  $('result').classList.remove('show');
  $('empty').style.display = 'block';
  const r = await post('/api/start', {name, notice: $('notice').value.trim()});
  if (!r.ok) {
    const err = await r.json();
    setState('error', err.error || '启动失败');
    $('start').disabled = false;
    return;
  }
  setState('running', '已弹出登录窗口');
  poll();
}

async function poll() {
  clearTimeout(timer);
  const r = await fetch('/api/status');
  const s = await r.json();

  $('log').textContent = (s.log || []).join('\\n');
  $('log').scrollTop = $('log').scrollHeight;

  if (s.state === 'running') {
    setState('running', '等待窗口内登录');
    timer = setTimeout(poll, 1000);
  } else if (s.state === 'done') {
    setState('done', '已获取凭据');
    $('start').disabled = false;
    if (s.result) {
      $('line').value = s.result.json;
      window.__varName = s.result.var_name;
      $('meta').textContent = s.result.var_name + ' · 今日已签到=' + s.result.checked_in + ' · 连续 ' + s.result.streak + ' 天';
      $('empty').style.display = 'none';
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
  setTimeout(() => { $('saveMsg').textContent = ''; }, 2000);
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
      setState('', parts.length ? '已重置 · 删除 ' + parts.join(' + ') : '已重置');
    }
  });
  clearTimeout(timer);
  $('log').textContent = '';
  $('result').classList.remove('show');
  $('empty').style.display = 'block';
  $('start').disabled = false;
  $('saveMsg').textContent = '';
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
        STATE.update(state="error", message=message)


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


def login_ready(page) -> bool:
    try:
        state = page.evaluate(LOGIN_PROBE_JS)
    except PlaywrightError:
        return False
    return state.get("status") == 200 and state.get("code") in (0, 10001)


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
        STATE.update(state="done", message="", result={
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
    add_log("正在打开 Chrome 窗口…")

    try:
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                profile_dir,
                channel="chrome",
                headless=False,
                locale="zh-CN",
                viewport={"width": 1180, "height": 860},
            )
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(CONSOLE_URL, wait_until="domcontentloaded", timeout=60000)
            add_log("窗口已打开，请扫码或用手机号登录")

            deadline = time.time() + timeout
            while time.time() < deadline:
                with LOCK:
                    if STATE["run_id"] != run_id or STATE["state"] != "running":
                        context.close()
                        return
                if page.is_closed():
                    context.close()
                    fail("浏览器窗口被关闭了，登录没完成")
                    return
                if login_ready(page):
                    cookies = context.cookies()
                    user_agent = page.evaluate("navigator.userAgent")
                    context.close()
                    add_log("登录成功，正在校验 Cookie")
                    finalize(name, notice, cookies, user_agent)
                    return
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
    server_version = "WorkBuddyPanel/3.0"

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
                STATE.update(state="running", name=name, message="", log=[], result=None)
                run_id = STATE["run_id"] + 1
                STATE["run_id"] = run_id
            threading.Thread(
                target=worker,
                args=(name, data.get("notice") or "", DEFAULT_TIMEOUT, run_id),
                daemon=True,
            ).start()
            self.send_json({"ok": True})
            return

        if self.path == "/api/reset":
            with LOCK:
                name = STATE.get("name") or ""
                STATE.update(state="idle", message="", log=[], result=None,
                             run_id=STATE["run_id"] + 1)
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
            if not line or "=" not in line and not line.startswith("{"):
                self.send_json({"error": "内容为空"}, 400)
                return
            var_name = (data.get("var_name") or "").strip()
            if "=" not in line:
                if not var_name:
                    var_name = "WORKBUDDY_USER_WEB"
                line = f"{var_name}={line}"
            else:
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
    parser = argparse.ArgumentParser(description="本地网页面板：弹出 Chrome 登录并输出 WorkBuddy 凭据")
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
