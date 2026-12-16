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
            # 发送失败时记录错误并尝试断开连接，让上层重新初始化 minitouch
            log.error("minitouch publish failed, len=%s, err=%s", len(final_content), e)
            # sendall 失败时可能只送达了半条指令，先换行再尝试释放触点。
            with suppress(Exception):
                connection.send("\nu 0\nc\n")
            with suppress(Exception):
                connection.disconnect()
            # 向上抛出，让调用方决定是否重试整个手势
            raise
        time.sleep(self._delay / 1000 + config.DEFAULT_DELAY)
        self.reset()

    def reset(self):
        """clear current commands (_content)"""
        self._content = ""
        self._delay = 0


class MNTDevice:
    """minitouch device object

    Sample::

        device = MNTDevice(_DEVICE_ID)

        # It's also very important to note that the maximum X and Y coordinates may, but usually do not, match the display size.
        # so you need to calculate position by yourself, and you can get maximum X and Y by this way:
        print('max x: ', device.connection.max_x)
        print('max y: ', device.connection.max_y)

        # 坐标是当前画面像素，geometry 为 TouchGeometry
        device.perform(Stroke((100, 100), (Segment((500, 500), 0.5),)), geometry)

        # minitouch return nothing when actions done, we will never know the time when it finished,
        # so publish sleeps for the whole stroke before returning.

        # stop minitouch
        # when it was stopped, minitouch can do nothing for device, including release.
        device.stop()
    """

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
        """
        将 `stroke` 转换为 minitouch 指令并一次性发送到设备执行。

        `stroke` 中的截图像素坐标会通过 `geometry` 换算为触控设备原始坐标。轨迹中的等待写成 `w` 命令交给 minitouch 在模拟器内执行，整段一次发送，节奏不受本机发送速度影响。
        """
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
