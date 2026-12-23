"""A real pointer for UI tests: motion and buttons through the X server's
XTEST extension (libXtst), so GTK handles them like a mouse's. Under Xvfb
there is no window manager and a window's corner is the screen's."""
import ctypes

from gi.repository import Graphene


class Pointer:
    def __init__(self):
        """Raises OSError without libXtst or an X display."""
        self._x11 = ctypes.CDLL("libX11.so.6")
        self._xtst = ctypes.CDLL("libXtst.so.6")
        self._x11.XOpenDisplay.restype = ctypes.c_void_p
        self._display = ctypes.c_void_p(self._x11.XOpenDisplay(None))
        if not self._display:
            raise OSError("no X display")

    def move(self, widget, x, y):
        """To (x, y) inside `widget`."""
        native = widget.get_native()
        ok, point = widget.compute_point(native, Graphene.Point().init(x, y))
        assert ok
        left, top = native.get_surface_transform()
        self._xtst.XTestFakeMotionEvent(self._display, -1, round(point.x + left),
                                        round(point.y + top), 0)
        self._x11.XFlush(self._display)

    def press(self, button=1):
        self._button(button, 1)

    def release(self, button=1):
        self._button(button, 0)

    def _button(self, button, down):
        self._xtst.XTestFakeButtonEvent(self._display, button, down, 0)
        self._x11.XFlush(self._display)

    def close(self):
        self._x11.XCloseDisplay(self._display)
