# encoding=utf8
from __future__ import annotations

import uuid

from .checkin import WEB_ORIGIN, _format_number, api_request

GROWTH_PREFIX = "/activity/growth"
REDEEM_STATUSES = ("available", "unlocked", "can_redeem", "claimable", "redeemable")
CLAIMABLE_TASK_STATUSES = ("accepted", "completed")


class WorkBuddyGrowth:

    def __init__(self, credential) -> None:
        self.credential = credential
        self.lines: list[str] = []

    def get(self, path: str) -> dict:
        resp = api_request("GET", GROWTH_PREFIX + path, self.credential, base=WEB_ORIGIN)
        if not resp or resp.get("code") != 0:
            return {}
        return resp.get("data") or {}

    def post(self, path: str, body=None) -> dict | None:
        resp = api_request("POST", GROWTH_PREFIX + path, self.credential, body=body or {}, base=WEB_ORIGIN)
        if not resp or resp.get("code") != 0:
            if resp:
                print(f"   {path} 失败: code={resp.get('code')} {resp.get('msg')}")
            return None
        return resp.get("data") or {}

    def credit_of(self, data: dict) -> float:
        for key in ("reward_credit", "credit", "daily_credit", "points"):
            value = data.get(key)
            if value not in (None, ""):
                try:
                    return float(value)
                except (TypeError, ValueError):
                    continue
        return 0.0

    def travel(self) -> None:
        status = self.get("/buddy/travel/status")
        if status.get("state") == "arrived" and status.get("record_id"):
            claimed = self.post("/buddy/travel/claim", {"record_id": status.get("record_id")})
            if claimed is not None:
                self.lines.append(f"旅行礼物: +{_format_number(self.credit_of(claimed))} 积分")
                status = self.get("/buddy/travel/status")

        if status.get("state") == "traveling":
            arrive_at = status.get("arrive_at") or 0
            server_now = status.get("server_now") or 0
            if arrive_at and server_now and arrive_at > server_now:
                minutes = int((arrive_at - server_now) // 60)
                self.lines.append(f"Buddy 旅行中，约 {minutes} 分钟后回来")
            return

        if status.get("daily_limit_reached"):
            self.lines.append("今日已派过 Buddy")
            return

        departed = self.post("/buddy/travel/depart", {"location_id": 1})
        if departed is None:
            return
        status = self.get("/buddy/travel/status")
        location = (status.get("location") or {}).get("name") or "旅行"
        hours = status.get("duration_hours")
        if hours:
            self.lines.append(f"已派 Buddy 去{location}（约 {_format_number(hours)} 小时后回来）")
        else:
            self.lines.append(f"已派 Buddy 去{location}")

    def streak(self) -> None:
        data = self.get("/streak")
        if not data:
            return

        cards = data.get("makeup_cards") or {}
        dates = (data.get("streak") or {}).get("makeup_dates") or []
        if dates and int(cards.get("balance") or 0) > 0:
            used = self.post("/makeup-cards/use", {"date": dates[0]})
            if used is not None:
                self.lines.append(f"断登补签: {dates[0]}")

        tiers = data.get("redemption_status") or {}
        for tier in ("7d", "14d", "28d"):
            if tiers.get(f"tier_{tier}_status") not in REDEEM_STATUSES:
                continue
            redeemed = self.post("/redeem", {"tier": tier})
            if redeemed is not None:
                self.lines.append(f"连登兑换 {tier}: +{_format_number(self.credit_of(redeemed))} 积分")

    def lottery(self) -> None:
        balance = int(self.get("/lottery/chances").get("balance") or 0)
        if balance <= 0:
            return

        total = 0.0
        drawn = 0
        for _ in range(min(balance, 5)):
            result = self.post("/lottery/draw", {"client_token": uuid.uuid4().hex})
            if result is None:
                break
            total += self.credit_of(result)
            drawn += 1
        if drawn:
            suffix = f"+{_format_number(total)} 积分" if total else "开出道具"
            self.lines.append(f"盲盒 {drawn} 次: {suffix}")

    def buddy_open(self) -> None:
        quota = self.get("/buddy/quota")
        affordable = int(quota.get("affordable") or 0)
        if affordable <= 0:
            return

        total = 0.0
        opened = 0
        for _ in range(min(affordable, 5)):
            result = self.post("/buddy/open")
            if result is None:
                break
            total += self.credit_of(result)
            opened += 1
        if opened:
            suffix = f"+{_format_number(total)} 积分" if total else "开出道具"
            self.lines.append(f"Buddy 宝箱 {opened} 次: {suffix}")

    def tasks(self) -> None:
        tasks = (self.get("/tasks") or {}).get("tasks") or []
        for task in tasks:
            if task.get("accept_status") not in CLAIMABLE_TASK_STATUSES:
                continue
            progress = task.get("progress") or {}
            if not progress:
                continue
            if int(progress.get("current") or 0) < int(progress.get("target") or 1):
                continue
            code = task.get("task_code")
            claimed = self.post(f"/tasks/{code}/claim")
            if claimed is not None:
                title = task.get("title") or code
                self.lines.append(f"任务「{title}」: +{_format_number(self.credit_of(claimed))} 积分")

    def collect(self) -> list[str]:
        if not self.credential:
            return []
        self.travel()
        self.streak()
        self.lottery()
        self.buddy_open()
        self.tasks()
        if not self.lines:
            return ["成长中心: 暂无可领取"]
        return ["成长中心:"] + [f"  - {line}" for line in self.lines]
