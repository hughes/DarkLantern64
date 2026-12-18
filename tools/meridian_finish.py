"""Cook a one-dimensional room reflection across three bevel profiles."""
from math import exp


def sample(s, t, power, lamps=4):
    """Latitude along the rose-to-clock axis, bevel distance across the ring.

    Warm bands represent the sconces and the central amber glass. The cool
    end is a broad reflection of the rose with narrow dark mullions. Two
    transparent rows let other props in the same batch retain vertex colors.
    """
    if t < 2:
        return 0
    face, step = divmod(t-2, 10)
    sun = power*.25
    def lobe(x, width):
        return exp(-((s-x)/width)**2)
    # Keep the bright ridge several samples wide. Single-row pinstripes
    # shimmer on a bevel that is only two or three screen pixels across.
    bevel = (.91, 1.09, 1.15, 1.1, .99, .83, .63, .48, .51, .62)[step]
    gain = bevel * (1, .88, .64)[face]
    room = lamps*.25
    warm = (27 + 11*room + 56*sun + room*(62*lobe(5.5,3.4) + 42*lobe(17,4.8)))*gain
    # Long shaft of light from the sun, plus two smaller reflected lamps.
    shine = (sun*(168*lobe(14,1.3) + 62*lobe(14,3.1))
             + room*(123*lobe(4,1.2) + 105*lobe(21,1.17))) * gain
    moon = (33*lobe(25,4.8)+168*lobe(29,1.9)+76*lobe(26,.95))*bevel
    rim = (.6,.5,.17,0,0,0,0,0,.08,.27)[step] * (20+35*sun+35*lobe(26,4))
    rgb = (warm+1.48*shine+.73*moon+rim,
           .51*warm+1.05*shine+moon+.88*rim,
           .15*warm+.56*shine+1.48*moon+.54*rim)
    r,g,b = (max(0,min(31,round(c*31/255))) for c in rgb)
    return (r<<11)|(g<<6)|(b<<1)|1


def header():
    lines=["static const uint16_t brass_map[9][32*32] __attribute__((aligned(16))) = {"]
    for p in range(9):
        lines.append("    {")
        for t in range(32):
            lines.append("        "+",".join(str(sample(s,t,max(p-4,0),min(p,4))) for s in range(32))+",")
        lines.append("    },")
    return "\n".join([*lines,"};",""])
