## 🚀 多站点自动续期（GitHub Actions / 本地）

基于 SeleniumBase + Cloudflare Turnstile 自动点击验证的续期脚本，当前支持：

| 站点 | 地址 | 说明 |
|---|---|---|
| Bot-hosting | https://bot-hosting.net | 邮箱+密码登录，到期日+冷却机制 |
| NobleHost | https://game.noblehost.cc | 用户名+密码登录，倒计时徽章，最后 24h 才续期 |

⚠️ 有 CF 验证盾，太垃圾的机房节点可能过不了，建议用稍微干净点的节点（住宅 IP 通过率最高）。

━━━━━━━━━━━━━━━━━━━━━━

### 📁 项目结构

```
main.py            编排入口: 读 ACCOUNTS → 按 site 分发 → 逐账号执行 + 间隔
core/              验证核心层
  browser.py       SB 浏览器工厂 (uc模式) / JS执行 / 出口IP
  turnstile.py     Cloudflare Turnstile (token/坐标/真实点击/轮询)
  notify.py        Telegram 通知 / 账号掩码
  accounts.py      ACCOUNTS 解析
  utils.py         倒计时/日期/续期诊断/通用登出
sites/             站点适配器 (登录/续期流程/成功判定/登出各自独立)
  bothosting.py
  noblehost.py
setup_proxy.sh     sing-box 本地代理 (解析 NODE_LINK 节点链接)
```

新增站点 = 在 `sites/` 加一个适配器并在 `sites/__init__.py` 注册。

━━━━━━━━━━━━━━━━━━━━━━

### 🔐 配置说明

**账号（统一 `ACCOUNTS`，JSON 数组，每条带 `site` 字段）**：

```json
[
  {"site": "bothosting", "email": "a@gmail.com", "password": "密码1"},
  {"site": "noblehost", "username": "LinFlow", "password": "密码2"}
]
```

- `site` 缺省默认为 `bothosting`
- `email`/`username` 均可，取其一作为登录名
- 多账号按数组顺序**串行执行**，账号间间隔 `ACCOUNT_INTERVAL` 秒（默认 60）
- 两站执行完都会**自动登出**，避免会话冲突

**GitHub Secrets / Variables**：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| ACCOUNTS | Secret | ✅ | 上面的账号 JSON 数组 |
| NODE_LINK | Secret | ❌ | 代理节点链接（vless/vmess/trojan/hysteria2/tuic/anytls/socks5） |
| TG_BOT_TOKEN | Secret | ❌ | Telegram Bot Token（发通知） |
| TG_CHAT_ID | Secret | ❌ | Telegram Chat ID（收通知） |
| ACCOUNT_INTERVAL | Variable | ❌ | 账号间隔秒数，默认 60 |

**续期窗口**（仅 noblehost，env 变量）：

- `RENEW_WITHIN_HOURS`：剩余时间 ≤ 该值（小时）才执行续期，默认 `24`。改大可提前续期窗口。

━━━━━━━━━━━━━━━━━━━━━━

## 部署步骤

**GitHub Actions**：

1. fork/复制本项目，在 Actions 菜单允许工作流
2. `Settings → Secrets and variables → Actions` 添加上方配置
3. Actions 手动触发一次验证；cron 时间在 [renew.yml](.github/workflows/renew.yml) 里按到期时间调整

**本地运行**：

```bash
pip install seleniumbase requests loguru python-dotenv
seleniumbase install chromedriver
# .env 填 ACCOUNTS / TG_* 等
python main.py
```

━━━━━━━━━━━━━━━━━━━━━━

## 注意事项

* 必填变量必须填写；`ACCOUNTS` JSON 里密码含 `"` 或 `\` 需转义
* `NODE_LINK` 只需要单个节点链接；订阅地址不可用（返回的是节点列表）
* CF Turnstile 需要**有头浏览幕**环境（本地 Windows / GH Actions 的 xvfb 均可）
* noblehost 在 DDoS 缓解期间 CF 组件可能渲染极慢，脚本有 `turnstile.reset()` 兜底和结果二次确认
* 自动续期不代表可以无底线薅羊毛，不建议同站点多账号

## ⚠️ 免责声明

* 本程序仅供学习了解，非盈利目的，如转载须注明来源。
* 使用本程序必循遵守部署服务器所在地、所在国家和用户所在国家的法律法规，程序作者不对使用者任何不当行为负责。
