import sys
from types import SimpleNamespace

import pytest

import module.controller.win32 as win32_module
from module.controller.win32 import Win32Backend


class RunningGame:
    def check_game_alive(self):
        return True

    def start_game(self):
        return True


@pytest.fixture
def backend_and_clock(monkeypatch):
    monkeypatch.setitem(sys.modules, "module.controller.win32.game", SimpleNamespace(game_process=RunningGame()))
    monkeypatch.setitem(
        sys.modules, "module.controller.win32.screen", SimpleNamespace(screen=SimpleNamespace(init_handle=lambda: True))
    )

    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(win32_module, "time", lambda: clock.now)
    backend = Win32Backend(SimpleNamespace())
    stops = []

    def stop_game():
        stops.append(clock.now)
        return True

    monkeypatch.setattr(backend, "stop_game", stop_game)
    return backend, clock, stops


def test_a_running_game_asked_to_start_more_than_five_more_times_within_a_minute_is_restarted(backend_and_clock):
    backend, clock, stops = backend_and_clock

    stops_after_each_start = []
    for second in range(13):
        clock.now = float(second)
        backend.start_game()
        stops_after_each_start.append(len(stops))

    assert stops_after_each_start == [0] * 6 + [1] * 6 + [2]


def test_starting_a_running_game_once_a_minute_never_restarts_it(backend_and_clock):
    backend, clock, stops = backend_and_clock

    for minute in range(10):
        clock.now = minute * 61.0
        backend.start_game()

    assert stops == []
