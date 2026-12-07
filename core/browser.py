#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""浏览器与 JS 执行基础能力"""

import os, subprocess, ctypes
from seleniumbase import SB
import requests

def new_sb(proxy: str = "", headless: bool = False, locale: str = "en-US"):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    chrome_bin = os.path.join(
        root, ".venv", "Lib", "site-packages", "seleniumbase", "drivers",
        "chrome-win64", "chrome.exe",
    )
    kw = {"uc": True, "headless": headless, "locale_code": locale}
    if os.path.exists(chrome_bin):
        kw["binary_location"] = chrome_bin
    if proxy:
        kw["proxy"] = proxy
    return SB(**kw)

def get_current_ip(proxy_server: str = "") -> str:
    proxies = {"http": proxy_server, "https": proxy_server} if proxy_server else None
    response = requests.get("https://api.ip.sb/ip", proxies=proxies, timeout=15)
    response.raise_for_status()
    return response.text.strip()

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
