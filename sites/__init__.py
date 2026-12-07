#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""站点适配器注册表"""

_REGISTRY = {}

def register(name):
    def deco(cls_or_mod):
        _REGISTRY[name] = cls_or_mod
        return cls_or_mod
    return deco

def get_site(name: str):
    if name not in _REGISTRY:
        # 延迟导入, 避免循环依赖
        if name == "bothosting":
            from sites import bothosting
            _REGISTRY[name] = bothosting
        elif name == "noblehost":
            from sites import noblehost
            _REGISTRY[name] = noblehost
        else:
            raise KeyError(f"未知站点: {name}")
    return _REGISTRY[name]

def list_sites():
    return list(_REGISTRY.keys())
