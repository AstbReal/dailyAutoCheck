# encoding=utf8
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime

import requests
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .gen_data import DEFAULT_PREFIX, build_line, can_encode, emit, var_suffix

CONSOLE_URL = "https://www.workbuddy.cn/console/account"
WEB_BASE = "https://www.workbuddy.cn/v2"
PROFILE_ROOT = os.path.join("temp", "wb-profiles")
DEFAULT_OUTPUT = "workbuddy_web_users.txt"
LOGIN_TIMEOUT = 300
POLL_MS = 2000

LOGIN_PROBE_JS = """
async () => {
  try {
    const r = await fetch('/v2/billing/meter/checkin-status', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: '{}',
      credentials: 'include'
    });
    const text = await r.text();
    let code = null;
    try { code = JSON.parse(text).code; } catch (e) {}
    return {status: r.status, code: code};
  } catch (e) {
    return {status: 0, code: null};
  }
}
"""


def cookie_header(cookies: list[dict]) -> str:
    pairs = [f"{c['name']}={c['value']}" for c in cookies if "workbuddy.cn" in (c.get("domain") or "")]
    return "; ".join(pairs)


def verify(cookie: str, user_agent: str) -> dict | None:
    headers = {"Cookie": cookie, "User-Agent": user_agent, "Content-Type": "application/json"}
    try:
        resp = requests.post(f"{WEB_BASE}/billing/meter/checkin-status", headers=headers, timeout=15)
    except Exception as exc:
        emit(f"校验请求失败: {exc}")
        return None
    if resp.status_code != 200:
        emit(f"校验失败: HTTP {resp.status_code}")
        return None
    try:
        return resp.json()
    except ValueError:
        emit(f"校验失败: 响应非JSON {resp.text[:120]}")
        return None


def wait_for_login(page, timeout: int) -> bool:
    deadline = time.time() + timeout
    last_report = 0.0
    while time.time() < deadline:
        try:
            if page.is_closed():
                return False
            url = page.url
        except PlaywrightError:
            return False

        status = -1
        code = None
        try:
            state = page.evaluate(LOGIN_PROBE_JS)
            status = state.get("status")
            code = state.get("code")
        except PlaywrightError as exc:
            # 跳转/登录过程中执行上下文会被销毁，这类错误不代表结束
            if "closed" in str(exc).lower() and "context" not in str(exc).lower():
                return False

        if status == 200 and code in (0, 10001):
            return True
        if "/auth/realms/" not in url and "workbuddy.cn" in url:
            return True
        if time.time() - last_report > 30:
            last_report = time.time()
            emit(f"   等待中… 当前页面: {url[:110]} (探测 HTTP {status})")

        try:
            page.wait_for_timeout(POLL_MS)
        except PlaywrightError:
            return False
    return False


def append_line(path: str, line: str, var_name: str) -> None:
    lines = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            lines = [row.rstrip("\n") for row in f if row.strip()]
    lines = [row for row in lines if not row.startswith(var_name + "=")]
    lines.append(line)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description="用网页版登录获取 WorkBuddy Cookie 凭据")
    parser.add_argument("-n", "--name", default="", help="账号名（决定变量名后缀与 profile 目录）")
    parser.add_argument("-o", "--output", default=DEFAULT_OUTPUT, help=f"输出文件（默认 {DEFAULT_OUTPUT}，按变量名覆盖）")
    parser.add_argument("--profile", default="", help="浏览器 profile 名，默认取账号名")
    parser.add_argument("--timeout", type=int, default=LOGIN_TIMEOUT, help="等待登录的秒数")
    parser.add_argument("--print", action="store_true", help="只打印，不写文件")
    args = parser.parse_args()

    name = args.name.strip() or f"web-{datetime.now().strftime('%m%d%H%M')}"
    profile = args.profile.strip() or var_suffix(name)
    profile_dir = os.path.abspath(os.path.join(PROFILE_ROOT, profile))
    os.makedirs(profile_dir, exist_ok=True)

    emit(f"浏览器 profile: {profile_dir}")
    emit("即将打开浏览器，请在页面里完成登录（手机号 / 微信扫码）")

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            profile_dir,
            channel="chrome",
            headless=False,
            locale="zh-CN",
            viewport={"width": 1280, "height": 860},
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(CONSOLE_URL, wait_until="domcontentloaded", timeout=60000)

        if not wait_for_login(page, args.timeout):
            emit("等待登录超时，未拿到有效凭据")
            context.close()
            raise SystemExit(1)

        cookies = context.cookies()
        user_agent = page.evaluate("navigator.userAgent")
        emit("登录成功，已读取 Cookie")
        context.close()

    cookie = cookie_header(cookies)
    if not cookie:
        raise SystemExit("没有取到 workbuddy.cn 的 Cookie")

    status = verify(cookie, user_agent)
    if not status or status.get("code") != 0:
        raise SystemExit(f"Cookie 校验失败: {status}")
    data_field = status.get("data") or {}
    emit(f"校验通过：今日已签到={data_field.get('today_checked_in')}，连续 {data_field.get('streak_days')} 天")

    var_name = f"{DEFAULT_PREFIX}{var_suffix(name)}"
    payload = {"name": name, "cookie": cookie, "user_agent": user_agent}
    line = build_line(var_name, payload)

    if args.print:
        emit(line)
        return

    append_line(args.output, line, var_name)
    emit(f"\n已写入: {os.path.abspath(args.output)}")
    emit(f"账号: {name}")
    emit(f"变量名: {var_name}")
    emit("把这个变量整行复制到仓库 Secrets 即可；cookie 与 UA 绑定，UA 会自动随凭据保存")


if __name__ == "__main__":
    main()
