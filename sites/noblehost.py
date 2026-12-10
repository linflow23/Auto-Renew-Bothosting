#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""noblehost.cc (game.noblehost.cc) 站点适配器"""

import os, re, time
from core import *

SITE_NAME = "NobleHost"
BASE = "https://game.noblehost.cc"
LOGIN_URL = f"{BASE}/login"

# 只在剩余时间 <= 该值(小时)时才执行续期, 默认最后 24 小时
RENEW_WITHIN_HOURS = float(os.environ.get("RENEW_WITHIN_HOURS", "24") or 24)

def parse_badge_hours(text):
    """解析倒计时徽章 '6d 23h 51m' / '23h 59m' / '59m' 为剩余小时数"""
    if not text:
        return None
    d = re.search(r"(\d+)\s*d", text)
    h = re.search(r"(\d+)\s*h", text)
    m = re.search(r"(\d+)\s*m", text)
    if not (d or h or m):
        return None
    return (int(d.group(1)) if d else 0) * 24 + (int(h.group(1)) if h else 0) + (int(m.group(1)) if m else 0) / 60

TS_DEBUG_JS = """
var out = [];
var el = document.querySelector('#turnstile-renew-server');
out.push('tsContainer=' + (el ? el.innerHTML.slice(0, 900) : 'none'));
out.push('typeofTurnstile=' + typeof window.turnstile);
var ifr = document.querySelectorAll('iframe');
out.push('iframes=' + ifr.length);
for (var i = 0; i < ifr.length; i++) out.push('  iframe[' + i + '] ' + (ifr[i].src || '(no src)').slice(0, 140));
try {
    var res = performance.getEntriesByType('resource').filter(function (r) { return /cloudflare|turnstile|challenge/i.test(r.name); });
    out.push('cfResources=' + res.length);
    for (var j = 0; j < res.length && j < 10; j++) out.push('  ' + res[j].name.slice(0, 110) + ' dur=' + Math.round(res[j].duration) + 'ms size=' + res[j].transferSize);
} catch (e) { out.push('perfErr=' + e); }
var inp = document.querySelector('input[name="cf-turnstile-response"]');
out.push('tokenInput=' + (inp ? (inp.value ? 'HAS_VALUE len=' + inp.value.length : 'empty') : 'none'));
return out.join('\\n');
"""

def dump_ts_debug(sb, tag="ts-debug"):
    snap = js(sb, TS_DEBUG_JS, "")
    for line in str(snap).splitlines():
        logger.info(f"   [{tag}] " + line)

IFRAME_PRESENT_JS = "return !!document.querySelector('iframe[src*=\"challenges.cloudflare\"], iframe[src*=\"turnstile\"]');"
TURNSTILE_RESET_JS = "try { if (window.turnstile && turnstile.reset) { turnstile.reset(); return 'reset-ok'; } return 'no-api'; } catch(e) { return 'err:' + e; }"

# 续期成功提示（toast/alert 中含 renew/success 的可见文本）
SUCCESS_TOAST_JS = """
var els = document.querySelectorAll('[class*="toast"], [class*="alert"], [class*="success"], [class*="notification"], [role="alert"]');
for (var i = 0; i < els.length; i++) {
    var r = els[i].getBoundingClientRect();
    var t = (els[i].textContent || '').trim();
    if (r.width > 0 && r.height > 0 && t && /renew|success|extended/i.test(t)) return t.slice(0, 200);
}
return '';
"""

def confirm_renewed(sb, countdown_before, button_index, toast_before):
    """二次确认续期是否生效: 倒计时变化 或 出现成功 toast。
    返回 (是否成功, 说明文本)"""
    sb.sleep(3)
    now = get_countdown(sb, button_index)
    if now and now != countdown_before:
        return True, f"倒计时已重置 {countdown_before} -> {now}"
    toast = js(sb, SUCCESS_TOAST_JS, "")
    if toast and toast != toast_before:
        return True, f"成功提示: {toast}"
    return False, now or countdown_before or "未知"

def login(sb, acct) -> bool:
    username = acct.get("email") or acct.get("username") or ""
    password = acct.get("password", "")
    logger.info(f"🌐 访问 {LOGIN_URL}")
    sb.open(LOGIN_URL)
    sb.wait_for_ready_state_complete()
    sb.sleep(4)
    sb.input('#username', username)
    sb.input('#password', password)
    if wait_turnstile_present(sb, timeout=5):
        logger.info("🛡️ 登录 Turnstile 验证...")
        if not handle_turnstile(sb):
            logger.info("❌ Turnstile 未通过")
            return False
    for sel in ['button[type="submit"]', 'button:contains("Sign In")', 'button:contains("Login")']:
        try:
            if sb.is_element_visible(sel):
                sb.click(sel)
                break
        except Exception:
            pass
    sb.sleep(10)
    sb.wait_for_ready_state_complete()
    url = sb.get_current_url()
    logger.info(f"📝 登录后URL: {url}")
    return "/login" not in url

def get_countdown(sb, button_index=None):
    """读取 Renew 按钮所属服务器的到期倒计时徽章。"""
    if button_index is not None:
        targets = js(sb, RENEW_TARGETS_JS, {"targets": []}).get("targets", [])
        for target in targets:
            if target["index"] == button_index:
                return target["countdown"]
        return None

    return js(sb, """
        var root = document.getElementById('my-servers');
        if (!root) return null;
        var badges = root.querySelectorAll('.status-badge, [title*="Expiration"], [title*="expir"]');
        for (var i = 0; i < badges.length; i++) {
            var t = (badges[i].textContent || '').trim();
            if (/\\d+\\s*[dhms]/i.test(t) || /expir/i.test(badges[i].title || '')) return t;
        }
        var all = root.querySelectorAll('span, div, td');
        for (var j = 0; j < all.length; j++) {
            var tx = (all[j].textContent || '').trim();
            if (/^\\d+[dhms]\\s+\\d+[dhms]/i.test(tx)) return tx;
        }
        return null;
    """, None)

RENEW_TARGETS_JS = """
var root = document.getElementById('my-servers');
if (!root) return {buttonCount: 0, targets: []};
function isVisible(el) {
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
}
function isRenew(el) {
    return /renew/i.test((el.textContent || '').trim());
}
function countdownIn(card) {
    var badges = card.querySelectorAll('.status-badge, [title*="Expiration"], [title*="expir"]');
    for (var i = 0; i < badges.length; i++) {
        var text = (badges[i].textContent || '').trim();
        if (/\\d+\\s*[dhms]/i.test(text) || /expir/i.test(badges[i].title || '')) return text;
    }
    var all = card.querySelectorAll('span, div, td');
    for (var j = 0; j < all.length; j++) {
        var value = (all[j].textContent || '').trim();
        if (/^\\d+[dhms]\\s+\\d+[dhms]/i.test(value)) return value;
    }
    return null;
}
var buttons = Array.from(root.querySelectorAll('button')).filter(function (button) {
    return isVisible(button) && isRenew(button);
});
var targets = [];
for (var index = 0; index < buttons.length; index++) {
    var card = buttons[index].parentElement;
    while (card && card !== root) {
        var cardButtons = Array.from(card.querySelectorAll('button')).filter(isRenew);
        if (cardButtons.length === 1) {
            var countdown = countdownIn(card);
            if (countdown) {
                targets.push({index: index, countdown: countdown});
                break;
            }
        }
        card = card.parentElement;
    }
}
return {buttonCount: buttons.length, targets: targets};
"""

def get_renew_targets(sb):
    return js(sb, RENEW_TARGETS_JS, {"buttonCount": 0, "targets": []})

def click_renew(sb, button_index):
    """点击指定 Renew 按钮；优先可信点击，失败时只对该按钮 JS 兜底。"""
    marked = js(sb, f"""
        var root = document.getElementById('my-servers');
        if (!root) return 'no-root';
        var btns = Array.from(root.querySelectorAll('button')).filter(function (button) {{
            var r = button.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && /renew/i.test((button.textContent || '').trim());
        }});
        if (!btns[{button_index}]) return 'not-found';
        btns[{button_index}].setAttribute('data-noblehost-renew-target', 'true');
        return 'marked';
    """, "")
    if marked != "marked":
        return marked

    selector = '#my-servers button[data-noblehost-renew-target="true"]'
    try:
        sb.scroll_into_view(selector)
        sb.sleep(1)
        sb.click(selector, timeout=5)
        return f"real-click: button[{button_index}]"
    except Exception as e:
        logger.info(f"   real-click button[{button_index}] 失败: {type(e).__name__}")
        return js(sb, """
            var button = document.querySelector('#my-servers button[data-noblehost-renew-target="true"]');
            if (!button) return 'not-found';
            button.click();
            return 'js-click: ' + button.textContent.trim();
        """, "")
    finally:
        js(sb, """
            var button = document.querySelector('#my-servers button[data-noblehost-renew-target="true"]');
            if (button) button.removeAttribute('data-noblehost-renew-target');
        """, "")

def renew_one(sb, button_index, countdown_before):
    logger.info(f"🔄 点击第 {button_index + 1} 台服务器的 Renew 按钮...")
    toast_before = js(sb, SUCCESS_TOAST_JS, "")
    result = click_renew(sb, button_index)
    logger.info(f"   Renew 点击结果: {result}")
    if result in ("no-root", "not-found"):
        return False, countdown_before

    # 弹窗 Turnstile: CF challenge 可能卡住不注入 iframe, 等 iframe/token;
    # 60s/100s 两次无响应则 reset 强制重试
    for i in range(24):
        sb.sleep(5)
        if js(sb, IFRAME_PRESENT_JS, False):
            break
        if turnstile_token(sb):
            break
        if i in (11, 17):
            r = js(sb, TURNSTILE_RESET_JS, "")
            logger.info(f"   [renew-ts] turnstile.reset -> {r}")
    sb.wait_for_ready_state_complete()
    dump_ts_debug(sb, "after-renew-click")

    # 弹窗内 Turnstile 验证(通过后站点自动提交, 无需确认按钮)
    # 注意: token 读不到不代表失败——弹窗可能已关闭(续期完成后 input 被移除), 统一走下面的结果确认
    if wait_turnstile_present(sb, timeout=8):
        logger.info("🛡️ 弹窗 Turnstile 验证...")
        if not handle_turnstile(sb):
            logger.info("❌ Turnstile token 未获取到, 继续轮询确认实际结果...")
            dump_ts_debug(sb, "turnstile-fail")
    else:
        logger.info("ℹ️ 弹窗未检测到 Turnstile")

    # 轮询等待倒计时变化/重置（最多 60 秒）
    deadline = time.time() + 60
    renewed = False
    last_countdown = countdown_before
    while time.time() < deadline:
        sb.sleep(5)
        now = get_countdown(sb, button_index)
        if now:
            last_countdown = now
        if now and now != countdown_before:
            renewed = True
            logger.info(f"✅ 续期成功! 新倒计时: {now}")
            break
        toast = js(sb, SUCCESS_TOAST_JS, "")
        if toast and toast != toast_before:
            renewed = True
            logger.info(f"✅ 续期成功! 提示: {toast}")
            break
    if not renewed:
        # 轮询超时或 Turnstile 未取到 token: 检查成功 toast + 最终倒计时
        ok2, detail = confirm_renewed(sb, countdown_before, button_index, toast_before)
        renewed = ok2
        last_countdown = get_countdown(sb, button_index) or last_countdown
        logger.info(f"   二次确认: {'✅ ' + detail if ok2 else '❌ ' + detail}")

    if not renewed:
        diag_renew(sb)
    return renewed, last_countdown

def renew_flow(sb, acct):
    sb.sleep(3)
    info = get_renew_targets(sb)
    targets = info.get("targets", [])
    unpaired = info.get("buttonCount", 0) - len(targets)
    logger.info(f"🔎 找到 {info.get('buttonCount', 0)} 个 Renew 按钮，{len(targets)} 个可对应到服务器倒计时")
    if not targets:
        logger.info("⚠️ 未找到可识别的服务器续期按钮/倒计时")
        diag_renew(sb)
        notify(SITE_NAME, acct, "⚠️ 状态未知", error="未找到可识别的 Renew 按钮和到期倒计时")
        return

    due_targets = []
    not_due = []
    for target in targets:
        countdown = target["countdown"]
        hours_left = parse_badge_hours(countdown)
        if hours_left is not None and hours_left > RENEW_WITHIN_HOURS:
            not_due.append(countdown)
            logger.info(f"⏳ 第 {target['index'] + 1} 台剩余 {countdown} (~{hours_left:.1f}h)，未到续期窗口")
        else:
            due_targets.append(target)

    if not due_targets:
        countdowns = "、".join(not_due)
        if unpaired:
            notify(SITE_NAME, acct, "⚠️ 状态不完整",
                   extra=f"可识别服务器均未到续期窗口，但另有 {unpaired} 个按钮无法匹配到倒计时",
                   expiry=countdowns)
        else:
            notify(SITE_NAME, acct, "⏳ 未到续期窗口",
                   extra=f"所有可识别服务器剩余时间均超过 {RENEW_WITHIN_HOURS}h",
                   expiry=countdowns)
        return

    # 从后往前处理，避免前面的按钮因页面更新而改变后续按钮索引。
    successes = []
    failures = []
    for target in sorted(due_targets, key=lambda item: item["index"], reverse=True):
        index = target["index"]
        ok, countdown = renew_one(sb, index, target["countdown"])
        if ok:
            successes.append(countdown)
        else:
            failures.append(countdown)

    if successes and not failures and not unpaired:
        notify(SITE_NAME, acct, "✅ 续期成功",
               extra=f"已续期 {len(successes)} 台服务器（每台续期 7 天）",
               expiry="、".join(successes))
    elif successes:
        notify(SITE_NAME, acct, "⚠️ 部分续期成功",
               extra=f"成功 {len(successes)} 台，失败 {len(failures)} 台"
                     + (f"，另有 {unpaired} 个按钮无法匹配到倒计时" if unpaired else "，请检查失败项"),
               expiry="、".join(successes + failures))
    else:
        notify(SITE_NAME, acct, "⚠️ 续期可能未成功",
               extra=f"{len(failures)} 台续期失败，请登录后台检查"
                     + (f"；另有 {unpaired} 个按钮无法匹配到倒计时" if unpaired else ""),
               expiry="、".join(failures))
    logger.info("🏁 执行完毕")

def logout(sb):
    logger.info("🚪 执行登出...")
    try:
        generic_logout(sb, SITE_NAME)
    except Exception as e:
        logger.info(f"⚠️ 登出异常: {e}")

def run(sb, acct):
    """完整流程: 登录 -> 续期 -> 登出(无论成败)"""
    logger.info("#" * 25)
    logger.info(f"   {SITE_NAME} 自动续期")
    logger.info("#" * 25)
    try:
        ok = login(sb, acct)
        if not ok:
            logger.info("🔁 登录失败，重试一次...")
            sb.open(LOGIN_URL)
            sb.sleep(3)
            ok = login(sb, acct)
        if not ok:
            notify(SITE_NAME, acct, "❌ 登录失败", error="登录失败")
            return
        renew_flow(sb, acct)
    finally:
        logout(sb)
