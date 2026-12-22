"""The Belfry gallery. Both windows look into one continuous exterior."""

from itertools import pairwise
from math import cos, sin, tau

if __package__:
    from . import window_room
else:
    import window_room


CENTERS = (-3.5, 3.5)
BAY_WIDTH = 5.1
HALF_WIDTH = CENTERS[1] + BAY_WIDTH / 2
PIER = CENTERS[1] - BAY_WIDTH / 2
HEIGHT = 3.65
DEPTH = 4.6


def _shell(room):
    w, d, h = HALF_WIDTH, DEPTH, HEIGHT
    room.solid("floor", (0, -0.1, d / 2), (w, 0.1, d / 2))
    room.solid("ceiling", (0, h + 0.1, d / 2), (w, 0.1, d / 2))
    room.solid("back", (0, h / 2, d + 0.1), (w, h / 2, 0.1))
    room.solid("left", (-w - 0.1, h / 2, d / 2), (0.1, h / 2, d / 2))
    room.solid("right", (w + 0.1, h / 2, d / 2), (0.1, h / 2, d / 2))
    room.solid("windows", (0, h / 2, -0.07), (w, h / 2, 0.03))
    room.solid("desk", (0, 0.375, 0.5), (w, 0.375, 0.5))
    # Leave both sills reachable and keep the camera clear of the brass
    # trim when the player walks along the top of the desk.
    room.solid("pier", (0, h / 2, 0.07), (1.58, h / 2, 0.07))
    for x, side in ((-5.735, "west"), (5.735, "east")):
        room.solid(side + "-jamb", (x, h / 2, 0.07), (0.315, h / 2, 0.07))

    room.plane("tiles", (-w, 0, d), (w, 0, d), (w, 0, 0), (-w, 0, 0), 12, 4, (10, 4))
    room.plane("walnut", (-w, h, 0), (w, h, 0), (w, h, d), (-w, h, d), 4, 2, (7, 6))
    corners = [(w, 0), (w, d), (-w, d), (-w, 0)]
    for (x, z), (u, v) in pairwise(corners):
        n = 4 if x == u else 8
        for lo, hi, mat, rows, repeat in (
            (0, 1, "walnut", 1, (n, 1)),
            (1, 1.09, "filigree", 1, (3 * n, 1)),
            (1.09, h, "damask", 2, (1.5 * n, 4)),
        ):
            room.plane(mat, (x, lo, z), (u, lo, v), (u, hi, v), (x, hi, z), n, rows, repeat)


def _pier(room):
    """Join the two desks and put a brass compass rose between the arches."""
    w = PIER
    room.plane("walnut", (-w, 0.75, 1), (w, 0.75, 1), (w, 0.75, 0), (-w, 0.75, 0), 4, 3, (1, 2))
    for lo, hi, mat, repeat in (
        (0, 0.58, "walnut", 1),
        (0.58, 0.63, "ebony", 1),
        (0.63, 0.72, "filigree", 5),
        (0.72, 0.75, "brass", 1),
    ):
        room.plane(mat, (-w, lo, 1), (w, lo, 1), (w, hi, 1), (-w, hi, 1), 2, 1, (repeat, 1))
    room.plane("damask", (-w, 0.75, 0), (w, 0.75, 0), (w, HEIGHT, 0), (-w, HEIGHT, 0), 2, 2, (3, 5))
    for x in (-0.83, 0.83):
        room.plane(
            "brass",
            (x - 0.02, 0.75, 0.02),
            (x + 0.02, 0.75, 0.02),
            (x + 0.02, HEIGHT, 0.02),
            (x - 0.02, HEIGHT, 0.02),
        )

    def radial(i, radius):
        angle = tau * i / 16
        return (round(radius * cos(angle), 5), round(1.86 + radius * sin(angle), 5), 0.035)

    rays = [radial(i, (0.635, 0.175, 0.43, 0.175)[i % 4]) for i in range(16)]
    for i, point in enumerate(rays):
        mat = "gold" if i % 2 else "brass"
        room.faces[mat].append((((0, 1.86, 0.17), ()), (rays[i - 1], ()), (point, ())))
        room.plane("brass", radial(i - 1, 0.69), radial(i, 0.69), radial(i, 0.66), radial(i - 1, 0.66))
    room.light("compass", (0, 2.35, 1.08), (1, 0.52, 0.2), 3.4, 1.7)


def _bay(room, center, dress):
    # Keep the original arch profile and ledge, right down to the UVs.
    bay = window_room._Room({"entities": []}, room.directory)
    bay.textured = room.textured
    window_room._window(bay)
    dress(bay)
    for name, faces in bay.faces.items():
        for face in faces:
            room.faces[name].append([((round(x + center, 5), y, z), uv) for (x, y, z), uv in face])
    for light in bay.scene["entities"]:
        light["transform"]["position"][0] += center
        room.scene["entities"].append(light)


def furnish(scene, directory):
    """Add the gallery and write only its OBJ meshes. Reuse the original five tiles."""
    room = window_room._Room(scene, directory)
    for name, width, height in (
        ("walnut", 64, 32),
        ("tiles", 32, 32),
        ("damask", 32, 32),
        ("filigree", 32, 16),
        ("manuscript", 32, 32),
    ):
        room.material("gallery-" + name, (1, 1, 1))
        scene["materials"][-1]["texture"] = {
            "uri": f"window_study/room-{name}.png",
            "width": width,
            "height": height,
            "format": "RGBA16",
        }
        room.textured.add(name)
    room.material("gallery-ebony", (0.145, 0.124, 0.14))
    room.material("gallery-stone", (0.38, 0.355, 0.34))
    room.material("gallery-brass", (0.71, 0.452, 0.168))
    room.material("gallery-gold", (0.92, 0.65, 0.31), (0.18, 0.09, 0.01))
    room.material("gallery-wax", (0.9, 0.725, 0.472), (0.26, 0.114, 0.025))
    room.material("gallery-flame", (0, 0, 0), (1, 0.925, 0.56))
    room.material("gallery-glass", (0.4, 0.2, 0.04), (0.86, 0.55, 0.18))
    room.material("gallery-vellum", (0.8, 0.635, 0.36))
    room.material("gallery-leather", (0.5, 0.095, 0.047))
    _shell(room)
    _pier(room)
    _bay(room, CENTERS[0], window_room._candles)
    _bay(room, CENTERS[1], window_room._folio)
    room.light("east", (2.65, 2.1, 0.48), (0.22, 0.49, 1), 4, 1.45)
    room.light("reading", (4.98, 1.8, 1.8), (1, 0.49, 0.13), 3.6, 2.35)
    room.faces = {"gallery-" + name: faces for name, faces in room.faces.items()}
    room.textured = {"gallery-" + name for name in room.textured}
    room.write()
