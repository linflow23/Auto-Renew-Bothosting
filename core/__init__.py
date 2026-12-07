#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动化续期核心层: 浏览器 / 验证码 / 通知 / 工具

子模块按职责划分, 新增验证类型时新建对应模块 (如 recaptcha.py):
  browser.py    -> SB 浏览器工厂 / JS 执行 / 出口 IP
  turnstile.py  -> Cloudflare Turnstile (token/坐标/真实点击/轮询)
  notify.py     -> Telegram 通知 / 账号掩码
  accounts.py   -> ACCOUNTS 账号解析
  utils.py      -> 倒计时/日期/续期诊断/通用登出
"""

import os
from dotenv import load_dotenv
load_dotenv()

TG_CHAT_ID    = os.environ.get("TG_CHAT_ID") or ""
TG_BOT_TOKEN  = os.environ.get("TG_BOT_TOKEN") or ""
ACCOUNT_INTERVAL = int(os.environ.get("ACCOUNT_INTERVAL", "60") or 60)

from .browser import *    # noqa: F401,F403
from .turnstile import *   # noqa: F401,F403
from .notify import *      # noqa: F401,F403
from .accounts import *    # noqa: F401,F403
from .utils import *       # noqa: F401,F403
