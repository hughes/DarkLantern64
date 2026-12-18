"""Fit fixed texture indices and a relightable table for two independent lamps.

Each input layer contains one row-major sequence of linear RGB triples. Group
texels by display-space error before RGB555 quantization. Store their average
linear responses so arbitrary lamp weights can be applied before display mapping.
"""
import math


def _mean(rows):
    return tuple(math.fsum(channel) / len(rows) for channel in zip(*rows))


def _cluster(points, count):
    # Farthest-first seeds. Ties follow row-major order. Stop when every
    # distinct appearance already has a center, even for a mostly empty tile.
    middle = _mean(points)
    seed = max(points, key=lambda p: math.dist(p, middle))
    centers = [seed]
    nearest = [math.dist(p, seed) for p in points]
    while len(centers) < count:
        farthest = max(range(len(points)), key=nearest.__getitem__)
        if nearest[farthest] == 0:
            break
        seed = points[farthest]
        centers.append(seed)
        nearest = [min(d, math.dist(p, seed)) for p, d in zip(points, nearest)]

    # Lloyd refinement minimizes squared distance over the sampled views.
    # Bound cook time and keep the earlier center in a tie.
    previous = None
    for _ in range(8):
        indices = bytes(min(range(len(centers)), key=lambda i: math.dist(p, centers[i]))
                        for p in points)
        if indices == previous:
            break
        previous = indices
        groups = [[] for _ in centers]
        for i, point in zip(indices, points):
            groups[i].append(point)
        centers = [_mean(group) if group else center for group, center in zip(groups, centers)]
    return indices


def _fit(layers, count, states):
    if type(count) is not int or not 1 <= count <= 256:
        raise ValueError("Palette size must be an integer from 1 to 256")
    if len(layers) != 3 or not layers[0] or any(len(layer) != len(layers[0]) for layer in layers):
        raise ValueError("Expected equal, nonempty base, left and right layers")

    rows, points = [], []
    for pixels in zip(*layers):
        if any(len(rgb) != 3 for rgb in pixels):
            raise ValueError("Expected RGB triples")
        row = tuple(float(value) for rgb in pixels for value in rgb)
        if not all(0 <= value <= 1 for value in row):
            raise ValueError("Expected normalized linear responses in [0, 1]")
        rows.append(row)
        points.append(tuple(math.sqrt(min(1.0, row[c] + left * row[c + 3] + right * row[c + 6]))
                            for left, right in states for c in range(3)))

    indices = _cluster(points, count)
    groups = [[] for _ in range(count)]
    for index, row in zip(indices, rows):
        groups[index].append(row)
    return indices, [_mean(group) if group else (0.0,) * 9 for group in groups]


def fit(layers, count):
    """Fit both off, each alone and both on with equal weight.

    Return unpacked index bytes and count tuples of (base, left, right) RGB
    coefficients, nine linear floats per entry. Unused entries are zero.
    """
    return _fit(layers, count, ((0, 0), (1, 0), (0, 1), (1, 1)))


def fit_rgb(layers, count):
    """Baseline with the same table and optimizer, grouping only by both-on RGB."""
    return _fit(layers, count, ((1, 1),))
