"""额外功能（插件）加载器。

约定：plugins/ 下的每个 .py 文件（文件名不以 _ 开头）都可以提供一个或多个
Feature 实例，通过模块级 FEATURES 列表或 get_features() 函数暴露。
"""
from __future__ import annotations

import importlib.util
import sys
import traceback
from pathlib import Path
from typing import Any, Callable, List, Tuple

from .api import API_VERSION, Feature, FeatureContext


def _load_module(path: Path, logger: Callable[[str], None]):
    name = f"atv_plugin_{path.stem}_{int(path.stat().st_mtime_ns)}"
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError("无法创建模块加载器")
    module = importlib.util.module_from_spec(spec)
    # 必须先注册到 sys.modules：dataclasses 等标准库会通过
    # sys.modules[cls.__module__] 查找模块，否则 @dataclass 会失败。
    sys.modules[name] = module
    plugin_dir = str(path.parent)
    inserted = False
    if plugin_dir not in sys.path:
        sys.path.insert(0, plugin_dir)
        inserted = True
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(name, None)
        raise
    finally:
        if inserted:
            try:
                sys.path.remove(plugin_dir)
            except ValueError:
                pass
    return module


def load_plugins(plugin_dir: Path, ctx: FeatureContext,
                 logger: Callable[[str], None],
                 reserved_ids: List[str] = ()) -> Tuple[List[Feature], List[str]]:
    features: List[Feature] = []
    errors: List[str] = []
    seen = set(reserved_ids)
    if not plugin_dir.is_dir():
        return features, errors
    for path in sorted(plugin_dir.glob("*.py"), key=lambda p: p.name.lower()):
        if path.name.startswith("_"):
            continue
        # 清理上一次加载的同名插件模块，避免重复刷新时内存堆积
        old_prefix = f"atv_plugin_{path.stem}_"
        for mod_name in [m for m in sys.modules if m.startswith(old_prefix)]:
            sys.modules.pop(mod_name, None)
        try:
            module = _load_module(path, logger)
            module_api = getattr(module, "API_VERSION", API_VERSION)
            if int(module_api) > API_VERSION:
                errors.append(f"{path.name}: 需要更新的 ATV（插件 API {module_api} > {API_VERSION}）")
                continue
            items = getattr(module, "FEATURES", None)
            if items is None and hasattr(module, "get_features"):
                items = module.get_features()
            if items is None:
                errors.append(f"{path.name}: 没有找到 FEATURES 列表或 get_features()")
                continue
            if not isinstance(items, (list, tuple)):
                items = [items]
            names = getattr(module, "NAME", "") or path.stem
            count = 0
            for item in items:
                if not isinstance(item, Feature):
                    errors.append(f"{path.name}: {type(item).__name__} 不是 Feature 子类实例")
                    continue
                if not item.id:
                    errors.append(f"{path.name}: 功能缺少 id")
                    continue
                if item.id in seen:
                    errors.append(f"{path.name}: 功能 id 重复：{item.id}")
                    continue
                item.category = "extra"
                item.group = item.group or "额外功能"
                try:
                    item.on_activate(ctx)
                except Exception:
                    pass
                try:
                    item._source = path.name  # type: ignore[attr-defined]
                except Exception:
                    pass
                seen.add(item.id)
                features.append(item)
                count += 1
            if count:
                logger(f"已加载扩展：{names}（{count} 个功能）")
        except Exception:
            detail = traceback.format_exc(limit=6)
            errors.append(f"{path.name}: 加载失败\n{detail}")
            logger(f"扩展加载失败：{path.name}")
    features.sort(key=lambda f: (getattr(f, "order", 100), f.name))
    return features, errors
