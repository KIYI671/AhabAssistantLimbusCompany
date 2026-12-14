import importlib
import sys
from types import ModuleType, SimpleNamespace

import pytest

from module.controller import (
    BackendCapabilities,
    BackendRegistry,
    BackendSpec,
    GameBackend,
    UnsupportedBackendError,
    get_active_backend,
    peek_active_backend,
    registry,
    reset_active_backend,
    select_backend,
)
from module.controller.adb import ADB_SPEC
from module.controller.bluestacks import BLUESTACKS_SPEC
from module.controller.mumu import MUMU_SPEC, MumuBackend, resolve_mumu_instance
from module.controller.win32 import WIN32_SPEC
from utils.os_flags import IS_WINDOWS, OS_NAME


def make_cfg(simulator: bool, simulator_type: int = 0) -> SimpleNamespace:
    return SimpleNamespace(simulator=simulator, simulator_type=simulator_type)


@pytest.mark.parametrize(
    ("simulator", "simulator_type", "backend_id"),
    [
        (False, 0, "win32"),
        (False, 1, "win32"),
        (True, 0, "mumu"),
        (True, 1, "bluestacks"),
        (True, 10, "adb"),
    ],
)
def test_windows_settings_select_matching_backend(simulator, simulator_type, backend_id):
    backend = select_backend(make_cfg(simulator, simulator_type), os_name="windows")

    assert backend.capabilities.backend_id == backend_id
    assert backend.capabilities.is_emulator is simulator


def test_macos_emulators_fall_back_to_generic_adb_until_a_native_backend_is_registered():
    assert registry.find(simulator=True, simulator_type=0, os_name="macos").capabilities.backend_id == "adb"
    with pytest.raises(UnsupportedBackendError):
        registry.find(simulator=False, simulator_type=0, os_name="macos")


class FakePlayCoverBackend(GameBackend):
    capabilities = BackendCapabilities(
        backend_id="playcover",
        display_name="PlayCover",
        platforms=frozenset({"macos"}),
        is_emulator=False,
        swipe_profile="window",
    )

    def __init__(self, cfg):
        self.cfg = cfg

    def connect(self): ...
    def cleanup(self): ...
    def is_connected(self):
        return True

    def start_game(self): ...
    def stop_game(self):
        return False

    def is_game_running(self):
        return False

    def create_input_handler(self):
        return None

    def capture_screenshot(self, gray=True):
        return None


def builtin_registry() -> BackendRegistry:
    fresh = BackendRegistry()
    for spec in (WIN32_SPEC, MUMU_SPEC, BLUESTACKS_SPEC, ADB_SPEC):
        fresh.register(spec)
    return fresh


def test_registering_a_macos_client_backend_does_not_change_windows_selection():
    fresh = builtin_registry()
    fresh.register(BackendSpec(FakePlayCoverBackend.capabilities, FakePlayCoverBackend, simulator_type=None))

    assert fresh.find(simulator=False, simulator_type=0, os_name="macos").factory is FakePlayCoverBackend
    assert fresh.find(simulator=False, simulator_type=0, os_name="windows") is WIN32_SPEC


def test_two_backends_cannot_claim_the_same_slot_on_one_platform():
    fresh = builtin_registry()
    clashing = BackendSpec(
        capabilities=BackendCapabilities(
            backend_id="other-pc",
            display_name="其他客户端",
            platforms=frozenset({"windows"}),
            is_emulator=False,
            swipe_profile="window",
        ),
        factory=FakePlayCoverBackend,
        simulator_type=None,
    )

    with pytest.raises(ValueError):
        fresh.register(clashing)


@pytest.mark.parametrize(
    ("port", "instance_number", "expected"),
    [
        (16384, -1, 0),
        (16448, -1, 2),
        (16448, 5, 2),
        (5555, -1, 0),
        (16320, -1, 0),
        (16500, -1, 0),
        (0, 3, 3),
        (0, -1, 0),
    ],
)
def test_mumu_instance_is_resolved_from_port_then_instance_number(port, instance_number, expected):
    assert resolve_mumu_instance(port, instance_number) == expected


@pytest.mark.skipif(not IS_WINDOWS, reason="MuMu 后端只在 Windows 上登记")
def test_active_backend_follows_simulator_setting_and_is_reused_while_it_stays_the_same():
    reset_active_backend()
    cfg = make_cfg(simulator=True, simulator_type=10)
    try:
        first = get_active_backend(cfg)
        assert get_active_backend(cfg) is first

        cfg.simulator_type = 0
        switched = get_active_backend(cfg)
        assert switched.capabilities.backend_id == "mumu"
        assert switched is not first
    finally:
        reset_active_backend()


def test_mumu_reconnect_closes_the_previous_nemu_connection_first(monkeypatch):
    calls = []

    class FakeMumuControl:
        connection_device = None

        def __init__(self, instance_number):
            calls.append(f"connect {instance_number}")

        @staticmethod
        def clean_connect():
            calls.append("clean_connect")

    fake_module = ModuleType("mumu_control")
    monkeypatch.setattr(fake_module, "MumuControl", FakeMumuControl, raising=False)
    monkeypatch.setitem(sys.modules, "module.controller.mumu.device", fake_module)

    backend = MumuBackend(SimpleNamespace(simulator_port=0, mumu_instance_number=2))
    backend.connect()
    backend.connect()

    assert calls == ["clean_connect", "connect 2", "clean_connect", "connect 2"]


def test_switching_backend_releases_the_previous_backend_connection(monkeypatch):
    events = []

    def recording_spec(backend_id, simulator_type):
        class RecordingBackend(FakePlayCoverBackend):
            capabilities = BackendCapabilities(
                backend_id=backend_id,
                display_name=backend_id,
                platforms=frozenset({OS_NAME}),
                is_emulator=True,
                swipe_profile="minitouch",
            )

            def cleanup(self):
                events.append(f"cleanup {backend_id}")

        return BackendSpec(RecordingBackend.capabilities, RecordingBackend, simulator_type=simulator_type)

    fresh = BackendRegistry()
    fresh.register(recording_spec("first", 0))
    fresh.register(recording_spec("second", 1))
    monkeypatch.setattr(importlib.import_module("module.controller.registry"), "registry", fresh)
    reset_active_backend()
    cfg = make_cfg(simulator=True, simulator_type=0)
    try:
        first = get_active_backend(cfg)
        assert get_active_backend(cfg) is first
        assert events == []

        cfg.simulator_type = 1
        second = get_active_backend(cfg)

        assert events == ["cleanup first"]
        assert peek_active_backend() is second
    finally:
        reset_active_backend()
