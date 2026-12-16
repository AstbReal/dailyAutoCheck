# Daily Auto Check

每天自动签到 GLaDOS 与 WorkBuddy，并把结果推送到配置好的通知渠道。两套签到相互独立，共用配置加载和通知模块。

## 功能

### GLaDOS

- 每日自动签到，支持 challenge / proof 校验协议
- 签到通道自动选择：有 playwright 浏览器时走浏览器，没有时走纯 HTTP（`HttpSession`）
- 通知包含剩余天数、流量使用比例、当前积分
- 可选 `auto_exchange`：签到后积分达到最高档套餐所需值时自动兑换（当天只兑换一次）

### WorkBuddy

- 每日签到领取积分，并查询账户余额、套餐名与积分明细
- 签到后自动领取成长中心奖励：
  - **Buddy 旅行**：到了就领礼物，没派就派一趟（一天只能派一次）
  - **连登兑换**：7 / 14 / 28 天档位解锁后自动兑换
  - **断登补签**：有补登卡且有漏签日期时补一天
  - **盲盒 / Buddy 宝箱**：有抽奖次数、能量够 10 才开
  - **成长任务**：只领已接受且进度已完成的奖励
- 所有写操作都是先查后做，重复运行不会重复领取

## 项目结构

```
run.py              # 统一入口：python run.py [glados|workbuddy]
codes/
├── __init__.py
├── config.py       # 共用：扫描 GLADOS_USER_* / WORKBUDDY_USER_* 环境变量
├── notice.py       # 共用：通知发送
├── glados/         # GLaDOS 签到（main.py 为入口，checkin.py 为协议实现）
└── workbuddy/
    ├── main.py       # WorkBuddy 签到入口
    ├── checkin.py    # 签到与积分查询（Cookie 鉴权）
    ├── growth.py     # 成长中心自动领取
    ├── web_login.py  # 命令行登录，输出 Cookie 凭据
    └── web_panel.py  # 本地网页面板，扫码/手机号登录（推荐）
.github/workflows/
├── daily_master.yml       # GLaDOS（已停用）
└── workbuddy_checkin.yml  # WorkBuddy
```

## 运行方式

### 入口

```bash
python run.py            # 依次运行 GLaDOS 与 WorkBuddy
python run.py glados     # 只运行 GLaDOS
python run.py workbuddy  # 只运行 WorkBuddy
```

也可以直接运行模块：`python -m codes.glados.main` / `python -m codes.workbuddy.main`（需在仓库根目录）。

### GitHub Actions

**WorkBuddy** 可使用 Actions：Fork 仓库 → 在 `Settings → Secrets and variables → Actions` 配置变量 → 到 Actions 页面手动触发 `workbuddy-checkin`，之后按 cron 每天 10:00（北京时间）自动执行。

**GLaDOS** 不要使用 Actions：GLaDOS 只认可住宅 IP，Actions 的机房出口会被判定为机器人（`code=6`）并每次扣 1 分。`daily_master.yml` 的定时已注释，请保持停用；GLaDOS 请部署在家庭宽带出口的机器上（本机、家里的小主机、NAS、Docker 或自建面板）。

### 本地运行

```bash
pip install -r requirements.txt
playwright install --with-deps chromium   # macOS 可省 --with-deps
python run.py
```

本机已有 Chrome、不想下载 playwright 浏览器时，可复用系统 Chrome：

```bash
PLAYWRIGHT_CHANNEL=chrome python run.py glados
```

### Docker

容器默认 NAT 到宿主机，出口即家庭宽带 IP。先确认容器出口 IP 与宽带一致（代理环境的机器可能走代理出口）：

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
CMD ["python", "run.py"]
```

构建与运行：

```bash
docker build -t glados-checkin .
docker run --rm --env-file .env glados-checkin
```

`.env` 中放账号与通知变量（JSON 格式与 Secrets 一致）：

```
GLADOS_USER_SULIVIA={"name":"Sulivia","cookies":"gld:sess=...; gld:sess.sig=..."}
NOTICES={"企业微信":{"WECOM":{"TYPE":"text","SECRET":"...","ENTERPRISE_ID":"...","APP_ID":"..."}}}
```

宿主机定时（cron，每天 10:00）：

```
0 10 * * * cd /path/to/repo && docker run --rm --env-file .env glados-checkin >> checkin.log 2>&1
```

Windows 可在「任务计划程序」中配置每天执行同样的 `docker run`，并勾选「错过计划开始时间后尽快启动」。

### 自建面板（呆呆面板）

面板订阅本仓库（记录 `save_dir`，例如 `glados-checkin`），入口为仓库根目录的 `run.py`：

| 任务 | 命令 | 定时（北京时间） |
| --- | --- | --- |
| GLaDOS 签到 | `task glados-checkin/run.py glados` | `0 10 * * *` |
| WorkBuddy 签到 | `task glados-checkin/run.py workbuddy` | `0 10 * * *` |

面板环境配置：

- Python 3.8+，安装 `requests`（通知与 WorkBuddy 依赖；可用 `pip install -i https://pypi.tuna.tsinghua.edu.cn/simple requests`）
- 环境变量与 Secrets 完全一致：`NOTICES` + `GLADOS_USER_*` + `WORKBUDDY_USER_*`
- 没有 playwright 或浏览器时，GLaDOS 自动走纯 HTTP 通道，无需额外安装（armv7 / Alpine 环境同样可用）
- 可选变量：`GLADOS_TRANSPORT=http|browser` 强制指定 GLaDOS 通道，默认 `auto`

## 配置

### Secrets / 环境变量

每个账号一个环境变量：

- GLaDOS：变量名以 `GLADOS_USER_` 开头
- WorkBuddy：变量名以 `WORKBUDDY_USER_` 开头

后缀随意，只影响默认展示名，脚本按前缀自动扫描。新增账号只需加一个变量；跳过账号删掉对应变量即可。

### 共享通知：`NOTICES`（选填，两套签到共用）

```json
{
  "企业微信": {"WECOM": {"TYPE": "text", "SECRET": "xxx", "ENTERPRISE_ID": "xxx", "APP_ID": "xxx"}},
  "企业微信机器人": {"WECOM_WEBHOOK": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxx"}
}
```

### 账号变量

GLaDOS：

```json
{"name": "Sulivia", "cookies": "gld:sess=xxx; gld:sess.sig=xxx", "notice": "企业微信", "auto_exchange": false}
```

WorkBuddy：

```json
{"name": "Andy", "cookie": "session=xxx; session_2=xxx", "user_agent": "Mozilla/5.0 ...", "notice": "企业微信"}
```

| 字段 | 说明 |
| --- | --- |
| `name` | 选填，展示名，默认取变量名后缀 |
| `cookies` / `cookie` | 必填，账号凭据；GLaDOS 用 `cookies`，WorkBuddy 用 `cookie` |
| `user_agent` | WorkBuddy 必填，与 cookie 成对从浏览器取得，二者必须匹配 |
| `auto_exchange` | 选填，仅 GLaDOS，签到后自动兑换最高档套餐，默认 `false` |
| `notice` | 选填，通知渠道；写渠道名字符串引用 `NOTICES` 中的条目（推荐），或直接写完整配置 |

`notice` 支持的渠道键：`WECOM`（企业微信自建应用，需 `TYPE` / `SECRET` / `ENTERPRISE_ID` / `APP_ID`）、`WECOM_WEBHOOK`、`SERVER_SCKEY`、`PUSHPLUS_TOKEN`、`BARK_DEVICEKEY`。

变量值也可以直接填纯字符串凭据，表示只签到、不发通知。

### 获取凭据

**GLaDOS**：登录后按 F12 → Network → 刷新页面，复制整串 Cookie（包含 `gld:sess=...; gld:sess.sig=...`），整串粘入，不要只挑单个 cookie。

**WorkBuddy**：运行网页登录面板，登录后凭据直接显示在网页上：

```bash
python -m codes.workbuddy.web_panel          # 自动打开 http://127.0.0.1:8791/
```

- 点「开始登录」会弹出独立 Chrome 窗口，扫码或手机号登录后窗口自动关闭
- 登录成功后页面给出对应变量名和 Secrets 值（JSON，含 `name` / `cookie` / `user_agent` / `notice`），直接粘贴
- 也可使用命令行：

```bash
python -m codes.workbuddy.web_login -n Andy --print
```

两种方式都是网页版会话，与桌面端互不影响；多个账号各自登录一次、各配一个变量。

## 运行时间

| 任务 | 默认时间（北京时间） | 运行位置 |
| --- | --- | --- |
| GLaDOS 签到 | 每天 10:00 | 住宅 IP 的机器 / 容器 / 自建面板 |
| WorkBuddy 签到 | 每天 10:00 | [workbuddy_checkin.yml](.github/workflows/workbuddy_checkin.yml) 或自建面板 |

## 通知渠道

企业微信自建应用、企业微信群机器人、Server酱、Pushplus、Bark。任一渠道配置好即可，也可以给不同账号配不同渠道。

## 常见问题

**WorkBuddy 能配多个账号吗？**
能。凭据来自网页版登录，每次登录是独立会话，多个账号各登录一次、各配一个变量即可，不用桌面端的账号切换（桌面端「登录其他账号」会吊销上一个会话）。

**WorkBuddy cookie 过期怎么办？**
重新运行网页登录面板，更新对应变量即可，配置不用改。

**签到成功但通知里没有积分行？**
积分查询失败只打印日志，不影响签到结果。确认 cookie 未过期即可。

**WorkBuddy 请求返回 403 / code=10085？**
网关同时校验 Cookie 和 User-Agent，两者必须成对使用。面板生成的凭据已包含两者。

**GLaDOS 返回 `code=-2`（没有权限）？**
cookie 已失效，重新取整串 Cookie 更新对应变量。

**GLaDOS 返回 `code=6`？**
出口 IP 被判为机器人（常见于机房 IP），每次扣 1 分且不要重试；请确认运行机器走的是住宅宽带出口。

**GLaDOS 返回 `code=5`？**
出口 IP 被要求完成 Cloudflare Turnstile 验证，换住宅 IP 出口运行。
