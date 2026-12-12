# Daily Auto Check

每天自动签到 GLaDOS 与 WorkBuddy，结果推送到你配置的通知渠道。两套签到相互独立，
共用配置加载和通知体系。

> ⚠️ **2026-12-12 起，GLaDOS 的 GitHub Action 已彻底失效。**
> Actions 的出口是 Azure 机房 IP，服务端直接返回 `code=6 Bot check-in is not allowed (-1 point)`，
> **每次失败扣 1 积分**。该判定只看出口 IP：同一套代码、同一份 cookie 在本机住宅 IP 上
> 签到正常（`code=1`），在 Actions 上必挂，补任何请求字段都救不回来。
>
> **请保持 `daily_master.yml` 为 Disabled，不要手动重跑。** GLaDOS 改用住宅 IP 的机器运行
> （本机、家里的小主机、Docker 均可，只要出口走宽带），见[在家用 Docker 部署](#在家用-docker-部署glados-推荐)。
> WorkBuddy 不受影响，Action 可继续使用。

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
    ├── main.py       # WorkBuddy 签到入口
    ├── checkin.py    # 签到与积分查询（Cookie 鉴权）
    ├── growth.py     # 成长中心自动领取
    ├── web_login.py  # 命令行登录，输出 Cookie 凭据
    └── web_panel.py  # 本地网页面板，扫码/手机号登录（推荐）
.github/workflows/
├── daily_master.yml       # GLaDOS
└── workbuddy_checkin.yml  # WorkBuddy
```

## 快速开始

**WorkBuddy** 可以走 GitHub Actions；**GLaDOS 不要**，机房 IP 必被判 bot（见上方警告）。

1. Fork 本仓库。
2. 在仓库 `Settings → Secrets and variables → Actions` 里创建变量（见下方「Secrets 配置」）。
3. WorkBuddy：到 Actions 页面手动触发一次 `workbuddy-checkin`，确认能跑通，之后按 cron 自动执行。
4. GLaDOS：在自己的机器上用仓库代码跑（见[在家用 Docker 部署](#在家用-docker-部署glados-推荐)），
   不要启用 `daily-master`。

### 本地运行（可选）

```bash
pip install -r requirements.txt
playwright install --with-deps chromium   # macOS 可省 --with-deps
python -m codes.glados.main
python -m codes.workbuddy.main
```

本机已装 Chrome、又不想下 playwright 浏览器时，可设 `PLAYWRIGHT_CHANNEL=chrome`
直接复用系统 Chrome（版本与 UA 一致，适合本地调试）：

```bash
PLAYWRIGHT_CHANNEL=chrome python -m codes.glados.main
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

WorkBuddy（用 `cookie`，必须同时带 `user_agent`）：

```json
{"name": "Andy", "cookie": "session=xxx; session_2=xxx", "user_agent": "Mozilla/5.0 ...", "notice": "企业微信"}
```

| 字段 | 说明 |
| --- | --- |
| `name` | 选填，展示名，默认取变量名后缀 |
| `cookies` / `cookie` | 必填，账号凭据；GLaDOS 用 `cookies`，WorkBuddy 用 `cookie` |
| `user_agent` | WorkBuddy 必填，与 cookie 一起从浏览器取出，二者必须匹配 |
| `auto_exchange` | 选填，仅 GLaDOS，签到后自动兑换最高档套餐，默认 `false` |
| `notice` | 选填，通知渠道；可写渠道名字符串引用 `NOTICES`（推荐），或直接写完整配置 |

`notice` 支持的渠道键：`WECOM`（企业微信自建应用，需 `TYPE` / `SECRET` / `ENTERPRISE_ID` / `APP_ID`）、
`WECOM_WEBHOOK`、`SERVER_SCKEY`、`PUSHPLUS_TOKEN`、`BARK_DEVICEKEY`。

变量值也可以直接粘纯字符串凭据，表示只签到、不发通知。跳过某个账号：删掉对应 Secret 即可。

### 获取凭据

**GLaDOS**：登录后按 F12 → Network → 刷新页面，复制整串 Cookie（`gld:sess=...; gld:sess.sig=...`）。
不要只挑某个 cookie，整串粘进去。

**WorkBuddy**：跑本地面板，登录后凭据直接显示在网页上：

```bash
python -m codes.workbuddy.web_panel          # 自动打开 http://127.0.0.1:8791/
```

- 点「开始登录」会弹出独立的 Chrome 窗口，在里面扫码或用手机号登录，登录成功后窗口自动关闭
- 登录成功后页面直接给出 Secrets 的值（JSON，含 `name` / `cookie` / `user_agent` / `notice`），
  粘到仓库 Secrets 里对应变量的值即可；页面同时显示该用哪个变量名
- 面板会把 cookie 写进 `workbuddy_web_users.txt`（已 gitignore），也支持「复制整行」

不想开面板也可以走命令行：

```bash
python -m codes.workbuddy.web_login -n Andy --print
```

两种方式都是**网页版会话**，与桌面端互不影响，多个账号各自登录一次即可。

## 运行时间

| 任务 | 默认时间（北京时间） | 运行位置 |
| --- | --- | --- |
| GLaDOS 签到 | 每天 10:00 | 住宅 IP 的机器（本机 / Docker / 面板），**不要用 Actions** |
| WorkBuddy 签到 | 每天 10:00 | [workbuddy_checkin.yml](.github/workflows/workbuddy_checkin.yml)，支持手动触发 |

`workbuddy-checkin` 支持在 Actions 页面手动触发（`workflow_dispatch`）。
`daily-master` 已停用，不要重新启用。

## 通知渠道

企业微信自建应用、企业微信群机器人、Server酱、Pushplus、Bark。任一渠道配置好即可，
也可以给不同账号配不同渠道。

## 常见问题

**WorkBuddy 能配多个账号吗？**
能。凭据来自网页版登录，每次登录是独立会话，多个账号各登录一次、各配一个 Secret 即可，
不用碰桌面端的账号切换（桌面端「登录其他账号」会吊销上一个会话，所以不要用它来收集凭据）。

**WorkBuddy cookie 多久过期？**
比桌面端 token 短，具体由服务端会话决定。签到失败提示 cookie 过期时，重新跑一次面板登录、
更新对应 Secret 即可，配置不用改。

**签到成功但通知里没有积分行？**
积分查询失败只打印日志，不影响签到结果。确认 cookie 未过期即可。

**WorkBuddy 请求返回 403 / code=10085？**
网关同时校验 Cookie 和 User-Agent，两者必须成对使用。面板生成的凭据已经把 UA 一起存进去了，
手动拼的时候别只复制 cookie。

## 在家用 Docker 部署（GLaDOS 推荐）

GLaDOS 只认住宅 IP。家里的机器出口就是宽带地址，容器默认 NAT 到宿主机，
所以容器里看到的就是你家宽带 IP——正是签到能过的那个出口。

先确认容器出口（必须和家里宽带 IP 一致；开了 Clash / sing-box 等代理的机器可能走代理出口）：

```bash
docker run --rm curlimages/curl -s https://api.ipify.org
```

最小 Dockerfile：

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && playwright install --with-deps chromium
COPY . .
ENV TZ=Asia/Shanghai
CMD ["python", "-m", "codes.glados.main"]
```

构建与单次运行：

```bash
docker build -t glados-checkin .
docker run --rm --env-file .env glados-checkin
```

`.env` 里放账号变量（JSON 格式与 Secrets 完全一致）：

```
GLADOS_USER_SULIVIA={"name":"Sulivia","cookies":"gld:sess=...; gld:sess.sig=..."}
NOTICES={"企业微信":{"WECOM":{"TYPE":"text","SECRET":"...","ENTERPRISE_ID":"...","APP_ID":"..."}}}
```

宿主机定时（Linux/macOS cron，北京时间 10:00）：

```
0 10 * * * cd /path/to/repo && docker run --rm --env-file .env glados-checkin >> checkin.log 2>&1
```

Windows 用「任务计划程序」执行同样的 `docker run`，触发时间每天 10:00，
并勾选「错过计划开始时间后尽快启动」。

注意事项：

- 容器内是 playwright 自带 chromium；`PLAYWRIGHT_CHANNEL=chrome` 只用于本机调试，容器里没有系统 Chrome，别设。
- 签到返回 `code=-2`（没有权限）说明 cookie 过期，重新取一次更新 `.env` 即可。
- 同一账号只跑一个实例，并发没有意义还可能触发风控。
- Docker 只改变打包方式，出口 IP 不变，签到结果与本机直接跑一致。

## 部署到自建面板

面板装不了 playwright 也能跑 GLaDOS：`Checkin.open_session()` 检测不到 playwright 或浏览器时，
会自动降级到纯 HTTP 通道（`HttpSession`，标准库 urllib，协议不变：challenge + proof + tsState）。
armv7 / Alpine（musl）这类 Playwright 根本不支持的环境，直接走这条通道即可。

面板任务命令用仓库根目录的入口脚本：

```
task glados-checkin/run_glados.py
```

`glados-checkin` 是订阅同步到脚本目录的子目录名（订阅的 `save_dir`）。环境变量与 Secrets 完全一致：
`NOTICES` + `GLADOS_USER_*`。通道也可以显式指定：`GLADOS_TRANSPORT=http` 强制 HTTP，
`GLADOS_TRANSPORT=browser` 强制浏览器。

| 项 | GitHub Actions | 自建面板 |
| --- | --- | --- |
| 依赖 | `pip install -r requirements.txt` | 无需第三方包（通知与签到均走标准库） |
| 浏览器 | workflow 里 `playwright install --with-deps chromium` | 可无浏览器，自动 HTTP 通道 |
| 入口 | `python -m codes.glados.main` | `task glados-checkin/run_glados.py` |
