from build123d import *
import math

# Non-functional cosplay prop inspired by SIG556 Classic proportions.
# Simplified exterior-only solid: no moving parts, barrel bore, trigger mechanism, or functional internals.

# Main receiver and handguard
upper_receiver = Pos(-80, 0, 0) * Box(260, 42, 62)
lower_receiver = Pos(-110, 0, -38) * Box(190, 38, 44)
handguard = Pos(105, 0, -2) * Box(300, 48, 58)
front_cap = Pos(260, 0, -2) * Box(18, 52, 62)

# Barrel represented as a solid, non-bored cosmetic rod
barrel = Pos(420, 0, 2) * Rot(0, 90, 0) * Cylinder(radius=10, height=300)
muzzle_tip = Pos(580, 0, 2) * Rot(0, 90, 0) * Cylinder(radius=15, height=42)

# Top rail and sight blocks
rail = Pos(30, 0, 43) * Box(520, 24, 12)
rear_sight = Pos(-195, 0, 68) * Box(38, 22, 34)
front_sight = Pos(270, 0, 68) * Box(34, 22, 42)

# Stock assembly, simplified folded/solid style profile
stock_bar = Pos(-405, 0, -4) * Box(300, 34, 38)
butt_plate = Pos(-560, 0, -2) * Box(32, 58, 110)
stock_neck = Pos(-245, 0, -6) * Box(54, 38, 44)

# Grip, magazine, and trigger guard are solid exterior shapes
pistol_grip = Pos(-150, 0, -105) * Rot(0, 0, -12) * Box(50, 36, 115)
magazine = Pos(-5, 0, -118) * Rot(0, 0, -8) * Box(70, 38, 150)
trigger_guard = Pos(-95, 0, -72) * Box(72, 16, 34)
trigger_guard_cut = Pos(-95, 0, -72) * Box(48, 20, 18)
trigger_guard_shell = trigger_guard - trigger_guard_cut

# Cosmetic side details, raised rather than functional
selector_left = Pos(-155, -23, -18) * Rot(90, 0, 0) * Cylinder(radius=10, height=4)
ejection_panel = Pos(-60, -24, 8) * Box(92, 4, 28)
charging_handle = Pos(-30, 28, 35) * Box(80, 10, 14)

handguard_ribs = []
for x in [-20, 25, 70, 115, 160, 205]:
    handguard_ribs.append(Pos(x, -28, 20) * Box(10, 6, 44))
    handguard_ribs.append(Pos(x, 28, 20) * Box(10, 6, 44))

parts = [
    upper_receiver,
    lower_receiver,
    handguard,
    front_cap,
    barrel,
    muzzle_tip,
    rail,
    rear_sight,
    front_sight,
    stock_bar,
    butt_plate,
    stock_neck,
    pistol_grip,
    magazine,
    trigger_guard_shell,
    selector_left,
    ejection_panel,
    charging_handle,
]
parts.extend(handguard_ribs)

result = Compound(parts)

from pathlib import Path as _HarnessPath
_exports = _HarnessPath('exports')
_exports.mkdir(parents=True, exist_ok=True)
export_stl(result, _exports / 'model.stl')
export_step(result, _exports / 'model.step')
