from typing import Any

from pydantic import BaseModel

_MISSING = object()


def _resolve(model: BaseModel, key: str) -> tuple[Any, str]:
    *parents, name = key.split(".")
    target: Any = model
    for parent in parents:
        target = getattr(target, parent, _MISSING)
        if target is _MISSING:
            return _MISSING, name
    return target, name


def get_field(model: BaseModel, key: str, default: Any = None) -> Any:
    target, name = _resolve(model, key)
    if target is _MISSING:
        return default
    value = getattr(target, name, _MISSING)
    return default if value is _MISSING else value


def set_field(model: BaseModel, key: str, value: Any) -> bool:
    target, name = _resolve(model, key)
    if target is _MISSING:
        raise AttributeError(f"{type(model).__name__} has no nested field {key!r}")
    old = getattr(target, name)
    if isinstance(old, int) and not isinstance(old, bool) and isinstance(value, bool):
        # 困牢等 0/1/2 三态字段：普通勾选写入 1（仅本次）
        value = int(value)
    elif isinstance(old, bool) and isinstance(value, int) and not isinstance(value, bool):
        value = bool(value)
    if old == value and isinstance(old, bool) == isinstance(value, bool):
        return False
    setattr(target, name, value)
    return True
