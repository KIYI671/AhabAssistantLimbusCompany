"""解析 Android `screencap`（不带 -p）输出的原始帧。

输出格式：小端 uint32 的 width、height、pixel format，Android 9+ 在其后多一个
colorspace 字段（头 12 或 16 字节），随后是 width*height*4 字节的 RGBA 像素。
"""

import struct

import cv2
import numpy as np

PIXEL_FORMAT_RGBA_8888 = 1
BYTES_PER_PIXEL = 4
HEADER_SIZES = (12, 16)
READ_CHUNK_SIZE = 1 << 20


class RawScreencapError(ValueError):
    """原始帧无法按已知格式解析，调用方应回退到 `screencap -p`。"""


def parse_raw_screencap(data: bytes) -> np.ndarray:
    """返回 RGB、uint8、形状 (height, width, 3) 的连续数组。"""
    if len(data) < HEADER_SIZES[0]:
        raise RawScreencapError(f"原始截图过短: {len(data)} 字节")
    width, height, pixel_format = struct.unpack_from("<III", data)
    if pixel_format != PIXEL_FORMAT_RGBA_8888:
        raise RawScreencapError(f"不支持的 pixel format: {pixel_format}")
    pixel_bytes = width * height * BYTES_PER_PIXEL
    if pixel_bytes == 0:
        raise RawScreencapError(f"原始截图尺寸无效: {width}x{height}")
    header_size = next((size for size in HEADER_SIZES if len(data) == size + pixel_bytes), None)
    if header_size is None:
        raise RawScreencapError(f"原始截图长度 {len(data)} 与 {width}x{height} RGBA 不匹配")
    rgba = np.frombuffer(data, np.uint8, count=pixel_bytes, offset=header_size)
    return cv2.cvtColor(rgba.reshape(height, width, BYTES_PER_PIXEL), cv2.COLOR_RGBA2RGB)


def read_until_close(conn) -> bytes:
    """按大块读完 adbutils 流式连接。

    adbutils 自带的 read_until_close 每次只读 4096 字节并反复拼接 bytes，
    传输 8MB 级原始帧时耗时会超过 PNG 方案。
    """
    chunks = []
    while True:
        chunk = conn.recv(READ_CHUNK_SIZE)
        if not chunk:
            break
        chunks.append(chunk)
    return b"".join(chunks)
