# encoding=utf8
"""WorkBuddy（腾讯 CodeBuddy/Copilot）每日签到接口封装。

accessToken 通过 WORKBUDDY_DATA 环境变量（Secrets）配置，
通知统一走 codes/notice.py 的 MsgSender。
"""
from __future__ import annotations

from datetime import datetime

import requests

API_BASE = "https://copilot.tencent.com"
CHECKIN_STATUS_URL = f"{API_BASE}/billing/meter/checkin-status"
DAILY_CHECKIN_URL = f"{API_BASE}/billing/meter/daily-checkin"
RESOURCE_SUMMARY_URL = f"{API_BASE}/billing/meter/get-user-resource-summary"
REQUEST_TIMEOUT = 15
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) WorkBuddy/1.0 Chrome/140.0.0.0 Electron/38.0.0 Safari/537.36"
)


def _format_number(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number == int(number):
        return str(int(number))
    return f"{number:.2f}".rstrip("0").rstrip(".")


class WorkBuddyCheckin:

    def _request(self, url: str, token: str) -> dict | None:
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }
        try:
            # 该接口仅支持 POST（GET 会返回 404）
            resp = requests.post(url, headers=headers, timeout=REQUEST_TIMEOUT)
            # daily-checkin 在"今日已签到"时会返回 HTTP 400 + code=10001，
            # 因此 400 时仍需解析响应体，由上层根据 code 判断
            if resp.status_code not in (200, 400):
                print(f"   HTTP {resp.status_code}: {resp.reason}")
                return None
            try:
                return resp.json()
            except ValueError:
                print(f"   HTTP {resp.status_code}: 响应非JSON: {resp.text[:200]}")
                return None
        except Exception as e:
            print(f"   请求失败: {e}")
            return None

    def get_checkin_status(self, token: str) -> dict | None:
        return self._request(CHECKIN_STATUS_URL, token)

    def claim_daily_checkin(self, token: str) -> dict | None:
        return self._request(DAILY_CHECKIN_URL, token)

    def get_credit_summary(self, token: str) -> dict | None:
        return self._request(RESOURCE_SUMMARY_URL, token)

    def credit_lines(self, token: str) -> list[str]:
        summary = self.get_credit_summary(token)
        if not summary or summary.get("code") != 0:
            return []
        data = summary.get("data") or {}
        total = data.get("TotalCredits")
        if total in (None, ""):
            return []

        plan = data.get("SubscriptionPackageName") or ""
        head = f"当前积分: {_format_number(total)}"
        if plan:
            head = f"{head}（{plan}）"
        lines = [head]

        for group in data.get("CreditGroups") or []:
            name = group.get("Name") or group.get("Kind") or ""
            try:
                capacity = float(group.get("CycleTotalCapacity") or 0)
            except (TypeError, ValueError):
                capacity = 0.0
            if not name or capacity <= 0:
                continue
            remain = _format_number(group.get("CycleRemainCapacity"))
            lines.append(f"  - {name}: {remain}/{_format_number(capacity)}")

        return lines

    def auto_check(self, token: str, account_name: str = "WorkBuddy账号"):
        """执行签到，返回 (是否成功, 通知标题, 通知内容)。"""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        def build(ok: bool, title: str, lines: list[str], with_credit: bool = True):
            if with_credit:
                lines = lines + self.credit_lines(token)
            return ok, title, "\n".join([f"账号: {account_name}", *lines, f"时间: {now}"])

        if not token:
            return build(False, "❌ WorkBuddy 签到失败", ["未配置 accessToken"], with_credit=False)

        print("   查询签到状态...")
        status_data = self.get_checkin_status(token)
        if status_data is None:
            return build(False, "❌ WorkBuddy 签到失败", ["查询签到状态失败，请检查 accessToken 是否过期"], with_credit=False)

        # 响应结构: {"code":0, "data":{...}}；today_checked_in 字段可能不可靠，
        # 实际以 daily-checkin 的 code=10001（今日已签到）为准
        status = status_data.get("data", {}) if isinstance(status_data, dict) else {}

        if status.get("today_checked_in", False):
            print("   今日已签到，无需重复领取。")
            return build(True, "✅ WorkBuddy 今日已签到", ["今日已签到，无需重复领取"])

        print("   领取签到积分...")
        result = self.claim_daily_checkin(token)
        if result and result.get("code") == 10001:
            print("   今日已签到（接口返回10001）。")
            return build(True, "✅ WorkBuddy 今日已签到", ["今日已签到，无需重复领取"])

        if result and result.get("code") == 0:
            data = result.get("data", {}) or {}
            points = data.get("credit", data.get("daily_credit", data.get("points", "")))
            streak = data.get("streak_days", "")
            print(f"   签到成功，获得积分: {points}，连续签到: {streak} 天")
            lines = [f"获得积分: +{points}"]
            if streak != "":
                lines.append(f"连续签到: {streak} 天")
            return build(True, "✅ WorkBuddy 签到成功", lines)

        return build(False, "❌ WorkBuddy 签到失败", [f"领取签到积分失败: {result}"], with_credit=False)
