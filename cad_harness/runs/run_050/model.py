from build123d import *
import math

parts = {}
body = Box(20.000000, 8.000000, 8.000000)
body = fillet(body.edges(), radius=1.000000)
body = Pos(0.000000, 0.000000, 0.000000) * body
parts['body'] = body
barrel = Rot(0, 90, 0) * Cylinder(radius=1.000000, height=22.000000)
barrel = Pos(10.000000, 0.000000, 0.000000) * barrel
parts['barrel'] = barrel
result = parts['body']
result = result + parts['barrel']

from pathlib import Path as _HarnessPath
_exports = _HarnessPath('exports')
_exports.mkdir(parents=True, exist_ok=True)
export_stl(result, _exports / 'model.stl')
export_step(result, _exports / 'model.step')
