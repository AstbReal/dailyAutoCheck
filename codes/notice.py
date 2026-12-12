import json
import urllib.error
import urllib.parse
import urllib.request

HTTP_TIMEOUT = 20


def read_response(request):
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            text = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        text = error.read().decode("utf-8", "replace")
    try:
        return text, json.loads(text)
    except json.JSONDecodeError:
        return text, {}


def http_get(url):
    return read_response(urllib.request.Request(url, method="GET"))


def http_post(url, payload, form=False, headers=None):
    if form:
        body = urllib.parse.urlencode(payload).encode("utf-8")
        content_type = "application/x-www-form-urlencoded"
    else:
        body = json.dumps(payload).encode("utf-8")
        content_type = "application/json"
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("content-type", content_type)
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    return read_response(request)


class MsgSender:

    def __init__(self, config: dict) -> None:
        # 此处设置是全局属性，可以通过构造器的形式覆盖该配置。
        # 企业微信是以何种形式通知[text,markdown,picture(未实现)],默认text形式
        wecom = config.get("WECOM", dict())
        wtype = wecom.get("TYPE", 'text')
        # 企业微信应用的密钥
        wsecret = wecom.get("SECRET", None)
        # 企业微信企业ID
        wepid = wecom.get("ENTERPRISE_ID", None)
        # 企业微信应用ID
        appid = wecom.get("APP_ID", None)

        # 企业微信机器人
        weCom_webhook = config.get("WECOM_WEBHOOK", None)

        # pushplus的token
        pushplus_token = config.get("PUSHPLUS_TOKEN", None)

        # 填写server酱sckey,不开启server酱则不用填
        serverChan_sendkey = config.get("SERVER_SCKEY", None)

        # bark的token
        bark_deviceKey = config.get("BARK_DEVICEKEY", None)

        # 企业微信的发送通道的选择
        wecom_method_name = {
            'text': 'token_weCom',
            'markdown': 'token_weCom_markdown'
        }

        # 各种发送通道的token字典
        self.notice_tokens = {
            wecom_method_name.get(wtype, 'token_weCom'): [wepid, wsecret, appid],
            "token_weComBoot": weCom_webhook,
            "token_pushplus": pushplus_token,
            "token_serverChan": serverChan_sendkey,
            "token_bark": bark_deviceKey,
        }

        # 发送通道的方法字典
        self.sender = dict()

        self.register("token_pushplus", self.pushplus)
        self.register("token_serverChan", self.serverChan)
        self.register("token_weCom", self.weCom)
        self.register("token_weCom_markdown", self.weCom_markdown)
        self.register("token_weComBoot", self.weCom_bot)
        self.register("token_bark", self.bark)

    def register(self, token_name, call_method):
        assert token_name not in self.sender, "该发送通道已存在，请检查代码！"
        self.sender[token_name] = call_method

    # ok=true 则使用message通知具体内容; ok=false,则显示cookie登录失败
    # 用于自定义输入的消息内容
    def message_notice(self, message, ok):
        def limit_capacity(vip):
            level = dict([(1, 10), (11, 30), (21, 200),
                          (31, 500), (41, 2000)])
            if vip in [1, 11, 21, 31, 41]:
                return level[vip]
            else:
                return level[21]  # 默认200G流量上限

        title=""
        msg_str =""
        if ok:
            # message = [checkin_message, status_message, (额外信息，可选), accountname]
            # 账号名固定放最后；中间多出来的元素（如自动兑换结果）作为附加行
            resp = message[0]
            status:dict = message[1]
            account = message[-1]
            extras = [str(x) for x in message[2:-1] if x]
            
            if status.get("expired",None):
                title = "Expired"
                msg_str = f"{account}\n\t- 提示：账号已到期;\n\t- 剩余天数：{status['leftDays']};"
            else:
                time = str(status['leftDays']).split('.')[0]
                use = status['traffic']/1024/1024/1024
                capacity = limit_capacity(status['vip'])
                str_rat = '%.2f%%' % (use/capacity*100)

                title = resp + '余' + time + '天'
                msg_str = '%s\n\t- 提示:%s;\n\t- 目前剩余%s天;\n\t- 流量已使用:%.3f/%dGB(%s)' % (
                    account, resp, time, use, capacity, str_rat)

            if extras:
                # 附加行（当前积分、自动兑换结果）要和上面的状态行一样带 tab 缩进，
                # 否则企业微信 / Bark 里会顶到最左边，和上面几行参差不齐
                lines = [f"\t{line.strip()}"
                         for extra in extras for line in str(extra).splitlines()
                         if line.strip()]
                msg_str = msg_str + "\n" + "\n".join(lines)

            self.send_all(self.notice_tokens, title, msg_str)
            print(msg_str)
        else:
            # message = f"第{index+1}个账号cookie出现错误!请检查。"
            title = 'Checkin failed:'
            self.send_all(self.notice_tokens, title, message)

    def send(self, title, content):
        """通用通知入口：向所有已配置且有效的通道发送消息，供各签到脚本使用。"""
        self.send_all(self.notice_tokens, title, content)

    def send_all(self, tokens: dict, title, content):
        def check_token_valid(token):
            if isinstance(token, type(None)):
                return False
            if isinstance(token, str) and len(token) == 0:
                return False
            if isinstance(token, list) and (token.count(None) != 0 or token.count("") != 0):
                return False
            return True

        for tk_key, tk_val in tokens.items():
            if tk_key in self.sender and check_token_valid(tk_val):
                try:
                    self.sender[tk_key](tk_val, title, content)
                except:
                    print(f'在执行方法{str(tk_key).split("_")[1]}时出现错误！')

    def pushplus(self, token, title, content):
        assert type(token) == str, "Wrong type for pushplus token."
        content = content.replace("\n", "\n\n")
        payload = {
            'token': token,
            "title": title,
            "content": content,
            "channel": "wechat",
            "template": "markdown"
        }
        text, resp_json = http_post(
            "http://www.pushplus.plus/send", payload, form=True)
        if resp_json.get("code") == 200:
            print(f"[Pushplus]Send message to Pushplus successfully.")
        if resp_json.get("code") != 200:
            print(f"[Pushplus][Send Message Response]{text}")
            return -1
        return 0

    def serverChan(self, sendkey, title, content):
        assert type(sendkey) == str, "Wrong type for serverChan token."
        content = content.replace("\n", "\n\n")
        payload = {
            "title": title,
            "desp": content,
        }
        text, resp_json = http_post(
            f"https://sctapi.ftqq.com/{sendkey}.send", payload, form=True)
        if resp_json.get("code") == 0:
            print(f"[ServerChan]Send message to ServerChan successfully.")
        if resp_json.get("code") != 0:
            print(f"[ServerChan][Send Message Response]{text}")
            return -1
        return 0

    def weCom(self, tokens, title, content):
        assert len(tokens) == 3 and tokens.count(
            None) == 0 and tokens.count("") == 0
        wepid, wsecret, appid = tokens

        get_token_url = f"https://qyapi.weixin.qq.com/cgi-bin/gettoken?corpid={wepid}&corpsecret={wsecret}"

        text, resp_json = http_get(get_token_url)
        if resp_json.get("errcode") != 0:
            print(f"[Wecom] [Get Token Response]{text}")
        access_token = resp_json.get('access_token')

        if access_token is None or len(access_token) == 0:
            return -1

        if len(access_token) > 0:
            send_msg_url = f'https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={access_token}'
            data = {
                "touser": '@all',
                "agentid": appid,
                "msgtype": "text",
                "text": {
                    "content": content
                },
                "duplicate_check_interval": 600
            }
            text, resp_json = http_post(send_msg_url, data)
            if resp_json.get("errcode") == 0:
                print("[WeCom] Send message to WeCom successfully.")
            if resp_json.get("errcode") != 0:
                print(f"[WeCom] [Send Message Response]{text}")
                return -1
        return 0

    def weCom_markdown(self, tokens, title, content):
        assert len(tokens) == 3 and tokens.count(
            None) == 0 and tokens.count("") == 0
        weCom_corpId, weCom_corpSecret, weCom_agentId = tokens

        get_token_url = f"https://qyapi.weixin.qq.com/cgi-bin/gettoken?corpid={weCom_corpId}&corpsecret={weCom_corpSecret}"
        text, resp_json = http_get(get_token_url)
        if resp_json.get("errcode") != 0:
            print(f"[WeCom][Get Token Response]{text}")
        access_token = resp_json.get('access_token')
        if access_token is None or len(access_token) == 0:
            return -1
        send_msg_url = f'https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={access_token}'
        data = {
            "touser": "@all",
            "agentid": weCom_agentId,
            "msgtype": "markdown",
            "markdown": {
                "content": content
            },
            "duplicate_check_interval": 600
        }
        text, resp_json = http_post(send_msg_url, data)
        if resp_json.get("errcode") == 0:
            print(f"[WeCom] Send message to WeCom successfully.")
        if resp_json.get("errcode") != 0:
            print(f"[WeCom] [Send Message Response]{text}")
            return -1
        return 0

    def weCom_bot(self, webhook, title, content):
        assert type(webhook) == str, "Wrong type for WeCom webhook token."
        assert "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?" in webhook, "Please use the whole webhook url."
        data = {
            "msgtype": "text",
            "text": {
                "content": content
            }
        }
        text, resp_json = http_post(webhook, data)
        if resp_json.get("errcode") == 0:
            print(f"[WeCom_bot] Send message to WeCom successfully.")
        if resp_json.get("errcode") != 0:
            print(f"[WeCom_bot] [Send Message Response]{text}")
            return -1
        return 0

    def bark(self, device_key, title, content):
        assert type(device_key) == str, "Wrong type for bark token."

        url = "https://api.day.app/push"
        data = {
            "title": title,
            "body": content,
            "device_key": device_key
        }

        text, resp_json = http_post(url, data)
        if resp_json.get("code") == 200:
            print(f"[Bark] Send message to Bark successfully.")
        if resp_json.get("code") != 200:
            print(f"[Bark] [Send Message Response]{text}")
            return -1
        return 0
