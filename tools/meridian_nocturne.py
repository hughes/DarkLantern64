"""Nocturne. A 30 fps camera path and lamp cues for the Meridian Chamber."""
import math


FPS = 30
# These are the twelve warm lights from Scene.lighting(), in ROM order.
(SUN, DESK, STAIR, GALLERY, WEST_DOOR, WEST_NAVE, WEST_PIER, WEST_GATE,
 EAST_DOOR, EAST_NAVE, EAST_PIER, EAST_GATE) = range(12)

# Name, length in frames, eye endpoints, focus endpoints, lamp cues.
# A cue (light, first frame, spacing) moves through four quarter steps.
# Positions here are world-space eye heights in the game's Y-up coordinates.
SHOTS = (
    ("Last bell", 84,
     (-1.07, 4.61, -5.44), (.91, 2.96, -3.57), (.48, 2.75, 5.78), (-.37, 2.57, 4.53),
     ((WEST_DOOR, 21, 6), (EAST_DOOR, 30, 6), (WEST_NAVE, 41, 6), (EAST_NAVE, 51, 6))),
    ("Surveyor", 48,
     (6.55, 1.42, 8.89), (6.12, .83, 7.78), (5.42, .61, 6.2), (5.35, .48, 6.55),
     ((STAIR, 13, 7),)),
    ("Gallery", 54,
     (.41, 5.09, -2.65), (1.13, 3.91, -2.17), (5.05, 4.17, -4.67), (4.25, 2.72, -2.47),
     ((GALLERY, 7, 6), (EAST_PIER, 22, 6))),
    ("Archive", 72,
     (-3.15, 1.69, 1.52), (-4.58, 1.34, .016), (-5.37, 2.25, -1.46), (-6.55, 1.32, -.66),
     ((WEST_PIER, 7, 6), (DESK, 32, 7))),
    ("Threshold", 57,
     (.84, 2.93, -3), (-.24, 1.71, -4.14), (.26, 2.14, -8.48), (0, 2.42, -8.84),
     ((EAST_GATE, 9, 6), (WEST_GATE, 23, 6))),
    # Look back from the gate as the watchman rounds the northwest
    # corner. Keep the armillary in frame through the last four fades.
    ("Watch", 102,
     (-.36, 1.38, -5.93), (1.25, 1.74, -6.58), (-1.52, 1.21, -3.09), (-.48, 1.04, -4.18),
     ((SUN, 15, 8),)),
    ("Winter light", 96,
     (3.37, 1.57, .76), (2.25, 2.52, -1.19), (-2.21, 2.72, -3.18), (-.08, 6.49, -8.92),
     ()),
    ("First spark", 90,
     (1.68, 2.3, .477), (-1.35, 1.175, .745), (0, 1.758, -1.174), (-.15, 1.97, -1.32),
     ((SUN, 24, 8),)),
    ("Book of hours", 78,
     (-5, 1.42, .07), (-3.04, 1.87, 1.58), (-6.24, 1.22, -.24), (-5.18, 2.61, -2.42),
     ((DESK, 9, 7), (WEST_PIER, 44, 7))),
    ("Eastern aisle", 69,
     (1.15, 3.1, -1.47), (1.26, 5.18, -3.68), (4.42, 2.09, -1.84), (6.31, 5.14, -6.86),
     ((EAST_PIER, 8, 7), (GALLERY, 36, 7))),
    ("Bail", 36,
     (6.65, .66, 7.19), (7.31, .95, 7.94), (5.43, .42, 6.6), (5.11, .77, 6.21),
     ((STAIR, 6, 6),)),
    ("Reflection", 48,
     (.63, 1.42, 4.02), (-.5, 1.93, 2.94), (1.11, 2.995, 9.346), (-1.23, 3.26, 9.227),
     ((EAST_DOOR, 7, 6), (WEST_DOOR, 21, 6))),
    ("Gate", 81,
     (-1.78, 2.04, -5.43), (.782, 2.2, -3.51), (-1.908, 2.24, -7.74), (1.98, 3.32, -7.85),
     ((WEST_GATE, 8, 7), (EAST_GATE, 43, 7))),
    ("Nave", 105,
     (-1.08, 1.18, 9.54), (.63, 2.11, 5.87), (.44, 2.21, -2.83), (-1.232, 3.061, -3.16),
     ((WEST_NAVE, 16, 8), (EAST_NAVE, 29, 8))),
)


def nocturne_views(stride=1):
    """Sample the full camera and lighting timeline at the requested frame stride."""
    if type(stride) is not int or stride < 1:
        raise ValueError("Expected a positive integer frame stride")
    views = []
    frame = 0
    levels = [4] * 12
    for name, length, start, end, look, finish, cues in SHOTS:
        # Keep both the simulation clock and the fades independent of sampling.
        changes = [(lamp, range(first, first+4*spacing, spacing), -1 if levels[lamp] else 1)
                   for lamp, first, spacing in cues]
        for i in range(length):
            for lamp, times, delta in changes:
                if i in times:
                    levels[lamp] += delta
            if frame % stride == 0:
                t = (i+.5)/length
                u = t if name == "Watch" else .35*t+.65*t*t*(3-2*t)
                eye = [a+(b-a)*u for a,b in zip(start,end)]
                if name == "First spark":
                    eye[2] += .41*math.sin(math.pi*t)
                x,y,z = (a+(b-a)*u-p for a,b,p in zip(look,finish,eye))
                views.append(dict(id=f"nocturne-{frame:04d}", shot=name,
                                  position=[eye[0], eye[1]-1.5, eye[2]],
                                  yaw=math.degrees(math.atan2(x,z)),
                                  pitch=math.degrees(math.atan2(y,math.hypot(x,z))),
                                  animation_time=frame/FPS, levels=levels.copy()))
            frame += 1
    return views
