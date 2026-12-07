#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多站点自动续期编排入口

账号统一配置在 ACCOUNTS (JSON 数组), 每条带 site 字段指定站点:
  ACCOUNTS=[{"site":"bothosting","email":"..","password":".."},
            {"site":"noblehost","username":"..","password":".."}]
  site 缺省时默认为 bothosting (兼容旧配置)

间隔: ACCOUNT_INTERVAL (秒, 默认 60)
代理: IS_PROXY=true + PROXY_SERVER=socks5://127.0.0.1:1080 (仅 GH Actions 需要)
"""

import os, sys, time
from core import *
from sites import get_site

def main():
    IS_PROXY = os.environ.get("IS_PROXY", "false").lower() == "true"
    PROXY_SERVER = os.environ.get("PROXY_SERVER", "").strip() or "http://127.0.0.1:1080"
    proxy = PROXY_SERVER if IS_PROXY else ""
    HEADLESS = os.environ.get("HEADLESS", "false").lower() == "true"

    # 统一账号列表 -> (site, account) 任务列表, 保持 ACCOUNTS 中的顺序
    accounts = parse_accounts("ACCOUNTS")
    tasks = []
    for acct in accounts:
        site_name = str(acct.get("site") or "bothosting").strip().lower()
        try:
            site = get_site(site_name)
        except KeyError:
            logger.info(f"⚠️ 未知站点 '{site_name}'，跳过账号 {mask_account(acct)}")
            continue
        tasks.append((site, acct))

    if not tasks:
        logger.info("ℹ️ 无可用账号，脚本终止。")
        return

    logger.info(f"📋 共 {len(tasks)} 个账号任务，间隔 {ACCOUNT_INTERVAL}s")
    for idx, (site, acct) in enumerate(tasks):
        logger.info("#" * 25)
        logger.info(f"   任务 {idx + 1}/{len(tasks)}: {site.SITE_NAME} / {mask_account(acct)}")
        logger.info("#" * 25)
        try:
            with new_sb(proxy=proxy, headless=HEADLESS) as sb:
                try:
                    ip = get_current_ip(proxy)
                    logger.info(f"📍 当前出口IP: {ip}")
                except Exception as e:
                    logger.info(f"⚠️ 获取出口 IP 失败: {e}")
                try:
                    site.run(sb, acct)
                except Exception as e:
                    logger.info(f"❌ {site.SITE_NAME} 执行异常: {type(e).__name__}: {e}")
                    try:
                        site.logout(sb)
                    except Exception:
                        pass
        except Exception as e:
            logger.info(f"❌ 浏览器启动异常: {type(e).__name__}: {e}")
        if idx < len(tasks) - 1:
            logger.info(f"⏳ 等待 {ACCOUNT_INTERVAL} 秒后执行下一个任务...")
            time.sleep(ACCOUNT_INTERVAL)
    logger.info("🏁 全部任务执行完毕")

if __name__ == "__main__":
    main()
