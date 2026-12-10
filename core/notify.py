#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Telegram 通知与账号掩码"""

import time, requests
from loguru import logger
from . import TG_BOT_TOKEN, TG_CHAT_ID

def send_telegram_message(message: str):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        logger.info("⚠️ Telegram 未配置，跳过通知")
        return
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, json={"chat_id": TG_CHAT_ID, "text": message}, timeout=10)
        logger.info("✅ Telegram 通知已发送")
    except Exception as e:
        logger.info(f"❌ Telegram 发送失败: {type(e).__name__}")

def mask_account(acct) -> str:
    ident = acct.get("email") or acct.get("username") or ""
    if "@" in ident:
        name, domain = ident.split("@", 1)
        return f"{name[:2]}****@{domain}" if len(name) > 2 else f"{name}****@{domain}"
    return ident[:2] + "****" if len(ident) > 2 else "****"

def notify(site_name: str, acct, status: str, extra: str = "", error: str = "", expiry: str = "") -> str:
    """发送 TG 通知并返回消息文本"""
    lines = [
        f"🤖 {site_name} 续期通知",
        "",
        f"{status}",
        f"👤 登录账户: {mask_account(acct)}",
    ]
    if expiry:
        lines.append(f"📅 到期/剩余: {expiry}")
    if extra:
        lines.append(extra)
    if error:
        lines.append(f"⚠️ 错误信息: {error}")
    local_time = time.gmtime(time.time() + 8 * 3600)
    lines.append(f"⏱️ 时间: {time.strftime('%Y-%m-%d %H:%M:%S', local_time)}")
    msg = "\n".join(lines)
    send_telegram_message(msg)
    return msg
