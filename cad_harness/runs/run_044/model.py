from build123d import *
import math

# Non-functional cosplay prop inspired by the reference image: stylized sci-fi rifle shell.
# All parts are solid decorative exterior volumes; no barrel bore, firing mechanism, chamber, or functional internals.

L = 1000.0
body_len = 470.0
body_h = 86.0
body_w = 42.0

with BuildPart() as model:
    # Main white receiver body
    with Locations((40, 0, 0)):
        Box(body_len, body_w, body_h)
    with Locations((-225, 0, -8)):
        Box(130, body_w, 62)
    with Locations((275, 0, 4)):
        Box(120, body_w, 58)

    # Angled top nose / rear shoulder decorative shaping by added facets
    with Locations((-122, 0, 35)):
        Box(165, body_w + 2, 18)
    with Locations((115, 0, 47)):
        Box(250, body_w + 2, 16)

    # Front handguard with vent slots
    with Locations((330, 0, -2)):
        Box(225, 46, 64)
    for i in range(6):
        x = 245 + i * 30
        with Locations((x, -24, 13)):
            Box(9, 4, 34, rotation=(0, -18, 0), mode=Mode.SUBTRACT)
        with Locations((x, 24, 13)):
            Box(9, 4, 34, rotation=(0, -18, 0), mode=Mode.SUBTRACT)

    # Decorative top rail and small black blocks
    with Locations((75, 0, 58)):
        Box(390, 34, 10)
    for i in range(8):
        with Locations((-85 + i * 45, 0, 67)):
            Box(25, 38, 8)

    # Optic mount and rectangular sight
    with Locations((20, 0, 92)):
        Box(125, 28, 18)
    with Locations((20, 0, 126)):
        Box(95, 38, 48)
    with Locations((38, 0, 134)):
        Box(78, 40, 36, mode=Mode.SUBTRACT)
    with Locations((-24, 0, 104)):
        Cylinder(radius=9, height=44, rotation=(90, 0, 0))

    # Solid decorative muzzle and cyan ring accents, no bore
    with Locations((505, 0, 0)):
        Cylinder(radius=23, height=86, rotation=(0, 90, 0))
    with Locations((585, 0, 0)):
        Cylinder(radius=24, height=130, rotation=(0, 90, 0))
    with Locations((520, 0, 0)):
        Cylinder(radius=25, height=8, rotation=(0, 90, 0))
    with Locations((545, 0, 0)):
        Cylinder(radius=25, height=6, rotation=(0, 90, 0))

    # Magazine, angled and chunky like the image
    with Locations((110, 0, -88)):
        Box(70, 38, 150, rotation=(0, 8, 0))
    with Locations((128, 0, -93)):
        Box(44, 42, 132, rotation=(0, 8, 0), mode=Mode.SUBTRACT)
    with Locations((103, 0, -82)):
        Box(52, 34, 142, rotation=(0, 8, 0))

    # Grip and trigger guard area
    with Locations((-68, 0, -82)):
        Box(48, 34, 132, rotation=(0, -22, 0))
    with Locations((-95, 0, -34)):
        Box(105, 14, 62)
    with Locations((-89, 0, -35)):
        Cylinder(radius=26, height=16, rotation=(90, 0, 0), mode=Mode.SUBTRACT)
    with Locations((-45, 0, -30)):
        Box(18, 18, 34)

    # Skeleton stock: outer white struts with black inset void
    with Locations((-410, 0, 0)):
        Box(210, 44, 92)
    with Locations((-420, 0, 2)):
        Box(146, 48, 54, mode=Mode.SUBTRACT)
    with Locations((-500, 0, -9)):
        Box(22, 50, 118)
    with Locations((-325, 0, -24)):
        Box(135, 36, 24, rotation=(0, -15, 0))
    with Locations((-340, 0, 36)):
        Box(145, 36, 22, rotation=(0, 14, 0))

    # Cyan sci-fi accent strips and panels
    accent_positions = [(-145, -23, 22), (-35, -23, 55), (50, -23, 55), (192, -25, 50), (470, -25, 0)]
    for p in accent_positions:
        with Locations(p):
            Box(58, 3, 8)
    with Locations((-80, -24, 14)):
        Cylinder(radius=15, height=4, rotation=(90, 0, 0))
    with Locations((-80, -27, 14)):
        Cylinder(radius=8, height=5, rotation=(90, 0, 0), mode=Mode.SUBTRACT)
    with Locations((205, -24, -58)):
        Box(42, 4, 8)
    with Locations((205, -24, -80)):
        Box(42, 4, 8)

    # Emblem plate, raised triangle approximated as decorative badge
    with Locations((18, -24, -5)):
        Box(70, 4, 58)
    for i in range(3):
        ang = math.radians(120 * i + 90)
        with Locations((18 + 16 * math.cos(ang), -28, -5 + 16 * math.sin(ang))):
            Cylinder(radius=3, height=5, rotation=(90, 0, 0))

result = model.part

from pathlib import Path as _HarnessPath
_exports = _HarnessPath('exports')
_exports.mkdir(parents=True, exist_ok=True)
export_stl(result, _exports / 'model.stl')
export_step(result, _exports / 'model.step')
