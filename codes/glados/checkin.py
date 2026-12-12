# encoding=utf8
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request

PANEL_BROWSERS_PATH = "/app/Dumb-Panel/deps/ms-playwright"
DEFAULT_BROWSERS_PATH = os.path.expanduser("~/.cache/ms-playwright")
# playwright 在 macOS 上的默认缓存目录与 Linux 不同
MAC_BROWSERS_PATH = os.path.expanduser("~/Library/Caches/ms-playwright")


def resolve_browsers_path() -> str:
    """定位 playwright 浏览器目录：环境变量 > 面板自带 > 默认缓存目录（Linux/macOS）。"""
    candidates = (
        os.getenv("PLAYWRIGHT_BROWSERS_PATH"),
        PANEL_BROWSERS_PATH,
        DEFAULT_BROWSERS_PATH,
        MAC_BROWSERS_PATH,
    )
    for path in candidates:
        if path and os.path.isdir(path):
            return path
    return ""


class BrowserSession:
    """基于 playwright + chromium 的浏览器会话。"""

    def __init__(self, checkin, cookie_string):
        from playwright.sync_api import sync_playwright

        self.checkin = checkin
        self.playwright = sync_playwright().start()
        launch_options = {"headless": True, "args": list(checkin.LAUNCH_ARGS)}
        channel = os.getenv(checkin.BROWSER_CHANNEL_ENV)
        if channel:
            launch_options["channel"] = channel
        self.browser = self.playwright.chromium.launch(**launch_options)

        self.context = self.browser.new_context(
            user_agent=checkin.resolve_user_agent(self.browser),
            locale=checkin.LOCALE,
            timezone_id=checkin.TIMEZONE_ID,
            viewport=checkin.VIEWPORT,
        )
        self.context.add_init_script(checkin.STEALTH_JS)

        cookies = checkin.build_cookies(cookie_string)
        if cookies:
            self.context.add_cookies(cookies)

        self.page = self.context.new_page()
        # GLaDOS 是 SPA，部分子资源会长期挂起导致 DOMContentLoaded 永不触发，
        # 因此只等到导航提交，不等 document 加载完成。
        self.page.goto(
            checkin.BASE_URL, timeout=checkin.NAV_TIMEOUT, wait_until="commit")
        checkin.wait_challenge_cleared(self.page)
        self.page.wait_for_timeout(checkin.SETTLE_MS)

    def fetch(self, url, init):
        return self.page.evaluate(self.checkin.FETCH_JS, [url, init])

    def close(self):
        for step in (self.browser.close, self.playwright.stop):
            try:
                step()
            except Exception:
                pass


class HttpSession:
    """不依赖浏览器的纯 HTTP 会话，供无 playwright 环境（如 armv7 面板）使用。"""

    def __init__(self, checkin, cookie_string):
        self.checkin = checkin
        self.cookie = cookie_string or ""

    def headers(self):
        checkin = self.checkin
        version = checkin.HTTP_CHROME_VERSION
        return {
            "user-agent": checkin.HTTP_UA_TEMPLATE.format(
                version=f"{version}.0.0.0"),
            "accept-language": checkin.HTTP_ACCEPT_LANGUAGE,
            "origin": checkin.BASE_URL,
            "referer": checkin.BASE_URL + "/console/checkin",
            "sec-ch-ua": checkin.HTTP_CH_UA.format(version=version),
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Windows"',
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-origin",
            "priority": "u=1, i",
            "cookie": self.cookie,
        }

    def fetch(self, url, init):
        headers = self.headers()
        headers.update(init.get("headers") or {})
        body = init.get("body")
        if isinstance(body, str):
            body = body.encode("utf-8")
        request = urllib.request.Request(
            url, data=body, headers=headers,
            method=init.get("method", "GET"))
        for attempt in range(2):
            try:
                with urllib.request.urlopen(
                        request, timeout=self.checkin.HTTP_TIMEOUT) as response:
                    text = response.read().decode("utf-8", "replace")
                break
            except urllib.error.HTTPError as error:
                text = error.read().decode("utf-8", "replace")
                try:
                    return {"ok": True, "data": json.loads(text)}
                except json.JSONDecodeError:
                    return {
                        "ok": False,
                        "error": f"HTTP {error.code}，响应不是 JSON：{text[:120]}"}
            except Exception as error:
                if attempt == 0:
                    time.sleep(self.checkin.HTTP_RETRY_DELAY)
                    continue
                return {
                    "ok": False,
                    "error": f"网络请求失败：{type(error).__name__}: {error}"}
        try:
            return {"ok": True, "data": json.loads(text)}
        except json.JSONDecodeError:
            return {"ok": False, "error": f"HTTP 响应不是 JSON：{text[:120]}"}

    def close(self):
        pass


class Checkin:
    BASE_URL = "https://www.glados.vip"
    CHECKIN_URL = BASE_URL + "/api/user/checkin"
    CHALLENGE_URL = BASE_URL + "/api/user/checkin/challenge"
    STATUS_URL = BASE_URL + "/api/user/status"
    POINTS_URL = BASE_URL + "/api/user/points"
    EXCHANGE_URL = BASE_URL + "/api/user/exchange"
    EXCHANGE_ACCEPT = "application/json, text/plain, */*"
    EXCHANGE_RETRIES = 3
    EXCHANGE_RETRY_DELAY = 3
    COOKIE_DOMAIN = "www.glados.vip"

    CHECKIN_TOKEN = "www.glados.vip"

    # 2026-11 起的签到协议：先 GET challenge 领取 nonce（TTL 约 5 分钟），
    # 本地计算 proof = sha256("{nonce}.glados-observe-v1")，与网页端一致停 2.5 秒再提交；
    # 不带 nonce/proof 的旧协议仍会被接受，但按降级给分（11-04 起实测每天只有 1 分）。
    # 算法已用浏览器抓包的 nonce/proof 对交叉验证（2026-11-17）。
    # 2026-12-12：tsState 是必带字段（真实前端恒为 "off"/"ok"），缺失会被判 bot（code=6，扣 1 分）。
    CHALLENGE_SUFFIX = "glados-observe-v1"
    CHALLENGE_DELAY = 2.5
    CHECKIN_ACCEPT = "application/json, text/plain, */*"
    CHECKIN_CONTENT_TYPE = "application/json;charset=UTF-8"
    BROWSER_CHANNEL_ENV = "PLAYWRIGHT_CHANNEL"
    TRANSPORT_ENV = "GLADOS_TRANSPORT"
    HTTP_TIMEOUT = 25
    HTTP_RETRY_DELAY = 2
    HTTP_ACCEPT_LANGUAGE = "zh-CN,zh;q=0.9"
    HTTP_CHROME_VERSION = "158"
    HTTP_UA_TEMPLATE = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/{version} Safari/537.36")
    HTTP_CH_UA = ('"Chromium";v="{version}", "Not.A/Brand";v="24", '
                  '"Google Chrome";v="{version}"')

    SUCCESS_CODES = (0, 1)
    CODE_COOKIE_INVALID = -2
    CODE_AUTOMATED = 4
    CODE_REQUEST_ERROR = -1
    # challenge 返回 turnstile sitekey 时，说明该出口 IP 被要求在真实浏览器里完成
    # Cloudflare Turnstile 人机验证（多见于机房 IP）。当前不做绕过，直接报错并跳过提交。
    CODE_TURNSTILE = 5
    # 服务端自己的机器人判定（非 Cloudflare）：直接扣 1 分，绝不能重试
    CODE_BOT = 6
    # 服务端临时态（如光缆数据未就绪）重试后仍未完成：本次未记账，需稍后重跑
    CODE_NOT_READY = -3

    # 2026-12-11 实测：签到返回 code=0 但 message 为
    # "Submarine cable data not ready. Please try again in a moment."，
    # 当天积分未增加、签到历史无记录——必须按 message 判定为未完成。
    # 官方口径是稍后重试，这里只补一次，避免高频请求触发风控。
    TRANSIENT_MARKERS = ("Submarine cable data not ready", "Please try again in a moment")
    SERVICE_RETRIES = 2
    SERVICE_RETRY_DELAY = 60

    CHALLENGE_TIMEOUT = 240
    NAV_TIMEOUT = 30000
    SETTLE_MS = 3000
    LOCALE = "zh-CN"
    TIMEZONE_ID = "Asia/Shanghai"
    VIEWPORT = {"width": 1440, "height": 900}

    LAUNCH_ARGS = (
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--disable-blink-features=AutomationControlled",
    )

    CHALLENGE_MARKERS = ("Just a moment", "cf-chl", "challenges.cloudflare.com")

    # GLaDOS 的反爬会直接拒掉两类 UA（返回 code=4 Automated check-in detected）：
    #   1) playwright 默认的 HeadlessChrome/...    2) 任何 Linux 平台 UA
    # 因此统一伪装成 Windows 桌面版 Chrome，版本号沿用浏览器真实主版本。
    UA_TEMPLATE = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/{version} Safari/537.36")

    STEALTH_JS = """
    Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
    Object.defineProperty(navigator, 'platform', {get: () => 'Win32'});
    Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
    window.chrome = {runtime: {}};
    """

    FETCH_JS = """
    async ([url, init]) => {
      let resp;
      try {
        resp = await fetch(url, init);
      } catch (err) {
        return {ok: false, error: "网络请求失败：" + err};
      }
      const text = await resp.text();
      try {
        return {ok: true, data: JSON.parse(text)};
      } catch (err) {
        return {ok: false, error: `HTTP ${resp.status}，响应不是 JSON：${text.slice(0, 120)}`};
      }
    }
    """

    @classmethod
    def resolve_user_agent(cls, browser):
        major = (browser.version or "").split(".")[0] or "153"
        return cls.UA_TEMPLATE.format(version=f"{major}.0.0.0")

    def browser_available(self):
        try:
            import playwright  # noqa: F401
        except ImportError:
            return False
        if os.getenv(self.BROWSER_CHANNEL_ENV):
            return True
        return bool(resolve_browsers_path())

    def open_session(self, cookie_string):
        transport = os.getenv(self.TRANSPORT_ENV, "auto").strip().lower()
        if transport == "http":
            return HttpSession(self, cookie_string)
        if not self.browser_available():
            if transport == "browser":
                raise RuntimeError(
                    "指定了 browser 通道，但 playwright 或浏览器不可用；"
                    f"可改用 {self.TRANSPORT_ENV}=http")
            print("未检测到 playwright 浏览器，改用 HTTP 通道")
            return HttpSession(self, cookie_string)
        if not os.getenv(self.BROWSER_CHANNEL_ENV):
            browsers_path = resolve_browsers_path()
            if not browsers_path:
                raise RuntimeError(
                    "未找到 playwright 浏览器目录，请先执行：pip install playwright "
                    "&& playwright install chromium，或设置 "
                    f"{self.BROWSER_CHANNEL_ENV}=chrome 复用系统 Chrome")
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = browsers_path
        return BrowserSession(self, cookie_string)

    def request_json(self, session, url, method="GET", body=None, accept=None,
                     content_type=None):
        init = {
            "method": method,
            "credentials": "include",
        }
        if accept:
            init["headers"] = {"accept": accept}
        if body is not None:
            init.setdefault("headers", {})[
                "content-type"] = content_type or "application/json"
            init["body"] = body if isinstance(body, str) else json.dumps(
                body, separators=(",", ":"))

        result = session.fetch(url, init)
        if not result.get("ok"):
            raise RuntimeError(f"请求 {url} 失败：{result.get('error')}")
        return result["data"]

    def _submit_checkin(self, session):
        """走一次完整的 challenge → proof → POST 签到，返回 (code, message)。"""
        body = {"token": self.CHECKIN_TOKEN}

        try:
            challenge = self.request_json(session, self.CHALLENGE_URL)
            if challenge.get("code") == 0 and challenge.get("nonce"):
                if challenge.get("turnstile"):
                    print(f"challenge 要求 Turnstile 人机验证"
                          f"（sitekey={challenge['turnstile']}），跳过提交")
                    return self.CODE_TURNSTILE, "触发 Cloudflare Turnstile 人机验证"
                nonce = str(challenge["nonce"])
                time.sleep(self.CHALLENGE_DELAY)
                proof = hashlib.sha256(
                    f"{nonce}.{self.CHALLENGE_SUFFIX}".encode()).hexdigest()
                body.update({
                    "nonce": nonce,
                    "proof": proof,
                    "tsState": "off",
                })
            else:
                print(f"未取得 challenge（code={challenge.get('code')}），"
                      f"按旧协议提交，可能只获得 1 积分")
        except Exception as e:
            print(f"获取 challenge 失败（{e}），按旧协议提交，可能只获得 1 积分")

        data = self.request_json(
            session, self.CHECKIN_URL, method="POST", body=body,
            accept=self.CHECKIN_ACCEPT,
            content_type=self.CHECKIN_CONTENT_TYPE)
        return data.get("code"), data.get("message", "")

    @classmethod
    def is_transient(cls, message):
        """服务端临时态判断：光缆(IQI)数据未生成时签到无法结算，官方提示稍后重试。"""
        text = (message or "").lower()
        return any(marker.lower() in text for marker in cls.TRANSIENT_MARKERS)

    def get_checkin(self, session):
        """签到入口。命中服务端临时态时最多重提一次，仍失败则明确返回未完成。

        这类响应往往带 code=0，只看 code 会误判成成功（2026-12-11 实测：
        返回 Submarine cable data not ready 后当天未记账、积分不变）。
        """
        code, message = None, ""
        for attempt in range(1, self.SERVICE_RETRIES + 1):
            code, message = self._submit_checkin(session)
            if not self.is_transient(message):
                return code, message
            print(f"服务端未就绪（{message.strip()}），第 {attempt}/"
                  f"{self.SERVICE_RETRIES} 次提交未记账")
            if attempt < self.SERVICE_RETRIES:
                time.sleep(self.SERVICE_RETRY_DELAY)

        return self.CODE_NOT_READY, f"签到未完成，服务端数据未就绪：{message.strip()}"

    def get_status(self, session):
        status: dict = self.request_json(session, self.STATUS_URL)["data"]

        if not isinstance(status["leftDays"], str):
            status["leftDays"] = str(status["leftDays"])
        return status

    def get_points(self, session):
        return self.request_json(session, self.POINTS_URL)

    def fetch_points(self, session):
        """查询当前积分，异常或返回异常码时返回 None（仅用于通知展示，不影响签到）。"""
        try:
            data = self.get_points(session)
        except Exception as e:
            print(f"查询积分失败：{e}")
            return None
        if not isinstance(data, dict) or data.get("code") != 0:
            print(f"查询积分返回异常：{data}")
            return None
        return data

    def points_line(self, points_data):
        """把积分查询结果整理成通知里的一行，拿不到余额时返回 None。"""
        if not isinstance(points_data, dict):
            return None
        balance = self.format_points(points_data.get("points"))
        if balance is None:
            return None
        return f"- 当前积分：{balance}"

    @classmethod
    def build_cookies(cls, cookie_string):
        cookies = list()
        for item in (cookie_string or "").split(";"):
            name, sep, value = item.partition("=")
            if not sep:
                continue
            name, value = name.strip(), value.strip()
            if name:
                cookies.append({
                    "domain": cls.COOKIE_DOMAIN,
                    "name": name,
                    "value": value,
                    "path": "/",
                })
        return cookies

    def wait_challenge_cleared(self, page):
        deadline = time.time() + self.CHALLENGE_TIMEOUT
        while True:
            try:
                html = page.content()
            except Exception:
                html = ""
            if not any(marker in html for marker in self.CHALLENGE_MARKERS):
                return True
            if time.time() >= deadline:
                print("等待 Cloudflare 校验超时，继续尝试请求")
                return False
            time.sleep(2)

    @staticmethod
    def get_best_plan(points_data):
        plans = points_data.get("plans") or dict()
        best_name, best_info = None, None

        for name, info in plans.items():
            if not isinstance(info, dict):
                continue
            try:
                need = float(info.get("points") or 0)
            except (TypeError, ValueError):
                continue
            if best_info is None or need > float(best_info.get("points") or 0):
                best_name, best_info = name, info

        return best_name, best_info

    @staticmethod
    def format_points(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number == int(number):
            return str(int(number))
        return f"{number:.2f}"

    @staticmethod
    def tidy_message(message):
        return re.sub(r"(\d+)\.0+(?![\d])", r"\1", (message or "").strip())

    @staticmethod
    def exchanged_dates(points_data):
        dates = set()
        for item in points_data.get("history") or []:
            business = str(item.get("business") or "")
            if business.startswith("system:ex:"):
                dates.add(business.rsplit(":", 1)[-1])
        return dates

    @staticmethod
    def latest_checkin_date(points_data):
        dates = [str(item.get("detail") or "") for item in points_data.get("history") or []
                 if str(item.get("business") or "") == "system:checkin"]
        dates = [date for date in dates if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date)]
        return max(dates) if dates else ""

    def build_exchange_request(self, plan_name):
        return "POST", self.EXCHANGE_URL, json.dumps({"planType": plan_name})

    def exchange_points(self, session, plan_name):
        method, url, body = self.build_exchange_request(plan_name)
        return self.request_json(
            session, url, method=method, body=body, accept=self.EXCHANGE_ACCEPT)

    def auto_exchange(self, session, points_data=None):
        """兑换最高档套餐。

        返回 (通知附加行 or None, 积分数据 or None, 是否真的兑换成功)。
        points_data 可由调用方提前查好传进来，避免重复请求 /api/user/points。
        """
        if points_data is None:
            try:
                points_data = self.get_points(session)
            except Exception as e:
                print(f"查询积分失败：{e}")
                return "- 自动兑换：积分查询异常，已跳过", None, False

            if points_data.get("code") != 0:
                print(f"查询积分返回异常：{points_data}")
                return f"- 自动兑换：积分查询失败（code={points_data.get('code')}）", None, False

        today = self.latest_checkin_date(points_data)
        if today and today in self.exchanged_dates(points_data):
            print(f"{today} 已经兑换过，跳过自动兑换")
            return None, points_data, False

        try:
            current = float(points_data.get("points") or 0)
        except (TypeError, ValueError):
            current = 0.0

        plan_name, plan_info = self.get_best_plan(points_data)
        if plan_info is None:
            print("未获取到可兑换套餐，跳过自动兑换")
            return None, points_data, False

        need = float(plan_info.get("points") or 0)
        if current < need:
            print(f"当前积分 {current:.0f}，未达到 {plan_name}（{need:.0f}），本次不兑换")
            return None, points_data, False

        result, error = None, ""
        for attempt in range(1, self.EXCHANGE_RETRIES + 1):
            try:
                result = self.exchange_points(session, plan_name)
                break
            except Exception as e:
                error = f"{type(e).__name__}: {e}"
                print(f"兑换 {plan_name} 第 {attempt} 次请求失败：{error}")
                if attempt < self.EXCHANGE_RETRIES:
                    time.sleep(self.EXCHANGE_RETRY_DELAY)

        if result is None:
            info = f"- 自动兑换：{plan_name} 兑换请求失败（{self.EXCHANGE_RETRIES} 次尝试均异常：{error}）"
            print(info)
            return info, points_data, False

        code = result.get("code")
        if code != 0:
            message = self.tidy_message(result.get("message"))
            info = f"- 自动兑换：{plan_name} 兑换失败（{message}）" if message \
                else f"- 自动兑换：{plan_name} 兑换失败（code={code}）"
            print(info)
            return info, points_data, False

        used = self.format_points(result.get("pointsUsed")) or f"{need:.0f}"
        days = result.get("daysAdded") or plan_info.get("days")
        detail = f"消耗 {used} 积分"
        if days:
            detail += f"，+{days} 天"
        balance = self.format_points(result.get("points"))
        if balance is not None:
            detail += f"，余额 {balance}"

        info = f"- 自动兑换：{plan_name} 兑换成功（{detail}）"
        print(info)
        return info, points_data, True

    def auto_check(self, cookie_string, auto_exchange=False):
        session = None
        try:
            session = self.open_session(cookie_string)

            checkin_code, checkin_message = self.get_checkin(session)

            if checkin_code not in self.SUCCESS_CODES:
                print(f"GLaDOS 签到未成功：code={checkin_code} {checkin_message}")
                return checkin_code, [checkin_message]

            status_message = self.get_status(session)
            messages = [checkin_message, status_message]

            # 签到成功后查一次积分：既用于通知里展示余额，也复用给自动兑换
            points_data = self.fetch_points(session)
            points_line = self.points_line(points_data)

            exchange_message = None
            if auto_exchange:
                exchange_message, _, exchanged = self.auto_exchange(session, points_data)
                if exchanged:
                    # 兑换行里已带兑换后的余额，避免和签到后的积分重复展示
                    points_line = None

            if points_line:
                messages.append(points_line)
            if exchange_message:
                messages.append(exchange_message)
        except Exception as e:
            print(f"GLaDOS 签到失败：{type(e).__name__}: {e}")
            return self.CODE_REQUEST_ERROR, [f"请求异常：{type(e).__name__}: {e}"]
        finally:
            if session is not None:
                session.close()

        return checkin_code, messages
