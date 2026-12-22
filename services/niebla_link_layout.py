# SPDX-License-Identifier: MIT
"""Logical display geometry, persistent peer placements and Wayland barriers."""
from dataclasses import dataclass
import json
import math
import subprocess
from threading import RLock

import niebla_core as core
import niebla_link_transport as net

MAX_SCREENS = 16
MAX_COORD = 65536


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self):
        return self.x + self.width

    @property
    def bottom(self):
        return self.y + self.height

    def contains(self, x, y):
        return self.x <= x < self.right and self.y <= y < self.bottom

    def clamp(self, x, y):
        return min(max(x, self.x), self.right - 0.5), min(max(y, self.y), self.bottom - 0.5)

    def translated(self, x, y):
        return Rect(self.x + x, self.y + y, self.width, self.height)

    def intersects(self, other):
        return self.x < other.right and self.right > other.x and self.y < other.bottom and self.bottom > other.y

    def as_dict(self):
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}


def screens(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_SCREENS:
        raise ValueError("Geometría de pantallas inválida.")
    result = []
    for item in value:
        if not isinstance(item, dict) or item.keys() != {"x", "y", "width", "height"}:
            raise ValueError("Geometría de pantallas inválida.")
        if any(type(field) is not int for field in item.values()):
            raise ValueError("Geometría de pantallas inválida.")
        rect = Rect(item["x"], item["y"], item["width"], item["height"])
        if not (1 <= rect.width <= 32768 and 1 <= rect.height <= 32768
                and all(-MAX_COORD <= number <= MAX_COORD for number in (rect.x, rect.y, rect.right, rect.bottom))):
            raise ValueError("Dimensiones de pantalla fuera de rango.")
        if rect not in result:
            result.append(rect)
    return tuple(result)


def bounds(rectangles):
    x, y = min(rect.x for rect in rectangles), min(rect.y for rect in rectangles)
    return Rect(x, y, max(rect.right for rect in rectangles) - x, max(rect.bottom for rect in rectangles) - y)


def local_screens():
    result = subprocess.run(["kscreen-doctor", "-j"], check=True, capture_output=True, timeout=4)
    values = []
    for output in json.loads(result.stdout).get("outputs", []):
        if not output.get("connected") or not output.get("enabled"):
            continue
        position, size = output.get("pos", {}), output.get("size", {})
        # KScreen reports the logical position and output size. The mode, scale
        # and rotation are used when the logical size is absent.
        if not size.get("width") or not size.get("height"):
            mode = next(item for item in output["modes"] if item["id"] == output["currentModeId"])
            width, height = mode["size"]["width"], mode["size"]["height"]
            if output.get("rotation") in (2, 8):
                width, height = height, width
            scale = output.get("scale", 1)
            size = {"width": round(width / scale), "height": round(height / scale)}
        values.append({"x": position["x"], "y": position["y"], "width": size["width"], "height": size["height"]})
    return screens(values)


def position(value):
    if (not isinstance(value, dict) or value.keys() != {"x", "y"}
            or any(type(number) is not int or abs(number) > MAX_COORD for number in value.values())):
        raise ValueError("Posición de equipo inválida.")
    return value["x"], value["y"]


def snap(width, height, x, y, existing):
    choices = []
    for item in existing:
        along_y = min(max(y, item.y - height + 1), item.bottom - 1)
        along_x = min(max(x, item.x - width + 1), item.right - 1)
        for px, py in ((item.x - width, along_y), (item.right, along_y),
                       (along_x, item.y - height), (along_x, item.bottom)):
            rect = Rect(px, py, width, height)
            if not any(rect.intersects(other) for other in existing):
                choices.append(((px - x) ** 2 + (py - y) ** 2, px, py))
    if not choices:
        return max(item.right for item in existing), 0
    _, px, py = min(choices)
    return px, py


def subtract(intervals, start, end):
    result = []
    for left, right in intervals:
        if end <= left or start >= right:
            result.append((left, right))
        else:
            if left < start:
                result.append((left, start))
            if end < right:
                result.append((end, right))
    return result


class Layout:
    def __init__(self, directory, own_id):
        self.path = directory / "desktop-layout.json"
        self.own_id = own_id
        self.lock = RLock()
        saved = core.read_json(self.path, {})
        self.positions, self.geometry = {}, {}
        self.placements = {}
        if isinstance(saved, dict):
            positions = saved.get("positions")
            for peer, item in (positions.items() if isinstance(positions, dict) else ()):
                try:
                    if net.DEVICE.fullmatch(peer) and peer != own_id:
                        self.positions[peer] = position(item)
                except (ValueError, TypeError):
                    continue
            geometry = saved.get("screens")
            for peer, item in (geometry.items() if isinstance(geometry, dict) else ()):
                try:
                    if net.DEVICE.fullmatch(peer) and peer != own_id:
                        self.geometry[peer] = screens(item)
                except (ValueError, TypeError):
                    continue

    def save(self):
        core.write_json(self.path, {"positions": {peer: {"x": xy[0], "y": xy[1]} for peer, xy in self.positions.items()},
                                    "screens": {peer: [rect.as_dict() for rect in rects]
                                                for peer, rects in self.geometry.items() if peer != self.own_id}})

    def update(self, peer, rectangles):
        if not rectangles:
            return False
        with self.lock:
            if self.geometry.get(peer) == rectangles:
                return False
            self.geometry[peer] = tuple(rectangles)
            self.placements.clear()
            if peer != self.own_id:
                self.save()
            return True

    def forget(self, peer):
        with self.lock:
            self.positions.pop(peer, None)
            self.geometry.pop(peer, None)
            self.placements.clear()
            self.save()

    def arrange(self, peers):
        with self.lock:
            peers = frozenset(peers) & self.geometry.keys() - {self.own_id}
            if peers in self.placements:
                return self.placements[peers]
            own = self.geometry.get(self.own_id)
            if not own:
                return {}
            native = bounds(own)
            placements = {self.own_id: Rect(0, 0, native.width, native.height)}
            known = sorted(peers,
                           key=lambda peer: (peer not in self.positions, abs(self.positions.get(peer, (0, 0))[0]) +
                                             abs(self.positions.get(peer, (0, 0))[1]), peer))
            for peer in known:
                size = bounds(self.geometry[peer])
                if peer in self.positions:
                    x, y = self.positions[peer]
                elif peer < self.own_id:
                    x, y = min(rect.x for rect in placements.values()) - size.width, 0
                else:
                    x, y = max(rect.right for rect in placements.values()), 0
                x, y = snap(size.width, size.height, x, y, tuple(placements.values()))
                placements[peer] = Rect(x, y, size.width, size.height)
            if len(self.placements) >= 16:
                self.placements.clear()
            self.placements[peers] = placements
            return placements

    def move(self, peer, value, peers):
        x, y = position(value)
        with self.lock:
            if peer == self.own_id or peer not in peers or peer not in self.geometry or self.own_id not in self.geometry:
                raise ValueError("El equipo aún no tiene una geometría de pantallas conocida.")
            others = self.arrange(set(peers) - {peer})
            size = bounds(self.geometry[peer])
            self.positions[peer] = snap(size.width, size.height, x, y, tuple(others.values()))
            self.placements.clear()
            self.save()

    def world(self, peers):
        with self.lock:
            # Offline devices keep their place in the layout without defining
            # live barriers. A neighbour must not move when another disconnects.
            placements = self.arrange(self.geometry)
            reachable = set(peers) | {self.own_id}
            result = {}
            for peer, placement in placements.items():
                if peer in reachable:
                    native = bounds(self.geometry[peer])
                    result[peer] = tuple(rect.translated(placement.x - native.x, placement.y - native.y)
                                         for rect in self.geometry[peer])
            return result

    def view(self, peers):
        with self.lock:
            placements = self.arrange(self.geometry)
            zones = self.world(peers)
            return [{"id": peer, **rect.as_dict(), "screens": [screen.as_dict() for screen in zones[peer]]}
                    for peer, rect in placements.items() if peer in zones]

    def native(self, peer, point):
        with self.lock:
            placement = self.arrange(self.geometry)[peer]
            native = bounds(self.geometry[peer])
            return point[0] - placement.x + native.x, point[1] - placement.y + native.y

    def center(self, peer, peers):
        rect = self.world(peers)[peer][0]
        return rect.x + rect.width / 2, rect.y + rect.height / 2

    def barriers(self, peers):
        world = self.world(peers)
        local = world.get(self.own_id, ())
        if not local:
            return {}
        origin = bounds(self.geometry[self.own_id])
        result = {}
        for source in local:
            for peer, targets in world.items():
                if peer == self.own_id:
                    continue
                for target in targets:
                    for side, vertical, boundary, adjacent, start, end, remote_start, remote_end in (
                        ("left", True, source.x, target.right, source.y, source.bottom, target.y, target.bottom),
                        ("right", True, source.right, target.x, source.y, source.bottom, target.y, target.bottom),
                        ("top", False, source.y, target.bottom, source.x, source.right, target.x, target.right),
                        ("bottom", False, source.bottom, target.y, source.x, source.right, target.x, target.right),
                    ):
                        start, end = max(start, remote_start), min(end, remote_end)
                        if boundary != adjacent or start >= end:
                            continue
                        intervals = [(start, end)]
                        for other in local:
                            if other == source:
                                continue
                            if side == "left" and other.right == boundary or side == "right" and other.x == boundary:
                                intervals = subtract(intervals, other.y, other.bottom)
                            if side == "top" and other.bottom == boundary or side == "bottom" and other.y == boundary:
                                intervals = subtract(intervals, other.x, other.right)
                        for low, high in intervals:
                            native = (boundary + origin.x, low + origin.y, boundary + origin.x, high - 1 + origin.y) if vertical else (
                                low + origin.x, boundary + origin.y, high - 1 + origin.x, boundary + origin.y)
                            result[len(result) + 1] = (peer, target, native)
        return result

    def enter(self, barrier, cursor):
        peer, target, _ = barrier
        with self.lock:
            origin = bounds(self.geometry[self.own_id])
            return peer, target.clamp(cursor[0] - origin.x, cursor[1] - origin.y)

    def advance(self, peer, point, dx, dy, peers):
        world = self.world(peers)
        steps = max(1, min(128, math.ceil(max(abs(dx), abs(dy)) / 32)))
        x, y = point
        for _ in range(steps):
            nx, ny = x + dx / steps, y + dy / steps
            match = next((name for name, zones in world.items() if any(rect.contains(nx, ny) for rect in zones)), None)
            if match is None:
                current = next((rect for rect in world.get(peer, ()) if rect.contains(x, y)), None)
                if current is None:
                    break
                x, y = current.clamp(nx, ny)
            else:
                peer, x, y = match, nx, ny
        return peer, (x, y)
