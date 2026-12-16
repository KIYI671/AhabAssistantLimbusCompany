import time
from contextlib import contextmanager, suppress

from module.controller.input import Stroke
from module.controller.playback import sample
from module.logger import log

from ..touch_geometry import TouchDeviceError, TouchGeometry
from . import config
from .connection import MNTConnection, MNTServer


class CommandBuilder(object):
    """Build command str for minitouch.

    You can use this, to custom actions as you wish::

        with safe_connection(_DEVICE_ID) as connection:
            builder = CommandBuilder()
            builder.down(0, 400, 400, 50)
            builder.commit()
            builder.move(0, 500, 500, 50)
            builder.commit()
            builder.move(0, 800, 400, 50)
            builder.commit()
            builder.up(0)
            builder.commit()
            builder.publish(connection)

    use `d.connection` to get `connection` from device
    """

    def __init__(self):
        self._content = ""
        self._delay = 0

    def append(self, new_content):
        self._content += new_content + "\n"

    def commit(self):
        """add minitouch command: 'c\n'"""
        self.append("c")

    def wait(self, ms):
        """add minitouch command: 'w <ms>\n'"""
        self.append("w {}".format(ms))
        self._delay += ms

    def up(self, contact_id):
        """add minitouch command: 'u <contact_id>\n'"""
        self.append("u {}".format(contact_id))

    def down(self, contact_id, x, y, pressure):
        """add minitouch command: 'd <contact_id> <x> <y> <pressure>\n'"""
        self.append("d {} {} {} {}".format(contact_id, x, y, pressure))

    def move(self, contact_id, x, y, pressure):
        """add minitouch command: 'm <contact_id> <x> <y> <pressure>\n'"""
        self.append("m {} {} {} {}".format(contact_id, x, y, pressure))

    def publish(self, connection):
        """apply current commands (_content), to your device"""
        self.commit()
        final_content = self._content
        try:
            connection.send(final_content)
        except Exception as e:
            log.error("minitouch publish failed, len=%s, err=%s", len(final_content), e)
            # sendall 失败时可能只送达了半条指令，先换行再尝试释放触点。
            with suppress(Exception):
                connection.send("\nu 0\nc\n")
            with suppress(Exception):
                connection.disconnect()
            raise
        time.sleep(self._delay / 1000 + config.DEFAULT_DELAY)
        self.reset()

    def reset(self):
        """clear current commands (_content)"""
        self._content = ""
        self._delay = 0


class MNTDevice:
    def __init__(self, device_id):
        self.device_id = device_id
        self.server: MNTServer
        self.connection: MNTConnection
        self.start()

    def reset(self):
        self.stop()
        self.start()

    def start(self):
        # prepare for connection
        try:
            self.server = MNTServer(self.device_id)
        except TouchDeviceError:
            raise
        except AssertionError:
            import adbutils

            adbutils.adb.kill_server()
            self.start()
        except:
            self.start()
        # real connection
        self.connection = MNTConnection(self.server.port)

    def stop(self):
        self.connection.disconnect()
        self.server.stop()

    def perform(self, stroke: Stroke, geometry: TouchGeometry, pressure: int = 100) -> None:
        builder = CommandBuilder()
        builder.down(0, *geometry.to_touch(*stroke.start), pressure)
        builder.commit()
        elapsed = 0
        for at, point in sample(stroke):
            milliseconds = round(at * 1000)
            if milliseconds > elapsed:
                builder.wait(milliseconds - elapsed)
                elapsed = milliseconds
            if point is not None:
                builder.move(0, *geometry.to_touch(*point), pressure)
                builder.commit()
        builder.up(0)
        builder.publish(self.connection)
        if stroke.after_release:
            time.sleep(stroke.after_release)


@contextmanager
def safe_device(device_id):
    """use MNTDevice safely"""
    _device = MNTDevice(device_id)
    try:
        yield _device
    finally:
        time.sleep(config.DEFAULT_DELAY)
        _device.stop()
