"""判断从 YAML 读出来的值是什么类型。"""

from __future__ import annotations

from typing import TypeGuard

from ruamel.yaml.scalarbool import ScalarBoolean


def is_int(value: object) -> TypeGuard[int]:
    """value 是不是整数，布尔值不算。"""
    # ruamel 往返模式：0 这样的整数读成 int 的子类 ScalarInt，带锚点的布尔值读成 int 的子类 ScalarBoolean
    return isinstance(value, int) and not isinstance(value, (bool, ScalarBoolean))
