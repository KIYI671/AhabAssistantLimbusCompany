from collections.abc import Callable
from copy import deepcopy
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ValidationError
from PySide6.QtCore import QObject, Signal, SignalInstance

from module.logger import log

_MISSING = object()


@runtime_checkable
class ValueStore(Protocol):
    def get_value(self, key: str, default: Any = None) -> Any: ...
    def set_value(self, key: str, value: Any) -> bool: ...


@runtime_checkable
class ObservableStore(ValueStore, Protocol):
    changed: SignalInstance
    rebound: SignalInstance


class ModelStore(QObject):
    """把一个 Pydantic 模型包成可绑定的 store。

    set_value 返回 False 表示这次写入被拒绝（未绑定模型、只读或校验失败），
    调用方据此把控件回弹到 store 里的值；此时不会发 changed 或 rebound。
    """

    changed = Signal(str)
    rebound = Signal()
    readOnlyChanged = Signal(bool)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        can_edit: Callable[[], bool] | None = None,
    ):
        super().__init__(parent)
        self._model: BaseModel | None = None
        self._can_edit = can_edit
        self._read_only = False

    @property
    def model(self) -> BaseModel | None:
        return deepcopy(self._model)

    @property
    def is_read_only(self) -> bool:
        if self._read_only:
            return True
        return self._can_edit is not None and not self._can_edit()

    def set_read_only(self, read_only: bool) -> None:
        read_only = bool(read_only)
        if self._read_only == read_only:
            return
        self._read_only = read_only
        self.readOnlyChanged.emit(read_only)

    def bind(self, model: BaseModel | None) -> None:
        self._model = model
        self.rebound.emit()

    def _read_field(self, model: BaseModel, key: str, default: Any = None) -> Any:
        if key not in type(model).model_fields:
            return default
        return getattr(model, key)

    def _write_field(self, model: BaseModel, key: str, value: Any) -> bool:
        if key not in type(model).model_fields:
            raise AttributeError(f"{type(model).__name__} has no field {key!r}")
        if not model.model_config.get("validate_assignment"):
            raise TypeError(f"{type(model).__name__} must set validate_assignment=True")
        old = getattr(model, key)
        setattr(model, key, deepcopy(value))
        return getattr(model, key) != old

    def get_value(self, key: str, default: Any = None) -> Any:
        if self._model is None:
            return default
        value = self._read_field(self._model, key, _MISSING)
        return default if value is _MISSING else deepcopy(value)

    def set_value(self, key: str, value: Any) -> bool:
        if self._model is None or self.is_read_only:
            return False
        try:
            changed = self._write_field(self._model, key, value)
        except ValidationError as e:
            errors = e.errors(include_input=False, include_context=False, include_url=False)
            log.warning(f"拒绝写入 {key!r}: {[error['type'] for error in errors]}")
            return False
        if changed:
            self.changed.emit(key)
        return True
