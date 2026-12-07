#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bot-hosting.net 站点适配器"""

import re, time
from core import *

SITE_NAME = "Bot-hosting"
BASE_URL = "https://bot-hosting.net"
LOGIN_URL = f"{BASE_URL}/login"
BILLING_URL = f"{BASE_URL}/dash/billings"

RENEW_BUTTON_SELECTORS = [
    '[class*="btn btn-primary btn-sm"]',
    'button.btn-primary.btn-sm',
    'button:contains("Renew free plan")',
    'button:contains("续期")',
]
RENEW_KEYWORDS = ("renew", "续期", "延长")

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
        m2 = re.search(
            r"(?:Renewal cooldown|Renew in|冷却|后可续期)[^\d]{0,20}"
            r"(\d{1,2}:\d{2}:\d{2}|\d+\s*小时\s*\d*\s*分钟?)",
            page_text, re.I)
        if m2:
            new_countdown = extract_countdown(m2.group(1))
    return new_expiry, new_countdown

def login(sb, acct) -> bool:
    email = acct.get("email") or acct.get("username") or ""
    password = acct.get("password", "")
    logger.info(f"🌐 访问 {LOGIN_URL}")
    sb.open(LOGIN_URL)
    sb.wait_for_ready_state_complete()
    sb.sleep(3)
    sb.click('button[type="submit"]')  # Continue with email
    sb.sleep(12)
    logger.info("📧 填写账号...")
    sb.input('input[type="email"]', email)
    sb.sleep(1)
    logger.info("🔑 填写密码...")
    sb.input('input[type="password"]', password)
    sb.sleep(3)

    if wait_turnstile_present(sb):
        if not handle_turnstile(sb):
            logger.info("❌ 登录界面的 Turnstile 验证失败，尝试兜底点击...")
            try:
                sb.cdp.click_captcha()
                sb.sleep(4)
            except Exception as e:
                logger.info(f"⚠️ 兜底点击失败: {e}")
    else:
        logger.info("ℹ️ 未检测到 Turnstile")
    sb.sleep(1)
    sb.click('button[type="submit"]')
    logger.info("🖱️ 提交登录按钮")
    sb.sleep(6)
    sb.wait_for_ready_state_complete()
    sb.open(BILLING_URL)
    sb.wait_for_ready_state_complete()
    sb.sleep(3)
    current_url = sb.get_current_url()
    logger.info(f"📝 当前URL: {current_url}, Title: {sb.get_title()}")
    return "/dash/billings" in current_url and "/login" not in current_url and "error=" not in current_url

def renew_flow(sb, acct):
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

    outer_renew_selector = None
    countdown_text = None
    for selector in RENEW_BUTTON_SELECTORS:
        try:
            if not sb.is_element_visible(selector):
                continue
            button_text = sb.get_text(selector) or ""
            countdown_text = extract_countdown(button_text)
            if countdown_text:
                logger.info(f"⏳ 续期冷却中, 未到续期时间: '{button_text.strip()}'")
                break
            try:
                title = sb.get_attribute(selector, "title") or ""
            except Exception:
                title = ""
            haystack = f"{button_text} {title}".lower()
            if any(k in haystack for k in RENEW_KEYWORDS):
                outer_renew_selector = selector
                logger.info(f"✅ 续期按钮可用: '{(button_text + ' ' + title).strip()}'")
                break
        except Exception:
            pass

    if not outer_renew_selector:
        if countdown_text:
            friendly = format_countdown(countdown_text)
            logger.info(f"⏳ 未到续期时间，倒计时: {countdown_text} ({friendly})")
            notify(SITE_NAME, acct, "⏳ 未到续期时间",
                   extra=f"⏱️ 可续期时间: {friendly}后",
                   expiry=current_expiry or "（未获取到）")
        else:
            logger.info("ℹ️ 未找到续期按钮或倒计时，状态未知")
            notify(SITE_NAME, acct, "ℹ️ 无需续期",
                   extra="当前状态未知，请手动检查",
                   expiry=current_expiry or "（未获取到）")
        return

    logger.info("🔄 点击外部续期按钮，等待验证窗口...")
    try:
        sb.sleep(2)
        sb.click(outer_renew_selector)
        sb.sleep(15)
    except Exception as e:
        logger.info(f"❌ 点击外部按钮失败: {e}")
        notify(SITE_NAME, acct, "❌ 续期失败", error="点击外部续期按钮出错",
               expiry=current_expiry or "")
        return

    turnstile_passed = True
    if wait_turnstile_present(sb):
        turnstile_passed = handle_turnstile(sb)
        if not turnstile_passed:
            logger.info("❌ Turnstile 验证失败，尝试兜底点击...")
            try:
                sb.cdp.click_captcha()
                sb.sleep(4)
                turnstile_passed = bool(turnstile_token(sb))
            except Exception as e:
                logger.info(f"⚠️ 兜底点击失败: {e}")
    else:
        logger.info("ℹ️ 未检测到 Turnstile")

    if not turnstile_passed:
        logger.info("❌ Turnstile 验证最终未通过，脚本退出")
        notify(SITE_NAME, acct, "❌ 续期失败", error="Turnstile 验证未通过",
               expiry=current_expiry or "")
        return

    logger.info("⏳ 等待续期按钮可用并点击...")
    time.sleep(5)
    try:
        sb.click('div[role="dialog"] button.btn-primary', timeout=8)
        logger.info("✅ 已点击续期按钮")
    except Exception as e:
        logger.info(f"续期按钮点击失败: {e}")

    logger.info("⏳ 等待续期结果（最多 90 秒）...")
    new_expiry = new_countdown = None
    renewed = False
    deadline = time.time() + 90
    while time.time() < deadline:
        sb.sleep(5)
        new_expiry, new_countdown = check_renewal_result(sb, RENEW_BUTTON_SELECTORS)
        renewed = bool(new_countdown) or (new_expiry is not None and new_expiry != current_expiry)
        if renewed:
            break
        logger.info(f"   ...仍在等待 ({int(90 - (deadline - time.time()))}s)")

    if not renewed:
        logger.info("⏳ 轮询超时，刷新页面再确认一次...")
        try:
            sb.refresh()
            sb.wait_for_ready_state_complete()
            sb.sleep(3)
            new_expiry, new_countdown = check_renewal_result(sb, RENEW_BUTTON_SELECTORS)
            renewed = bool(new_countdown) or (new_expiry is not None and new_expiry != current_expiry)
        except Exception as e:
            logger.info(f"⚠️ 兜底刷新失败: {e}")

    if not renewed:
        diag_renew(sb)

    if new_countdown:
        logger.info(f"✅ 续期成功！新的倒计时: {new_countdown}")
        if new_expiry:
            logger.info(f"📅 新的到期日期: {new_expiry}")
        notify(SITE_NAME, acct, "✅ 续期成功",
               extra=f"⏱️ 可续期时间: {format_countdown(new_countdown)}后",
               expiry=new_expiry or "（未获取到）")
    elif new_expiry and new_expiry != current_expiry:
        logger.info(f"✅ 续期成功，到期日期已更新为: {new_expiry}")
        notify(SITE_NAME, acct, "✅ 续期成功",
               extra="到期日期已更新",
               expiry=new_expiry)
    else:
        logger.info("⚠️ 续期结果未知，到期日期未变化，请手动检查")
        notify(SITE_NAME, acct, "⚠️ 续期可能未成功",
               extra="请登录后台检查",
               expiry=current_expiry or "（未获取到）")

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
