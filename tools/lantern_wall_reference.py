"""Offline diffuse reference for a carved stone compass on a masonry wall.

Local metres, X right, Y up, relief toward +Z. The height field is only used
for the bake. Each sample sees a flat ambient term, a directional moon and
two point lamps. Direct light uses the game's cosine and radial falloff with
height-field shadow rays. A short, sparse diffuse gather approximates one
local bounce. There are no off-wall reflectors, specular terms or moving
occluders. These are linear RGB values in the game's lighting units.
"""
from math import ceil, cos, floor, hypot, pi, sin, sqrt

WALL_WIDTH, WALL_HEIGHT = 4.0, 2.0
AMBIENT = (0.020, 0.029, 0.050)
MOON_DIRECTION = (-0.24, 0.81, 0.53)
MOON_COLOR, MOON_INTENSITY = (0.35, 0.52, 0.90), 0.32
LAMP_RADIUS = 3.5
LAMPS = (
    ((-1.25, 0.35, 0.78), (1.0, 0.43, 0.13), 2.8),
    ((1.25, -0.20, 0.78), (0.22, 0.67, 1.0), 2.45),
)


def _stone(x, y):
    """Return surface height and linear diffuse reflectance."""
    r = hypot(x, y)
    grain = sin(38*x + 5*sin(15*y)) * cos(52*y - 6*x) + 0.55*sin(109*x + 94*y)
    if r > 0.84:
        # Staggered ashlar courses with worn bevels and recessed mortar.
        u, v = x / 0.81, y * 3 + 0.5
        u += floor(v) * 0.5
        block = sin(15*floor(u) + 28*floor(v))
        edge = min(0.81 * abs(u - round(u)), abs(v - round(v)) / 3) + 0.004*grain
        if edge < 0.014:
            return 0.002*grain, (0.155, 0.139, 0.110)
        z = 0.049 + 0.009*block - max(0.0, 0.050 - edge)
        rgb = (0.365 + 0.075*block, 0.318 + 0.031*block, 0.276 - 0.026*block)
    elif r > 0.604:
        # A stepped rim and a raised inner bead around the recessed field.
        z = 0.100 + max(0.0, 0.094 - 1.3*abs(r - 0.756), 0.051 - 1.5*abs(r - 0.646))
        rgb = (0.56, 0.412, 0.225) if r < 0.685 else (0.51, 0.423, 0.308)
    else:
        # Four long points and four shorter points, cut into planar facets.
        u, v = max(abs(x), abs(y)), min(abs(x), abs(y))
        cardinal = 1 - u / 0.588 - v / 0.184
        diagonal = 1 - (u + v) / 0.638 - (u - v) / 0.246
        facet = max(cardinal, diagonal)
        if r < 0.121:
            z, rgb = 0.186 + sqrt(0.121**2 - r*r), (0.70, 0.425, 0.122)
        elif facet > 0:
            z = 0.122 + 0.163*facet
            rgb = (0.65, 0.480, 0.228) if cardinal > diagonal else (0.46, 0.288, 0.118)
        else:
            z, rgb = 0.082, (0.092, 0.156, 0.161)
    return z + 0.003*grain, tuple(c * (1 + 0.083*grain) for c in rgb)


def _unit(x, y, z):
    length = hypot(x, y, z)
    return x / length, y / length, z / length


def _points(w, h):
    return [((i + 0.5)*WALL_WIDTH/w - WALL_WIDTH/2, WALL_HEIGHT/2 - (j + 0.5)*WALL_HEIGHT/h)
            for j in range(h) for i in range(w)]


def _bake_grid(w, h):
    dx, dy = WALL_WIDTH/w, WALL_HEIGHT/h
    points = _points(w, h)
    heights, colors = zip(*(_stone(x, y) for x, y in points))
    top = max(heights)
    normals = []
    for p in range(w*h):
        j, i = divmod(p, w)
        left, right = max(i-1, 0), min(i+1, w-1)
        above, below = max(j-1, 0), min(j+1, h-1)
        nx = (heights[j*w + left] - heights[j*w + right]) / ((right-left)*dx)
        ny = (heights[below*w + i] - heights[above*w + i]) / ((below-above)*dy)
        normals.append(_unit(nx, ny, 1.0))

    def visible(p, x, y, z):
        # March toward a light or a neighbouring patch one grid cell at a
        # time. Stop above the highest relief or outside the panel.
        row, col = divmod(p, w)
        u, v = x/dx, -y/dy
        steps = max(abs(u), abs(v))
        if steps <= 1:
            return True
        du, dv, dz = u/steps, v/steps, z/steps
        height = heights[p]
        for k in range(1, ceil(steps)):
            height += dz
            if height >= top:
                break
            i, j = round(col + k*du), round(row + k*dv)
            if not (0 <= i < w and 0 <= j < h):
                break
            if heights[j*w + i] > height + 0.001:
                return False
        return True

    def direct(p, x, y, z):
        nx, ny, nz = normals[p]
        dot = x*nx + y*ny + z*nz
        return dot / hypot(x, y, z) if dot > 0 and visible(p, x, y, z) else 0.0

    # Retain all nine channels through the bounce so a lamp can be dimmed
    # without changing any of the other two contributions.
    lit = []
    for p, (x, y) in enumerate(points):
        moon = MOON_INTENSITY * direct(p, *MOON_DIRECTION)
        irradiance = [a + moon*c for a, c in zip(AMBIENT, MOON_COLOR)]
        for (lx, ly, lz), rgb, power in LAMPS:
            delta = lx-x, ly-y, lz-heights[p]
            falloff = max(0.0, 1 - hypot(*delta)/LAMP_RADIUS)
            light = power * falloff**2 * direct(p, *delta)
            irradiance.extend(c*light for c in rgb)
        lit.append([a*b for a, b in zip(irradiance, colors[p]*3)])

    # Eight nearby patches at roughly one output texel spacing. Use a
    # bounded disk form factor (cosines, area and distance) for each.
    sx, sy = max(1, round(0.0625/dx)), max(1, round(0.0625/dy))
    area = sx*sy*dx*dy
    offsets = [(u, v) for u in (-sx, 0, sx) for v in (-sy, 0, sy) if u or v]
    for p, sample in enumerate(lit):
        out = sample.copy()
        j, i = divmod(p, w)
        nx, ny, nz = normals[p]
        for u, v in offsets:
            if not (0 <= i+u < w and 0 <= j+v < h):
                continue
            q = p + u + v*w
            x, y, z = u*dx, -v*dy, heights[q] - heights[p]
            mx, my, mz = normals[q]
            a, b = nx*x + ny*y + nz*z, -(mx*x + my*y + mz*z)
            if a <= 0 or b <= 0 or not visible(p, x, y, z):
                continue
            d2 = x*x + y*y + z*z
            weight = a*b/d2 * area/(pi*d2 + area)
            for k in range(9):
                out[k] += colors[p][k % 3] * lit[q][k] * weight
        yield out


def _integrate(width, height, lighting):
    """Average at least 256 by 128 samples before any display transform."""
    if any(type(n) is not int or n <= 0 for n in (width, height)):
        raise ValueError("Expected positive integer texture dimensions")
    sx, sy = ceil(256/width), ceil(128/height)
    w, h = sx*width, sy*height
    channels = 9 if lighting else 3
    samples = _bake_grid(w, h) if lighting else (_stone(x, y)[1] for x, y in _points(w, h))
    sums = [[0.0]*channels for _ in range(width*height)]
    for p, sample in enumerate(samples):
        j, i = divmod(p, w)
        total = sums[(j//sy)*width + i//sx]
        for k in range(channels):
            total[k] += sample[k]
    return tuple([tuple(c/(sx*sy) for c in total[k:k+3]) for total in sums]
                 for k in range(0, channels, 3))


def albedo(width=64, height=32):
    """Return unlit linear RGB reflectance, row-major from top left."""
    return _integrate(width, height, False)[0]


def bake(width=64, height=32):
    """Return base, left and right linear RGB lists, row-major from top left.

    The panel remains 4 by 2 metres even with unequal texel dimensions.
    """
    return _integrate(width, height, True)
