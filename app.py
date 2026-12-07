#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os, re, sys, time, random, json, requests, subprocess,ctypes
from seleniumbase import SB
from loguru import logger
from dotenv import load_dotenv
load_dotenv()

# 环境变量配置(可以直接私库在双引号里填写)
EMAIL         = ""                                                  # 当前执行账号(运行时由 ACCOUNTS 填充)
PASSWORD      = ""                                                  # 当前执行账号密码(运行时填充)
TG_CHAT_ID    = os.environ.get("TG_CHAT_ID") or ""      # TG chat id,不填写不通知，需和bot token一起填写生效
TG_BOT_TOKEN  = os.environ.get("TG_BOT_TOKEN") or ""    # TG bot token 

BASE_URL = "https://bot-hosting.net"

ACCOUNT_INTERVAL = int(os.environ.get("ACCOUNT_INTERVAL", "60") or 60)  # 账号之间的间隔秒数

if not os.environ.get("ACCOUNTS"):
    logger.info("ℹ️ 未配置 ACCOUNTS,脚本终止。")
    sys.exit(1)

# 发送tg通知
def send_telegram_message(message: str):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        logger.info("⚠️ Telegram 未配置，跳过通知")
        return
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, json={"chat_id": TG_CHAT_ID, "text": message}, timeout=10)
        logger.info("✅ Telegram 通知已发送")
    except Exception as e:
        logger.info(f"❌ Telegram 发送失败: {e}")

# 通知格式
def format_notification(status: str, extra: str = "", error: str = "", expiry_date: str = "") -> str:
    local_time = time.gmtime(time.time() + 8 * 3600)
    now = time.strftime("%Y-%m-%d %H:%M:%S", local_time)
    if '@' in EMAIL:
        name, domain = EMAIL.split('@', 1)
        if len(name) > 4:
            masked_email = f"{name[:2]}****{name[-2:]}@{domain}"
        else:
            masked_email = f"{name}@{domain}"
    else:
        masked_email = EMAIL[:2] + '****' 
    
    lines = [
        "🇫🇮 Bot-hosting 续期通知",
        "",
        f"{status}",
        f"👤 登录账户: {masked_email}",
    ]
    if expiry_date:
        lines.append(f"📅 到期时间: {expiry_date}")
    if extra:
        lines.append(extra)
    if error:
        lines.append(f"⚠️ 错误信息: {error}")
    lines.append(f"⏱️ 登录时间: {now}")
    return "\n".join(lines)

# ---------- 基础工具 ----------
def js(sb, script, default=None, errors=None):
    try:
        result = sb.execute_script(script)
        return default if result is None else result
    except Exception as e:
        if errors is not None:
            errors.append(f"execute_script: {type(e).__name__}: {e}")
        try:
            result = sb.cdp.evaluate("(function(){ " + script + " })()")
            return default if result is None else result
        except Exception as e2:
            if errors is not None:
                errors.append(f"cdp.evaluate: {type(e2).__name__}: {e2}")
            return default

# Turnstile 定位失败时的现场诊断快照
def diag_turnstile_dom(sb, errors=None):
    snap = js(sb, """
        var out = [];
        var ifr = document.querySelectorAll('iframe');
        out.push('top-doc iframes: ' + ifr.length);
        for (var i = 0; i < ifr.length; i++) {
            var r = ifr[i].getBoundingClientRect();
            out.push('iframe w=' + Math.round(r.width) + ' h=' + Math.round(r.height) + ' src=' + (ifr[i].src || '').slice(0, 90));
        }
        var ts = document.querySelectorAll('[class*="turnstile"], [id*="turnstile"], input[name="cf-turnstile-response"]');
        out.push('turnstile-ish elements: ' + ts.length);
        for (var j = 0; j < ts.length; j++) {
            var rr = ts[j].getBoundingClientRect();
            var cls = (typeof ts[j].className === 'string') ? ts[j].className : (ts[j].getAttribute('class') || '');
            out.push(' - ' + ts[j].tagName + ' class=' + cls + ' w=' + Math.round(rr.width) + ' h=' + Math.round(rr.height));
        }
        out.push('window.turnstile=' + (typeof window.turnstile) + ' readyState=' + document.readyState);
        return out.join('\\n');
    """, "")
    for line in str(snap).splitlines():
        logger.info("   [diag] " + line)
    if errors:
        for err in errors:
            logger.info("   [diag][exec-error] " + str(err)[:200])

#  页面注入脚本
# Turnstile token（官方 JS 接口 或 表单隐藏域），未通过时为空串
TURNSTILE_TOKEN_JS = """
try { if (window.turnstile && window.turnstile.getResponse) {
        var t = window.turnstile.getResponse(); if (t) return t; } } catch (e) {}
var el = document.querySelector('input[name="cf-turnstile-response"]');
return el ? (el.value || '') : '';
"""

TURNSTILE_EXISTS_JS = """
return document.querySelector(
    'input[name="cf-turnstile-response"], iframe[src*="challenges.cloudflare.com"], .cf-turnstile'
) !== null;
"""
TS_COORDS_JS = """
function findWidget(root) {
    var els = root.querySelectorAll(
        'iframe[src*="challenges.cloudflare.com"], .cf-turnstile, [id*="cf-chl"]');
    for (var i = 0; i < els.length; i++) {
        var r = els[i].getBoundingClientRect();
        if (r.width > 50 && r.height > 20) return els[i];
    }
    var all = root.querySelectorAll('*');
    for (var j = 0; j < all.length; j++) {
        if (all[j].shadowRoot) {
            var f = findWidget(all[j].shadowRoot);
            if (f) return f;
        }
    }
    return null;
}
function boxFromTokenInput() {
    var el = document.querySelector('input[name="cf-turnstile-response"]');
    var cur = el ? el.parentElement : null;
    for (var k = 0; k < 6 && cur; k++) {
        var r = cur.getBoundingClientRect();
        if (r.width > 100 && r.width < 600 && r.height > 30 && r.height < 140) return cur;
        cur = cur.parentElement;
    }
    return null;
}
var hit = findWidget(document) || boxFromTokenInput();
if (!hit) return null;
var hr = hit.getBoundingClientRect();
return {cx: Math.round(hr.x + 30), cy: Math.round(hr.y + hr.height / 2)};
"""

# Turnstile 脚本异步渲染，轮询等待组件出现
def wait_turnstile_present(sb, timeout=12):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if js(sb, TURNSTILE_EXISTS_JS, False):
            return True
        time.sleep(1)
    return False

def _activate_window():
    if os.name == "nt":
        return

    for cls in ["chrome", "chromium", "Chromium", "Chrome", "google-chrome"]:
        try:
            r = subprocess.run(["xdotool", "search", "--onlyvisible", "--class", cls], capture_output=True, text=True, timeout=3)
            wids = [w for w in r.stdout.strip().split("\n") if w.strip()]
            if wids:
                subprocess.run(["xdotool", "windowactivate", "--sync", wids[0]], timeout=3, stderr=subprocess.DEVNULL)
                time.sleep(0.2)
                return
        except Exception:
            pass
    try:
        subprocess.run(["xdotool", "getactivewindow", "windowactivate"], timeout=3, stderr=subprocess.DEVNULL)
    except Exception:
        pass

def _windows_mouse_click(x: int, y: int):
    try:
        user32 = ctypes.windll.user32
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.08)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.03)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
    except Exception:
        pass

def _xdotool_click(x: int, y: int):
    if os.name == "nt":
        _windows_mouse_click(x, y)
        return

    _activate_window()
    try:
        subprocess.run(["xdotool", "mousemove", "--sync", str(x), str(y)], timeout=3, stderr=subprocess.DEVNULL)
        time.sleep(0.15)
        subprocess.run(["xdotool", "click", "1"], timeout=2, stderr=subprocess.DEVNULL)
    except Exception:
        os.system(f"xdotool mousemove {x} {y} click 1 2>/dev/null")

def turnstile_token(sb) -> str:
    token = js(sb, TURNSTILE_TOKEN_JS, "")
    return token if isinstance(token, str) else ""

def _click_turnstile(sb, locate_timeout=10) -> bool:
    coords = None
    errors = []
    deadline = time.time() + locate_timeout
    while time.time() < deadline:
        coords = js(sb, TS_COORDS_JS, None, errors)
        if coords:
            break
        time.sleep(1)
    if not coords:
        logger.info("⚠️ 无法定位 Turnstile 坐标, 打印现场诊断:")
        diag_turnstile_dom(sb, errors)
        return False

    try:
        wi = js(sb, "return '' + (window.screenX || 0) + '|' + (window.screenY || 0) + '|' +"
                    " window.outerHeight + '|' + window.innerHeight;", "")
        parts = str(wi).split("|")
        sx, sy = int(parts[0] or 0), int(parts[1] or 0)
        bar = int(parts[2] or 800) - int(parts[3] or 768)
        ax = int(coords["cx"]) + sx
        ay = int(coords["cy"]) + sy + bar
        logger.info(f"🖱️ 底层点击 Turnstile ({ax}, {ay})")
        _xdotool_click(ax, ay)
        time.sleep(3)
        return True
    except Exception as e:
        logger.info(f"⚠️ 底层点击失败: {e}")
        return False

def click_turnstile(sb) -> bool:
    if _click_turnstile(sb):
        return True
    coords = js(sb, TS_COORDS_JS)
    if coords:
        try:
            if hasattr(sb, "cdp") and hasattr(sb.cdp, "gui_click_x_y"):
                logger.info(f"🖱️ 坐标点击 Turnstile ({coords['cx']},{coords['cy']})")
                sb.cdp.gui_click_x_y(int(coords["cx"]), int(coords["cy"]))
                return True
        except Exception as e:
            logger.info(f"⚠️ 坐标点击失败: {e}")
    try:
        if hasattr(sb, "cdp") and hasattr(sb.cdp, "click_captcha"):
            logger.info("🖱️ 兜底调用cdp点击 ...")
            sb.cdp.click_captcha()
            return True
        logger.info("⚠️ 当前 SeleniumBase 版本无 sb.cdp.click_captcha")
    except Exception as e:
        logger.info(f"⚠️ click_captcha 出错: {e}")
    return False

def solve_turnstile(sb, timeout=90, tag="Turnstile", first_wait=8) -> bool:
    if turnstile_token(sb):
        return True

    deadline = time.time() + timeout
    next_click = time.time() + first_wait
    clicks = 0
    while time.time() < deadline:
        if turnstile_token(sb):
            logger.info(f"✅ {tag}已通过(已获取 token)")
            return True
        if time.time() >= next_click:
            clicks += 1
            logger.info(f"🖱️ 第 {clicks} 次点击 Turnstile 验证框...")
            click_turnstile(sb)
            next_click = time.time() + 10 + random.uniform(0, 3)
        time.sleep(2)
    ok = bool(turnstile_token(sb))
    logger.info(f"{'✅' if ok else '❌'} {tag}{'已通过' if ok else '未通过'}")
    return ok

def handle_turnstile(sb) -> bool:
    logger.info("🛡️ 处理 Turnstile 验证...")
    return solve_turnstile(sb, timeout=90, tag="Turnstile", first_wait=8)
    
# 获取当前出口ip
def get_current_ip(proxy_server: str = "") -> str:
    proxies = None
    if proxy_server:
        proxies = {"http": proxy_server, "https": proxy_server}
    response = requests.get("https://api.ip.sb/ip", proxies=proxies, timeout=15)
    response.raise_for_status()
    return response.text.strip()

# 时间格式化
def format_countdown(countdown_str: str) -> str:
    try:
        h, m, _ = countdown_str.split(':')
        h = int(h)
        m = int(m)
        if h > 0:
            return f"{h}h{m}min"
        else:
            return f"{m}min"
    except:
        return countdown_str

# 从文本中提取倒计时，兼容 "Renew in 04:12:33"、"04:12:33后可续期"、"4小时12分" 等格式
def extract_countdown(text: str):
    if not text:
        return None
    m = re.search(r"\b(\d{1,2}:\d{2}:\d{2})\b", text)
    if m:
        return m.group(1)
    m = re.search(r"(\d+)\s*小时\s*(?:(\d+)\s*分钟)?", text)
    if m:
        return f"{int(m.group(1)):02d}:{int(m.group(2) or 0):02d}:00"
    m = re.search(r"(\d+)\s*分钟", text)
    if m:
        return f"00:{int(m.group(1)):02d}:00"
    return None

# 归一化日期为 YYYY/MM/DD
def normalize_date(date_str: str) -> str:
    m = re.match(r"(\d{4})年(\d{1,2})月(\d{1,2})日", date_str)
    if m:
        return f"{m.group(1)}/{int(m.group(2)):02d}/{int(m.group(3)):02d}"
    parts = date_str.split('/')
    if len(parts) == 3:
        if len(parts[2]) == 4:   # MM/DD/YYYY
            return f"{parts[2]}/{int(parts[0]):02d}/{int(parts[1]):02d}"
        if len(parts[0]) == 4:   # YYYY/MM/DD
            return f"{parts[0]}/{int(parts[1]):02d}/{int(parts[2]):02d}"
    return date_str

DATE_RE = r"(\d{4}/\d{1,2}/\d{1,2}|\d{1,2}/\d{1,2}/\d{4})"

# 获取过期日期
DATE_RE = r"(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2}|\d{4}年\d{1,2}月\d{1,2}日)"
def extract_expiry_date(page_source: str) -> str:
    patterns = [
        r"[Ee]xpires\s*[:\-]?\s*" + DATE_RE,   # 优先匹配包含 "Expires" 的
        DATE_RE,                                # 兜底匹配
    ]
    
    for pattern in patterns:
        match = re.search(pattern, page_source)
        if match:
            # match.group(1) 现在能准确拿到完整的日期字符串
            return normalize_date(match.group(1))
            
    return None

# 优先从 DOM 的 st-meta 元素提取到期日期 (不依赖页面语言)
def get_expiry_from_dom(sb) -> str:
    for selector in ['span.st-meta', '.st-meta', '[class*="st-meta"]']:
        try:
            if sb.is_element_present(selector):
                match = re.search(DATE_RE, sb.get_text(selector))
                if match:
                    return normalize_date(match.group(1))
        except Exception:
            pass
    return None

# 提取失败时的现场诊断：dump 页面上所有疑似日期/到期相关元素
EXPIRY_DIAG_JS = """
var out = [];
out.push('URL: ' + location.href);
out.push('TITLE: ' + document.title);
var sels = '[class*="st-meta"], [class*="expir"], [class*="Expir"], [class*="renew"], [class*="Renew"]';
var els = document.querySelectorAll(sels);
out.push('matched elements: ' + els.length);
for (var i = 0; i < Math.min(els.length, 15); i++) {
    var e = els[i];
    var r = e.getBoundingClientRect();
    out.push('--- ' + e.tagName + ' class=' + (e.className || '') +
        ' vis=' + (r.width > 0 && r.height > 0) +
        ' text=' + (e.textContent || '').trim().slice(0, 200));
}
return out.join('\\n');
"""

def diag_expiry(sb):
    try:
        snap = sb.execute_script(EXPIRY_DIAG_JS)
    except Exception as e:
        snap = f"execute_script failed: {e}"
    for line in str(snap).splitlines():
        logger.info("   [expiry-diag] " + line)
    try:
        text = sb.get_page_text() or ""
        hits = re.findall(DATE_RE, text)
        logger.info(f"   [expiry-diag] page_text date-like matches: {hits[:10]}")
    except Exception as e:
        logger.info(f"   [expiry-diag] page_text scan failed: {e}")

# 检查续期结果：返回 (新到期日期, 新冷却倒计时)
def check_renewal_result(sb, selectors):
    try:
        page_text = sb.get_page_text() + "\n" + sb.get_page_source()
    except Exception:
        page_text = sb.get_page_source()
    new_expiry = get_expiry_from_dom(sb) or extract_expiry_date(page_text)
    new_countdown = None
    for selector in selectors:
        try:
            if sb.is_element_visible(selector):
                new_countdown = extract_countdown(sb.get_text(selector) or "")
                if new_countdown:
                    break
        except Exception:
            pass
    if not new_countdown:
        # 兜底：页面文本中"冷却/Renew"关键词附近的时间
        m2 = re.search(
            r"(?:Renewal cooldown|Renew in|冷却|后可续期)[^\d]{0,20}"
            r"(\d{1,2}:\d{2}:\d{2}|\d+\s*小时\s*\d*\s*分钟?)",
            page_text, re.I)
        if m2:
            new_countdown = extract_countdown(m2.group(1))
    return new_expiry, new_countdown

# 续期失败时 dump 弹窗/报错信息
RENEW_DIAG_JS = """
var out = [];
var dlgs = document.querySelectorAll('div[role="dialog"], [class*="modal"], [class*="Modal"]');
out.push('dialogs: ' + dlgs.length);
for (var i = 0; i < Math.min(dlgs.length, 5); i++) {
    out.push('--- dialog ' + i + ': ' + (dlgs[i].textContent || '').trim().slice(0, 300));
}
var errs = document.querySelectorAll('[class*="alert"], [class*="error"], [class*="Error"], [class*="toast"], [class*="Toast"], [class*="swal"]');
out.push('alerts/errors: ' + errs.length);
for (var j = 0; j < Math.min(errs.length, 8); j++) {
    var r = errs[j].getBoundingClientRect();
    if (r.width > 0 && r.height > 0) {
        out.push('--- ' + errs[j].className + ': ' + (errs[j].textContent || '').trim().slice(0, 200));
    }
}
return out.join('\\n');
"""

def diag_renew(sb):
    try:
        snap = sb.execute_script(RENEW_DIAG_JS)
    except Exception as e:
        snap = f"execute_script failed: {e}"
    for line in str(snap).splitlines():
        logger.info("   [renew-diag] " + line)

# 解析账号列表：只读 ACCOUNTS (JSON数组), 格式 [{"email":"..","password":".."}, ...]
def parse_accounts():
    accounts = []
    seen = set()
    raw = os.environ.get("ACCOUNTS", "").strip()
    if raw:
        try:
            data = json.loads(raw)
            for a in data:
                if not isinstance(a, dict):
                    continue
                e, p = str(a.get("email", "")).strip(), str(a.get("password", ""))
                if e and p and e.lower() not in seen:
                    seen.add(e.lower())
                    accounts.append((e, p))
        except Exception as e:
            logger.info(f"⚠️ ACCOUNTS JSON 解析失败: {e}")
    return accounts

def mask_email(email: str) -> str:
    if "@" in email:
        name, domain = email.split("@", 1)
        return f"{name[:2]}****@{domain}" if len(name) > 2 else f"{name}****@{domain}"
    return email[:2] + "****" if len(email) > 2 else "****"

# 主流程
def main():
    accounts = parse_accounts()
    if not accounts:
        logger.info("ℹ️ 无可用账号，脚本终止。")
        return

    logger.info(f"📋 共 {len(accounts)} 个账号，间隔 {ACCOUNT_INTERVAL}s")
    for idx, (email, password) in enumerate(accounts):
        global EMAIL, PASSWORD
        EMAIL, PASSWORD = email, password
        logger.info("#" * 25)
        logger.info(f"   账号 {idx + 1}/{len(accounts)}: {mask_email(email)}")
        logger.info("#" * 25)
        try:
            run_account()
        except Exception as e:
            logger.info(f"❌ 账号 {mask_email(email)} 执行异常: {type(e).__name__}: {e}")
        if idx < len(accounts) - 1:
            logger.info(f"⏳ 等待 {ACCOUNT_INTERVAL} 秒后执行下一个账号...")
            time.sleep(ACCOUNT_INTERVAL)
    logger.info("🏁 全部账号执行完毕")

def run_account():
    logger.info("#" * 25)
    logger.info("   Bot-hosting 自动续期")
    logger.info("#" * 25)

    IS_PROXY = os.environ.get("IS_PROXY", "false").lower() == "true"
    PROXY_SERVER = os.environ.get("PROXY_SERVER", "").strip() or "http://127.0.0.1:1080"
    HEADLESS = os.environ.get("HEADLESS", "false").lower() == "true" 

    chrome_bin = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        ".venv", "Lib", "site-packages", "seleniumbase", "drivers",
        "chrome-win64", "chrome.exe",
    )
    sb_kwargs = {"uc": True, "headless": HEADLESS, "locale_code": "en-US"}
    if os.path.exists(chrome_bin):
        sb_kwargs["binary_location"] = chrome_bin

    if IS_PROXY:
        logger.info(f"🔗 挂载代理: {PROXY_SERVER}")
        sb_kwargs["proxy"] = PROXY_SERVER
    else:
        logger.info("🍭 未使用代理，直连访问")

    with SB(**sb_kwargs) as sb:
        try:
            ip = get_current_ip(PROXY_SERVER if IS_PROXY else "")
            logger.info(f"📍 当前出口IP: {ip}")
        except Exception as e:
            logger.info(f"⚠️ 获取出口 IP 失败: {e}")

        login_ok = False

        # 账号密码登录（密码不过期，唯一登录方式；整段兜异常，失败只标记 login_ok=False 走统一失败通知）
        if EMAIL and PASSWORD:
            logger.info("🚀 启动浏览器...")
            try:
                logger.info(f"🌐 访问 {BASE_URL}/login")
                sb.open(f"{BASE_URL}/login")
                sb.wait_for_ready_state_complete()
                sb.sleep(3)
                sb.click('button[type="submit"]') # 点击 Continue with email 按钮
                sb.sleep(12)  # 等待页面加载
                logger.info(f"📧 填写邮箱...")
                sb.input('input[type="email"]', EMAIL)
                sb.sleep(1)
                logger.info(f"🔑 填写密码...")
                sb.input('input[type="password"]', PASSWORD)
                sb.sleep(3)

                if wait_turnstile_present(sb):
                    if not handle_turnstile(sb):
                        logger.info("❌ 登录界面的 Turnstile 验证失败，尝试兜底点击...")
                        try:
                            sb.cdp.click_captcha()  # 再次尝试点击 Turnstile 验证
                            sb.sleep(4)
                        except Exception as e:
                            logger.info(f"⚠️ 兜底点击失败: {e}")
                        # sb.save_screenshot("turnstile_failed.png")
                else:
                    logger.info("ℹ️ 未检测到 Turnstile")
                sb.sleep(1)
                sb.click('button[type="submit"]') # 点击登录按钮
                logger.info("🖱️ 提交登录按钮")
                sb.sleep(6)  # 等待页面加载
                sb.wait_for_ready_state_complete()
                sb.open(f"{BASE_URL}/dash/billings")
                sb.wait_for_ready_state_complete()
                sb.sleep(3)
                current_url = sb.get_current_url()
                current_title = sb.get_title()
                logger.info(f"📝 当前URL: {current_url}, Title: {current_title}")

                if "/dash/billings" in current_url and "/login" not in current_url and "error=" not in current_url:
                    login_ok = True
                    logger.info("✅ Password 登录成功,当前已到达账单页")
                else:
                    logger.info(f"❌ Password 登录后仍未到达账单页，当前URL: {current_url}")
            except Exception as e:
                    logger.info(f"❌ Password 登录过程异常: {type(e).__name__}: {str(e)[:150]}")

        if not login_ok:
            send_telegram_message(format_notification("❌ 登录失败", error="Password 登录失败"))
            return

        # 提取当前到期日期
        sb.sleep(3)
        try:
            page_source = sb.get_page_text() + "\n" + sb.get_page_source()
        except Exception:
            page_source = sb.get_page_source()
        current_expiry = get_expiry_from_dom(sb) or extract_expiry_date(page_source)
        if current_expiry:
            logger.info(f"📅 当前到期日期: {current_expiry}")
        else:
            logger.info("⚠️ 未能提取当前到期日期")
            diag_expiry(sb)

        # 寻找外部续期按钮（兼容中英文：按 class 定位，文本+title 做关键词匹配）
        outer_renew_selector = None
        countdown_text = None
        possible_selectors = [
            '[class*="btn btn-primary btn-sm"]',
            'button.btn-primary.btn-sm',
            'button:contains("Renew free plan")',
            'button:contains("续期")',
        ]
        renew_keywords = ("renew", "续期", "延长")

        for selector in possible_selectors:
            try:
                if not sb.is_element_visible(selector):
                    continue
                button_text = sb.get_text(selector) or ""
                # 倒计时只从可见文本提取，title 里的 "延长 4 天" 不是冷却时间
                countdown_text = extract_countdown(button_text)
                if countdown_text:
                    logger.info(f"⏳ 续期冷却中, 未到续期时间: '{button_text.strip()}'")
                    break
                # 关键词匹配时带上 title（如 "将你的 Free 套餐延长 4 天"）
                try:
                    title = sb.get_attribute(selector, "title") or ""
                except Exception:
                    title = ""
                haystack = f"{button_text} {title}".lower()
                if any(k in haystack for k in renew_keywords):
                    outer_renew_selector = selector
                    logger.info(f"✅ 续期按钮可用: '{(button_text + ' ' + title).strip()}'")
                    break
            except Exception:
                pass

        # 点击外部续期按钮等待弹窗
        if outer_renew_selector:
            logger.info("🔄 点击外部续期按钮，等待验证窗口...")
            try:
                sb.sleep(2)
                sb.click(outer_renew_selector)
                sb.sleep(15)  # 等待模态框加载，可能因网络因素加载慢
            except Exception as e:
                logger.info(f"❌ 点击外部按钮失败: {e}")
                send_telegram_message(format_notification("❌ 续期失败", error="点击外部续期按钮出错"))
                return

            # 处理弹窗中的 Turnstile
            turnstile_passed = True  # 未检测到 Turnstile 时视为无需验证
            if wait_turnstile_present(sb):
                turnstile_passed = handle_turnstile(sb)
                if not turnstile_passed:
                    logger.info("❌ Turnstile 验证失败，尝试兜底点击...")
                    try:
                        sb.cdp.click_captcha()  # 再次尝试点击 Turnstile 验证
                        sb.sleep(4)
                        turnstile_passed = bool(turnstile_token(sb))
                    except Exception as e:
                        logger.info(f"⚠️ 兜底点击失败: {e}")
                    # sb.save_screenshot("turnstile_failed.png")
            else:
                logger.info("ℹ️ 未检测到 Turnstile")

            if not turnstile_passed:
                logger.info("❌ Turnstile 验证最终未通过，脚本退出")
                send_telegram_message(format_notification("❌ 续期失败", error="Turnstile 验证未通过"))
                return

            # 点击续期按钮
            logger.info("⏳ 等待续期按钮可用并点击...")
            time.sleep(5) 

            try:
                selector = 'div[role="dialog"] button.btn-primary' 
                sb.click(selector, timeout=8)
                logger.info("✅ 已点击续期按钮")
            except Exception as e:
                logger.info(f"续期按钮点击失败: {e}")

            # 轮询等待续期生效（最多 90 秒，每 5 秒检查一次）
            logger.info("⏳ 等待续期结果（最多 90 秒）...")
            new_expiry = new_countdown = None
            renewed = False
            deadline = time.time() + 90
            while time.time() < deadline:
                sb.sleep(5)
                new_expiry, new_countdown = check_renewal_result(sb, possible_selectors)
                renewed = bool(new_countdown) or (new_expiry is not None and new_expiry != current_expiry)
                if renewed:
                    break
                logger.info(f"   ...仍在等待 ({int(90 - (deadline - time.time()))}s)")

            if not renewed:
                # 轮询超时：刷新页面再查一次兜底
                logger.info("⏳ 轮询超时，刷新页面再确认一次...")
                try:
                    sb.refresh()
                    sb.wait_for_ready_state_complete()
                    sb.sleep(3)
                    new_expiry, new_countdown = check_renewal_result(sb, possible_selectors)
                    renewed = bool(new_countdown) or (new_expiry is not None and new_expiry != current_expiry)
                except Exception as e:
                    logger.info(f"⚠️ 兜底刷新失败: {e}")

            if not renewed:
                diag_renew(sb)

            if new_countdown:
                logger.info(f"✅ 续期成功！新的倒计时: {new_countdown}")
                if new_expiry:
                    logger.info(f"📅 新的到期日期: {new_expiry}")
                send_telegram_message(
                    format_notification(
                        "✅ 续期成功",
                        extra=f"⏱️ 可续期时间: {format_countdown(new_countdown)}后",
                        expiry_date=new_expiry or "（未获取到）"
                    )
                )
            else:
                if new_expiry and new_expiry != current_expiry:
                    logger.info(f"✅ 续期成功，到期日期已更新为: {new_expiry}")
                    send_telegram_message(
                        format_notification(
                            "✅ 续期成功",
                            extra="到期日期已更新",
                            expiry_date=new_expiry
                        )
                    )
                else:
                    logger.info("⚠️ 续期结果未知，到期日期未变化，请手动检查")
                    send_telegram_message(
                        format_notification(
                            "⚠️ 续期可能未成功",
                            extra="请登录后台检查",
                            expiry_date=current_expiry or "（未获取到）"
                        )
                    )

        else:
            if countdown_text:
                friendly = format_countdown(countdown_text)
                logger.info(f"⏳ 未到续期时间，倒计时: {countdown_text} ({friendly})")
                send_telegram_message(
                    format_notification(
                        "⏳ 未到续期时间",
                        extra=f"⏱️ 可续期时间: {friendly}后",
                        expiry_date=current_expiry or "（未获取到）"
                    )
                )
            else:
                logger.info("ℹ️ 未找到续期按钮或倒计时，状态未知")
                send_telegram_message(
                    format_notification(
                        "ℹ️ 无需续期",
                        extra="当前状态未知，请手动检查",
                        expiry_date=current_expiry or "（未获取到）"
                    )
                )

        logger.info("🏁 脚本执行完毕")

if __name__ == "__main__":
    main()
