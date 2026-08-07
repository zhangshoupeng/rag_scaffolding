from __future__ import annotations

import importlib

_loaded_modules: set[str] = set()


def load_plugin_modules(module_names: list[str]) -> None:
    for module_name in module_names:
        if module_name in _loaded_modules:
            continue
        importlib.import_module(module_name)
        _loaded_modules.add(module_name)
