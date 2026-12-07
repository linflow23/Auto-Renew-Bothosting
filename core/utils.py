#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用文本/日期工具、续期诊断、通用登出"""

import re
from loguru import logger
from .browser import js

# ---------- 文本/日期 ----------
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

def format_countdown(countdown_str: str) -> str:
    try:
        h, m, _ = countdown_str.split(':')
        h, m = int(h), int(m)
        return f"{h}h{m}min" if h > 0 else f"{m}min"
    except Exception:
        return countdown_str

def normalize_date(date_str: str) -> str:
    m = re.match(r"(\d{4})年(\d{1,2})月(\d{1,2})日", date_str)
    if m:
        return f"{m.group(1)}/{int(m.group(2)):02d}/{int(m.group(3)):02d}"
    parts = date_str.split('/')
    if len(parts) == 3:
        if len(parts[2]) == 4:
            return f"{parts[2]}/{int(parts[0]):02d}/{int(parts[1]):02d}"
        if len(parts[0]) == 4:
            return f"{parts[0]}/{int(parts[1]):02d}/{int(parts[2]):02d}"
    return date_str

DATE_RE = r"(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2}|\d{4}年\d{1,2}月\d{1,2}日)"

def extract_expiry_date(page_source: str):
    for pattern in [r"[Ee]xpires\s*[:\-]?\s*" + DATE_RE, DATE_RE]:
        match = re.search(pattern, page_source)
        if match:
            return normalize_date(match.group(1))
    return None

# ---------- 续期失败诊断 ----------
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

# ---------- 通用登出 ----------
LOGOUT_JS = """
var keywords = ['logout', 'log out', 'sign out', '退出登录', '登出', '注销'];
var els = document.querySelectorAll('a, button, [role="button"], li, [class*="logout" i], [id*="logout" i], [onclick]');
for (var i = 0; i < els.length; i++) {
    var el = els[i];
    var rr = el.getBoundingClientRect();
    if (!(rr.width > 0 && rr.height > 0)) continue;
    var cls = ((el.className || '') + ' ' + (el.id || '') + ' ' + (el.getAttribute('href') || '')).toLowerCase();
    var t = (el.textContent || '').trim().toLowerCase();
    // class/id/href 命中优先(允许无文本的图标按钮), 否则按文本关键词
    var hit = /logout|signout|sign-out/.test(cls);
    if (!hit && t && t.length <= 40) {
        for (var k = 0; k < keywords.length; k++) {
            if (t === keywords[k] || t.includes(keywords[k])) { hit = true; break; }
        }
    }
    if (hit) {
        el.click();
        return 'clicked: ' + (t || cls).slice(0, 40);
    }
}
return 'not-found';
"""

LOGOUT_MENU_TOGGLES = [
    '.user-menu-toggle',
    '[class*="avatar"]',
    '[class*="user-menu"] button',
    'header [class*="menu"] button',
    'nav [class*="dropdown"] button',
]

def generic_logout(sb, site_name: str = "") -> bool:
    """通用登出: 先直接找 logout 元素, 找不到则逐个尝试点开用户菜单再找。
    返回 URL 是否发生变化(疑似登出成功)。"""
    tag = f"[{site_name} logout]" if site_name else "[logout]"
    url_before = sb.get_current_url()
    r = js(sb, LOGOUT_JS, "")
    logger.info(f"   {tag} 直接查找: {r}")
    if r == "not-found":
        for toggle in LOGOUT_MENU_TOGGLES:
            try:
                if sb.is_element_visible(toggle):
                    sb.click(toggle, timeout=4)
                    logger.info(f"   {tag} 已点击菜单 {toggle}")
                    sb.sleep(2)
                    r = js(sb, LOGOUT_JS, "")
                    logger.info(f"   {tag} 菜单内查找: {r}")
                    if r != "not-found":
                        break
            except Exception as e:
                logger.info(f"   {tag} 菜单 {toggle} 失败: {type(e).__name__}")
    sb.sleep(4)
    try:
        sb.wait_for_ready_state_complete()
    except Exception:
        pass
    url_after = sb.get_current_url()
    logger.info(f"   {tag} {url_before} -> {url_after}")
    return url_after != url_before
