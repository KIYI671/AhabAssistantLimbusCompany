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
    """按点号路径写入字段，返回值是否真的变了；校验失败时抛 ValidationError 且不改动原值。"""
    target, name = _resolve(model, key)
    if not isinstance(target, BaseModel) or name not in type(target).model_fields:
        raise AttributeError(f"{type(model).__name__} has no nested field {key!r}")
    old = getattr(target, name)
    # 模型没开 validate_assignment，直接 setattr 会跳过类型、Field 约束和 field_validator
    target.__pydantic_validator__.validate_assignment(target, name, value)
    return getattr(target, name) != old
