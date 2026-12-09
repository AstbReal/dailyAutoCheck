# Daily Auto Check

每天自动签到 GLaDOS 与 WorkBuddy，结果推送到你配置的通知渠道。两套签到相互独立，
共用配置加载和通知体系，各自有独立的 GitHub Action。

## 功能

### GLaDOS

- 每日自动签到，走 playwright + chromium 的真实浏览器通道（站点有 Cloudflare 反爬，
  纯 HTTP 请求会被拒），自动完成 challenge / proof 协议
- 通知包含剩余天数、流量使用比例、当前积分
- 可选 `auto_exchange`：签到后积分达到最高档套餐所需值时自动兑换（当天只兑换一次）

### WorkBuddy（CodeBuddy）

- 每日自动签到领取积分，并查询账户余额、套餐名与积分明细（套餐基础积分 / 平台奖励积分等）
- 签到后自动领取成长中心奖励：
  - **Buddy 旅行**：到了就领礼物，没派就派一趟（一天只能派一次）
  - **连登兑换**：7 / 14 / 28 天档位解锁后自动兑换
  - **断登补签**：有补登卡且有漏签日期时补一天
  - **盲盒 / Buddy 宝箱**：有抽奖次数、能量够 10 才开
  - **成长任务**：只领「已接受且进度已完成」的奖励
- 所有写操作都是先查后做，重复运行不会重复领取

## 项目结构

```
codes/
├── __init__.py  # 各层都要有，否则会被 site-packages 里的同名包顶掉
├── config.py    # 共用：扫描 GLADOS_USER_* / WORKBUDDY_USER_* 环境变量
├── notice.py    # 共用：通知发送
├── glados/      # GLaDOS 签到，入口 main.py
└── workbuddy/
    ├── main.py     # WorkBuddy 签到入口
    ├── checkin.py  # 签到与积分查询
    ├── growth.py   # 成长中心自动领取
    ├── at_rest.py  # 解密桌面端登录态
    └── gen_data.py # 从桌面端提取 accessToken
.github/workflows/
├── daily_master.yml       # GLaDOS
└── workbuddy_checkin.yml  # WorkBuddy
```

## 快速开始

1. Fork 本仓库，不需要改任何文件。
2. 在仓库 `Settings → Secrets and variables → Actions` 里创建变量（见下方「Secrets 配置」）。
3. 到 Actions 页面手动触发一次，确认能跑通；之后按 workflow 里的 cron 每天自动执行。

### 本地运行（可选）

```bash
pip install -r requirements.txt
playwright install --with-deps chromium   # macOS 可省 --with-deps
python -m codes.glados.main
python -m codes.workbuddy.main
```

## Secrets 配置

每个账号一个环境变量，变量名以 `GLADOS_USER_` / `WORKBUDDY_USER_` 开头，后缀随意
（只影响默认展示名）。脚本按前缀自动扫描，新增账号只要加一个变量。

### 共享通知：`NOTICES`（选填，两套签到共用）

```json
{
  "企业微信": {"WECOM": {"TYPE": "text", "SECRET": "xxx", "ENTERPRISE_ID": "xxx", "APP_ID": "xxx"}},
  "企业微信机器人": {"WECOM_WEBHOOK": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxx"}
}
```

### 账号变量

GLaDOS（用 `cookies`）：

```json
{"name": "Sulivia", "cookies": "gld:sess=xxx; gld:sess.sig=xxx", "notice": "企业微信", "auto_exchange": false}
```

WorkBuddy（用 `access_token`）：

```json
{"name": "Andy", "access_token": "xxx", "notice": "企业微信"}
```

| 字段 | 说明 |
| --- | --- |
| `name` | 选填，展示名，默认取变量名后缀 |
| `cookies` / `access_token` | 必填，账号凭据 |
| `auto_exchange` | 选填，仅 GLaDOS，签到后自动兑换最高档套餐，默认 `false` |
| `notice` | 选填，通知渠道；可写渠道名字符串引用 `NOTICES`（推荐），或直接写完整配置 |

`notice` 支持的渠道键：`WECOM`（企业微信自建应用，需 `TYPE` / `SECRET` / `ENTERPRISE_ID` / `APP_ID`）、
`WECOM_WEBHOOK`、`SERVER_SCKEY`、`PUSHPLUS_TOKEN`、`BARK_DEVICEKEY`。

变量值也可以直接粘纯字符串凭据，表示只签到、不发通知。跳过某个账号：删掉对应 Secret 即可。

### 获取凭据

**GLaDOS**：登录后按 F12 → Network → 刷新页面，复制整串 Cookie（`gld:sess=...; gld:sess.sig=...`）。
不要只挑某个 cookie，整串粘进去。

**WorkBuddy**：桌面端登录后运行

```bash
python -m codes.workbuddy.gen_data -n Andy    # 输出到 workbuddy_user.txt
python -m codes.workbuddy.gen_data --print    # 只打印
```

登录态文件里的 token 是加密的，脚本会向桌面端取密钥解密，输出 `变量名=JSON` 一整行，
整行复制到 Secrets 即可。装在非常规目录时用环境变量 `WORKBUDDY_EXE` 指定可执行文件。

## 运行时间

| 任务 | 默认时间（北京时间） | 修改位置 |
| --- | --- | --- |
| GLaDOS 签到 | 每天 10:00 | [daily_master.yml](.github/workflows/daily_master.yml) |
| WorkBuddy 签到 | 每天 10:00 | [workbuddy_checkin.yml](.github/workflows/workbuddy_checkin.yml) |

两个 workflow 都支持在 Actions 页面手动触发（`workflow_dispatch`）。

## 通知渠道

企业微信自建应用、企业微信群机器人、Server酱、Pushplus、Bark。任一渠道配置好即可，
也可以给不同账号配不同渠道。

## 常见问题

**WorkBuddy 能配多个账号吗？**
能，但每个账号的 token 必须来自不同的客户端。WorkBuddy 桌面端同一时刻只能保持一个有效会话，
在客户端里「登录其他账号」会吊销上一个账号的会话（旧 token 立刻 401）。所以多账号要分别用不同机器、
不同 Windows 用户或虚拟机各登录一次。

**WorkBuddy token 多久过期？**
JWT 有效期 28 天。到期后重新跑一次 `gen_data` 更新 Secret，不需要改配置。

**签到成功但通知里没有积分行？**
积分查询失败只打印日志，不影响签到结果。确认 token 未过期即可。

**WorkBuddy 请求返回 403 / code=10085？**
网关校验 User-Agent，代码里已统一使用浏览器 UA，不要改成默认的 `python-requests`。

## 部署到自建面板

除 GitHub Actions 外也可以跑在自建面板上，代码与依赖完全一致，差别只有两点：

| 项 | GitHub Actions | 自建面板 |
| --- | --- | --- |
| 依赖 | `pip install -r requirements.txt` | 面板预装同版本 |
| 浏览器 | workflow 里 `playwright install --with-deps chromium` | 面板自带，`PLAYWRIGHT_BROWSERS_PATH` 已配好 |
| 入口 | shell 命令 | 模块路径，如 `codes.glados.main` |
