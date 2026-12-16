"""A small pixel-art animation for Dictation Desk's floating record button."""

from gi.repository import GdkPixbuf, GLib, Gtk


SIZE = 60
SCALE = 2
DESIGN_SIZE = 24
OUTLINE = (26, 23, 62, 255)
CYAN = (84, 228, 249, 255)
GLINT = (202, 255, 254, 255)
BLUE = (55, 117, 181, 255)


def frame(phase, step):
    pixels = bytearray(SIZE * SIZE * 4)
    bob = (0, 0, 1, 1, 0, 0, -1, -1)[(step // 2) % 8]
    if phase == "react":
        bob = -(0, 1, 3, 5, 5, 3, 1)[min(step, 6)]

    def grid(value):
        return round(value * SIZE / DESIGN_SIZE)

    def pixel(x, y, color):
        if 0 <= x < SIZE and 0 <= y < SIZE:
            offset = (y * SIZE + x) * 4
            pixels[offset:offset + 4] = bytes(color)

    def light(x, y, color):
        pixel(grid(x), grid(y) + bob, color)

    def line(points, color):
        points = [(grid(x), grid(y)) for x, y in points]
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            width = max(abs(x2 - x1), abs(y2 - y1), 1)
            for index in range(width + 1):
                pixel(round(x1 + (x2 - x1) * index / width),
                      round(y1 + (y2 - y1) * index / width) + bob, color)

    def face(points, color):
        points = tuple((grid(x), grid(y)) for x, y in points)
        edges = tuple(zip(points, points[1:] + points[:1]))
        for y in range(min(y for _, y in points), max(y for _, y in points)):
            intersections = sorted(
                x1 + (y + 0.5 - y1) * (x2 - x1) / (y2 - y1)
                for (x1, y1), (x2, y2) in edges
                if min(y1, y2) <= y + 0.5 < max(y1, y2)
            )
            for left, right in zip(intersections[::2], intersections[1::2]):
                for x in range(round(left), round(right)):
                    pixel(x, y + bob, color)

    def oval(cx, cy, rx, ry, color, *, floating=True):
        cx, cy = grid(cx), grid(cy) + (bob if floating else 0)
        rx, ry = grid(rx), grid(ry)
        for y in range(-ry, ry + 1):
            for x in range(-rx, rx + 1):
                if (x / rx) ** 2 + (y / ry) ** 2 <= 1.08:
                    pixel(cx + x, cy + y, color)

    oval(12, 22, 5, 0.7, (52, 68, 132, 180), floating=False)
    oval(12, 22, 3, 0.4, (96, 127, 216, 220), floating=False)
    line(((1, 11), (3, 9), (7, 8), (18, 7), (21, 8), (22, 9),
          (22, 11), (20, 13), (17, 14), (7, 15), (3, 15), (1, 13), (1, 11)), BLUE)

    face(((4, 6), (12, 1), (20, 6), (20, 15), (12, 20), (4, 15)), OUTLINE)
    face(((5, 7), (12, 11), (12, 19), (5, 15)), (147, 113, 207, 255))
    face(((12, 11), (19, 7), (19, 15), (12, 19)), (91, 88, 176, 255))
    face(((5, 6), (12, 2), (19, 6), (12, 10)), (215, 188, 246, 255))
    face(((5, 6), (8, 4), (12, 6), (9, 8)), (188, 158, 232, 255))
    face(((12, 6), (16, 4), (19, 6), (16, 8)), (175, 148, 225, 255))
    line(((5, 7), (12, 11), (19, 7)), (242, 220, 255, 255))
    line(((12, 12), (12, 19)), (196, 164, 241, 255))
    line(((5, 8), (5, 14), (7, 16)), (181, 147, 237, 255))
    line(((19, 8), (19, 14), (17, 16)), (92, 125, 208, 255))
    # A recessed processor sits between the four plates on the lid.
    face(((8.6, 6), (12, 4), (15.4, 6), (12, 8)), OUTLINE)
    face(((9.5, 6), (12, 4.5), (14.5, 6), (12, 7.5)), BLUE)
    face(((10.2, 6), (12, 5), (13.8, 6), (12, 7)), CYAN)
    face(((11, 5.9), (12, 5.35), (13, 5.9), (12, 6.45)), GLINT)
    for points in (
        ((7, 6), (8.1, 6), (9.5, 5.2)),
        ((14.4, 5.1), (15.8, 5.9), (17.1, 5.9)),
        ((10, 8.3), (9, 8.3), (8.1, 7.7)),
        ((14, 8.3), (15, 8.3), (15.9, 7.7)),
    ):
        line(points, (117, 112, 188, 255) if phase == "idle" else CYAN)

    # The two side panels follow the perspective of the case.
    for outer, inner in (
        (((5.8, 9.4), (11.3, 12.5), (11.3, 17.8), (5.8, 14.7)),
         ((6.3, 10.2), (10.8, 12.7), (10.8, 16.9), (6.3, 14.4))),
        (((12.7, 12.5), (18.2, 9.4), (18.2, 14.7), (12.7, 17.8)),
         ((13.2, 12.7), (17.7, 10.2), (17.7, 14.4), (13.2, 16.9))),
    ):
        face(outer, OUTLINE)
        face(inner, (34, 54, 96, 255))

    for x, y in ((6.2, 8.5), (10.6, 10.8), (13.4, 10.8), (17.8, 8.5),
                 (7.3, 16.5), (10.4, 18.2), (13.6, 18.2), (16.7, 16.5)):
        line(((x - 0.2, y), (x + 0.2, y)), (208, 185, 237, 255))

    # Input activity flows across the left panel. The right panel shows compute load.
    for column in range(4):
        x = 7 + column
        y = 12.8 + column * 0.55
        if phase == "listening":
            height = (0.4, 1.1, 1.4, 0.8)[(column + step) % 4]
            line(((x, y - height), (x, y + height)), GLINT if column == step % 4 else CYAN)
        else:
            line(((x, y - 0.45), (x, y + 0.25)), BLUE if phase == "idle" else CYAN)

    for column in range(3):
        for row in range(3):
            x = 14.1 + column * 1.35
            y = 13.2 - column * 0.75 + row * 1.05
            index = column * 3 + row
            if phase == "transcribing":
                color = GLINT if (index - step) % 9 == 0 else CYAN if (index - step) % 9 < 4 else BLUE
            elif phase == "done":
                color = GLINT if (column, row) in ((0, 1), (1, 2), (2, 0)) else BLUE
            else:
                color = CYAN if row == 1 and column < 2 else BLUE
            face(((x - 0.32, y), (x + 0.32, y - 0.36),
                  (x + 0.32, y + 0.30), (x - 0.32, y + 0.66)), color)

    line(((1, 11), (1, 13), (3, 15), (5, 15)), CYAN)
    line(((19, 12), (21, 11), (22, 9), (21, 8)), CYAN)
    for x, y in ((3, 6), (21, 5), (4, 17), (18, 19)):
        light(x, y, CYAN if (x + step // 3) % 3 else BLUE)
    if phase in ("done", "react"):
        line(((20, 3), (22, 3)), GLINT)
        line(((21, 2), (21, 4)), GLINT)

    pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(bytes(pixels)), GdkPixbuf.Colorspace.RGB, True, 8, SIZE, SIZE, SIZE * 4,
    )
    return pixbuf.scale_simple(SIZE * SCALE, SIZE * SCALE, GdkPixbuf.InterpType.NEAREST)


class CoreMascot(Gtk.Image):
    def __init__(self):
        super().__init__()
        self.phase = ""
        self.step = 0
        self.timer = None
        self.reaction_step = None
        self.connect("destroy", self.stop_animation)

    def set_phase(self, phase):
        if phase == self.phase:
            return
        self.phase = phase
        if self.reaction_step is not None:
            return
        self.stop_animation()
        self.step = 0
        self.advance()
        if phase in ("listening", "transcribing") and self.get_settings().get_property("gtk-enable-animations"):
            self.timer = GLib.timeout_add(85, self.advance)

    def react(self):
        if not self.get_settings().get_property("gtk-enable-animations"):
            return
        self.reaction_step = 0
        if self.timer is None:
            self.timer = GLib.timeout_add(85, self.advance)

    def stop_animation(self, *_args):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None

    def advance(self):
        if self.reaction_step is not None:
            self.set_from_pixbuf(frame("react", self.reaction_step))
            self.reaction_step += 1
            if self.reaction_step >= 7:
                self.reaction_step = None
                self.step = 0
            return GLib.SOURCE_CONTINUE
        self.set_from_pixbuf(frame(self.phase, self.step))
        self.step += 1
        if self.phase not in ("listening", "transcribing"):
            self.timer = None
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE
