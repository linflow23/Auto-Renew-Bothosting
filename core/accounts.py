#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ACCOUNTS 账号列表解析"""

import os, json
from loguru import logger

def parse_accounts(env_var: str = "ACCOUNTS") -> list:
    """解析环境变量中的账号 JSON 数组, 返回 dict 列表(保留 site/email/username/password 等原始键)"""
    accounts = []
    seen = set()
    raw = os.environ.get(env_var, "").strip()
    if raw:
        try:
            data = json.loads(raw)
            for a in data:
                if not isinstance(a, dict):
                    continue
                ident = str(a.get("email") or a.get("username") or "").strip()
                p = str(a.get("password", ""))
                if ident and p and ident.lower() not in seen:
                    seen.add(ident.lower())
                    accounts.append(a)
        except Exception as e:
            logger.info(f"⚠️ {env_var} JSON 解析失败: {e}")
    return accounts
