"""Local Linux window capture using MIT-SHM on the existing python-xlib connection."""

import ctypes
from contextlib import ExitStack
from weakref import finalize

from Xlib import X
from Xlib.error import CatchError
from Xlib.protocol import rq


# python-xlib has no MIT-SHM binding. These are the three X11 wire requests
# needed for reading a drawable into a reusable System V shared segment.
class _Attach(rq.Request):
    _request = rq.Struct(
        rq.Card8("opcode"),
        rq.Opcode(1),
        rq.RequestLength(),
        rq.Card32("segment"),
        rq.Card32("shmid"),
        rq.Pad(4),
    )


class _Detach(rq.Request):
    _request = rq.Struct(rq.Card8("opcode"), rq.Opcode(2), rq.RequestLength(), rq.Card32("segment"))


class _GetImage(rq.ReplyRequest):
    _request = rq.Struct(
        rq.Card8("opcode"),
        rq.Opcode(4),
        rq.RequestLength(),
        rq.Drawable("drawable"),
        rq.Pad(4),
        rq.Card16("width"),
        rq.Card16("height"),
        rq.Card32("plane_mask"),
        rq.Card8("format"),
        rq.Pad(3),
        rq.Card32("segment"),
        rq.Pad(4),
    )
    _reply = rq.Struct(
        rq.ReplyCode(),
        rq.Card8("depth"),
        rq.Card16("sequence_number"),
        rq.ReplyLength(),
        rq.Card32("visual"),
        rq.Card32("size"),
        rq.Pad(16),
    )


class ShmBuffer:
    def __init__(self, display, capacity):
        extension = display.query_extension("MIT-SHM")
        if extension is None:
            raise RuntimeError("MIT-SHM unavailable")

        libc = ctypes.CDLL(None, use_errno=True)
        libc.shmget.argtypes = (ctypes.c_int, ctypes.c_size_t, ctypes.c_int)
        libc.shmat.argtypes = (ctypes.c_int, ctypes.c_void_p, ctypes.c_int)
        libc.shmat.restype = ctypes.c_void_p
        libc.shmdt.argtypes = (ctypes.c_void_p,)
        libc.shmctl.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
        self.capacity = capacity
        self.display = display.display
        self.opcode = extension.major_opcode
        with ExitStack() as cleanup:
            shmid = libc.shmget(0, capacity, 0o600)  # IPC_PRIVATE
            if shmid < 0:
                raise OSError(ctypes.get_errno(), "shmget")
            try:
                self.address = libc.shmat(shmid, None, 0)
                if self.address == ctypes.c_void_p(-1).value:
                    raise OSError(ctypes.get_errno(), "shmat")
                cleanup.callback(libc.shmdt, self.address)
            finally:
                # Linux permits the server to attach after IPC_RMID while our
                # mapping exists. A killed process cannot orphan the segment.
                if libc.shmctl(shmid, 0, None) < 0:
                    raise OSError(ctypes.get_errno(), "shmctl")

            self.segment = self.display.allocate_resource_id()
            cleanup.callback(self.display.free_resource_id, self.segment)
            error = CatchError()
            _Attach(display=self.display, opcode=self.opcode, segment=self.segment, shmid=shmid, onerror=error)
            display.sync()
            if error.get_error() is not None:
                raise error.get_error()
            cleanup.callback(_Detach, display=self.display, opcode=self.opcode, segment=self.segment)
            self._release = finalize(self, cleanup.pop_all().close)

    def close(self):
        self._release()

    def read(self, win, width, height):
        reply = _GetImage(
            display=self.display,
            opcode=self.opcode,
            drawable=win,
            width=width,
            height=height,
            plane_mask=0xFFFFFFFF,
            format=X.ZPixmap,
            segment=self.segment,
        )
        if not 0 < reply.size <= self.capacity:
            raise ValueError("Invalid MIT-SHM image size")
        return ctypes.string_at(self.address, reply.size)
