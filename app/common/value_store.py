from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel
from PySide6.QtCore import QObject, Signal

from module.config.fields import get_field, set_field


class ValueStore(Protocol):
    def get_value(self, key: str, default: Any = None) -> Any: ...
    def set_value(self, key: str, value: Any) -> Any: ...


class ModelStore(QObject):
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
        return self._model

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
        return get_field(model, key, default)

    def _write_field(self, model: BaseModel, key: str, value: Any) -> bool:
        return set_field(model, key, value)

    def get_value(self, key: str, default: Any = None) -> Any:
        if self._model is None:
            return default
        return self._read_field(self._model, key, default)

    def set_value(self, key: str, value: Any) -> bool:
        if self._model is None or self.is_read_only:
            return False
        if self._write_field(self._model, key, value):
            self.changed.emit(key)
        return True
