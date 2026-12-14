import adbutils
import cv2
import numpy as np


def screencap(device: adbutils.AdbDevice) -> np.ndarray:
    """
    用 `screencap -p` 截一帧 PNG 并解码成 RGB 数组。
    """
    data = device.shell(["screencap", "-p"], stream=False, encoding=None)
    if not isinstance(data, bytes) or len(data) < 500:
        raise RuntimeError(f"意外截图: {data}")
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise RuntimeError("截图解码失败")
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
