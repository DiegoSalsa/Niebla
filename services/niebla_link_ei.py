# SPDX-License-Identifier: MIT
"""Small ctypes binding to the installed libei ABI (portal-provided sockets only)."""
import ctypes as c
from ctypes.util import find_library
import os

from niebla_link_layout import Rect

POINTER, ABSOLUTE, KEYBOARD, SCROLL, BUTTON = 1, 2, 4, 16, 32
CAPABILITIES = (POINTER, ABSOLUTE, KEYBOARD, SCROLL, BUTTON)
CONNECT, DISCONNECT, SEAT_ADDED, SEAT_REMOVED, DEVICE_ADDED, DEVICE_REMOVED, DEVICE_PAUSED, DEVICE_RESUMED = range(1, 9)
FRAME, START, STOP = 100, 200, 201
MOTION, MOTION_ABSOLUTE, BUTTON_EVENT = 300, 400, 500
SCROLL_DELTA, SCROLL_STOP, SCROLL_CANCEL, SCROLL_DISCRETE, KEY_EVENT = 600, 601, 602, 603, 700
P, I, U, D, B, T = c.c_void_p, c.c_int, c.c_uint32, c.c_double, c.c_bool, c.c_uint64


def library():
    name = find_library("ei")
    if not name:
        raise RuntimeError("Falta libei (paquete libei en Fedora).")
    lib = c.CDLL(name)
    signatures = {
        "ei_new_sender": (P, P), "ei_new_receiver": (P, P), "ei_unref": (P, P),
        "ei_configure_name": (None, P, c.c_char_p), "ei_setup_backend_fd": (I, P, I),
        "ei_get_fd": (I, P), "ei_dispatch": (None, P), "ei_get_event": (P, P), "ei_now": (T, P),
        "ei_event_unref": (P, P), "ei_event_get_type": (I, P), "ei_event_get_seat": (P, P),
        "ei_event_get_device": (P, P), "ei_event_emulating_get_sequence": (U, P),
        "ei_seat_has_capability": (B, P, I), "ei_seat_bind_capabilities": (None, P),
        "ei_device_ref": (P, P), "ei_device_unref": (P, P), "ei_device_has_capability": (B, P, I),
        "ei_device_get_region": (P, P, c.c_size_t), "ei_device_get_region_at": (P, P, D, D),
        "ei_region_get_x": (U, P), "ei_region_get_y": (U, P), "ei_region_get_width": (U, P),
        "ei_region_get_height": (U, P), "ei_device_start_emulating": (None, P, U),
        "ei_device_stop_emulating": (None, P), "ei_device_frame": (None, P, T),
        "ei_device_pointer_motion_absolute": (None, P, D, D), "ei_device_button_button": (None, P, U, B),
        "ei_device_keyboard_key": (None, P, U, B), "ei_device_scroll_delta": (None, P, D, D),
        "ei_device_scroll_discrete": (None, P, c.c_int32, c.c_int32), "ei_device_scroll_stop": (None, P, B, B),
        "ei_device_scroll_cancel": (None, P, B, B),
        "ei_event_pointer_get_dx": (D, P), "ei_event_pointer_get_dy": (D, P),
        "ei_event_pointer_get_absolute_x": (D, P), "ei_event_pointer_get_absolute_y": (D, P),
        "ei_event_button_get_button": (U, P), "ei_event_button_get_is_press": (B, P),
        "ei_event_keyboard_get_key": (U, P), "ei_event_keyboard_get_key_is_press": (B, P),
        "ei_event_scroll_get_dx": (D, P), "ei_event_scroll_get_dy": (D, P),
        "ei_event_scroll_get_discrete_dx": (c.c_int32, P), "ei_event_scroll_get_discrete_dy": (c.c_int32, P),
        "ei_event_scroll_get_stop_x": (B, P), "ei_event_scroll_get_stop_y": (B, P),
    }
    for name, (result, *args) in signatures.items():
        function = getattr(lib, name)
        function.restype = result
        function.argtypes = args
    return lib


class EI:
    def __init__(self, fd, sender):
        self.sender = sender
        self.context = None
        self.devices = {}
        self.frames = {}
        self.sequence = 0
        self.emulating = False
        self.pressed = set()
        try:
            self.lib = library()
            self.context = self.lib.ei_new_sender(None) if sender else self.lib.ei_new_receiver(None)
            if not self.context:
                raise RuntimeError("No se pudo crear un contexto de entrada.")
            self.lib.ei_configure_name(self.context, b"Niebla Link")
        except BaseException:
            os.close(fd)
            if self.context:
                self.lib.ei_unref(self.context)
            raise
        # libei takes ownership of the portal fd even on setup failure.
        if self.lib.ei_setup_backend_fd(self.context, fd) < 0:
            self.close()
            raise RuntimeError("No se pudo conectar con el portal de entrada.")

    @property
    def fd(self):
        return self.lib.ei_get_fd(self.context)

    def device(self, cap):
        return next((dev for dev, ready in self.devices.items()
                     if ready and self.lib.ei_device_has_capability(dev, cap)), None)

    @property
    def ready(self):
        required = (ABSOLUTE, KEYBOARD, BUTTON, SCROLL) if self.sender else (KEYBOARD, BUTTON)
        return all(self.device(cap) for cap in required)

    def regions(self):
        result = []
        for dev in self.devices:
            if not self.lib.ei_device_has_capability(dev, ABSOLUTE):
                continue
            for index in range(16):
                region = self.lib.ei_device_get_region(dev, index)
                if not region:
                    break
                rect = Rect(self.lib.ei_region_get_x(region), self.lib.ei_region_get_y(region),
                            self.lib.ei_region_get_width(region), self.lib.ei_region_get_height(region))
                if rect.width and rect.height and rect not in result:
                    result.append(rect)
        return tuple(result)

    def read(self):
        self.lib.ei_dispatch(self.context)
        while event := self.lib.ei_get_event(self.context):
            try:
                kind = self.lib.ei_event_get_type(event)
                dev = self.lib.ei_event_get_device(event)
                if kind == DISCONNECT:
                    raise RuntimeError("El compositor cerró el canal de entrada.")
                if kind == SEAT_ADDED:
                    seat = self.lib.ei_event_get_seat(event)
                    caps = [cap for cap in CAPABILITIES if self.lib.ei_seat_has_capability(seat, cap)]
                    self.lib.ei_seat_bind_capabilities(seat, *(c.c_int(cap) for cap in caps), c.c_int(0))
                elif kind == DEVICE_ADDED and dev not in self.devices:
                    self.devices[self.lib.ei_device_ref(dev)] = False
                elif kind == DEVICE_RESUMED and dev in self.devices:
                    self.devices[dev] = True
                    if self.sender and self.emulating:
                        self.lib.ei_device_start_emulating(dev, self.sequence)
                elif kind in (DEVICE_PAUSED, DEVICE_REMOVED) and dev in self.devices:
                    self.devices[dev] = False
                    self.frames.pop(dev, None)
                    if kind == DEVICE_REMOVED:
                        self.devices.pop(dev)
                        self.lib.ei_device_unref(dev)
                    yield ("device_lost",)
                elif not self.sender:
                    if kind == START:
                        self.frames[dev] = (self.lib.ei_event_emulating_get_sequence(event), [])
                    elif kind == STOP:
                        self.frames.pop(dev, None)
                    elif dev in self.frames:
                        sequence, batch = self.frames[dev]
                        if kind == FRAME:
                            if batch:
                                yield ("frame", sequence, batch[:])
                                batch.clear()
                        else:
                            value = self.decode(kind, event)
                            if value is not None:
                                if len(batch) >= 128:
                                    raise ValueError("Demasiados eventos de entrada.")
                                batch.append(value)
            finally:
                self.lib.ei_event_unref(event)

    def decode(self, kind, event):
        lib = self.lib
        if kind == MOTION:
            return ["motion", lib.ei_event_pointer_get_dx(event), lib.ei_event_pointer_get_dy(event)]
        if kind == MOTION_ABSOLUTE:
            return ["physical_absolute", lib.ei_event_pointer_get_absolute_x(event), lib.ei_event_pointer_get_absolute_y(event)]
        if kind == BUTTON_EVENT:
            return ["button", lib.ei_event_button_get_button(event), lib.ei_event_button_get_is_press(event)]
        if kind == KEY_EVENT:
            return ["key", lib.ei_event_keyboard_get_key(event), lib.ei_event_keyboard_get_key_is_press(event)]
        if kind == SCROLL_DELTA:
            return ["scroll", lib.ei_event_scroll_get_dx(event), lib.ei_event_scroll_get_dy(event)]
        if kind == SCROLL_DISCRETE:
            return ["discrete", lib.ei_event_scroll_get_discrete_dx(event), lib.ei_event_scroll_get_discrete_dy(event)]
        if kind in (SCROLL_STOP, SCROLL_CANCEL):
            return ["scroll_stop" if kind == SCROLL_STOP else "scroll_cancel",
                    lib.ei_event_scroll_get_stop_x(event), lib.ei_event_scroll_get_stop_y(event)]
        return None

    def begin(self):
        if not self.sender or not self.ready:
            raise RuntimeError("El compositor no autorizó todos los periféricos necesarios.")
        if self.emulating:
            return
        self.sequence = (self.sequence + 1) & 0xffffffff
        self.emulating = True
        for dev, ready in self.devices.items():
            if ready:
                self.lib.ei_device_start_emulating(dev, self.sequence)

    def emit(self, events):
        if not self.emulating:
            raise ValueError("No hay una sesión de emulación activa.")
        lib = self.lib
        touched = set()
        for event in events:
            kind, a, b = event
            if kind == "absolute":
                dev = next((item for item, ready in self.devices.items() if ready and lib.ei_device_has_capability(item, ABSOLUTE)
                            and lib.ei_device_get_region_at(item, a, b)), None)
                if dev is None:
                    raise ValueError("Posición fuera de las pantallas autorizadas.")
                lib.ei_device_pointer_motion_absolute(dev, a, b)
            elif kind in ("key", "button"):
                dev = self.device(KEYBOARD if kind == "key" else BUTTON)
                if dev is None:
                    raise ValueError("Periférico no autorizado.")
                item = (dev, kind, a)
                if (item in self.pressed) == b:
                    continue
                function = lib.ei_device_keyboard_key if kind == "key" else lib.ei_device_button_button
                function(dev, a, b)
                if b:
                    self.pressed.add(item)
                else:
                    self.pressed.discard(item)
            else:
                dev = self.device(SCROLL)
                if dev is None:
                    raise ValueError("Desplazamiento no autorizado.")
                functions = {"scroll": lib.ei_device_scroll_delta, "discrete": lib.ei_device_scroll_discrete,
                             "scroll_stop": lib.ei_device_scroll_stop, "scroll_cancel": lib.ei_device_scroll_cancel}
                functions[kind](dev, a, b)
            touched.add(dev)
        for dev in touched:
            lib.ei_device_frame(dev, lib.ei_now(self.context))

    def end(self):
        if not self.emulating:
            return
        lib = self.lib
        touched = set()
        for dev, kind, code in self.pressed:
            if self.devices.get(dev):
                function = lib.ei_device_keyboard_key if kind == "key" else lib.ei_device_button_button
                function(dev, code, False)
                touched.add(dev)
        scroll = self.device(SCROLL)
        if scroll is not None:
            lib.ei_device_scroll_stop(scroll, True, True)
            touched.add(scroll)
        for dev in touched:
            lib.ei_device_frame(dev, lib.ei_now(self.context))
        self.pressed.clear()
        for dev, ready in self.devices.items():
            if ready:
                lib.ei_device_stop_emulating(dev)
        self.emulating = False

    def close(self):
        if self.context:
            self.end()
            for dev in self.devices:
                self.lib.ei_device_unref(dev)
            self.devices.clear()
            self.lib.ei_unref(self.context)
            self.context = None
