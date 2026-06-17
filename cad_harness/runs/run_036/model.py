from build123d import *
result = Cylinder(radius=20, height=60)

from pathlib import Path as _HarnessPath
_exports = _HarnessPath('exports')
_exports.mkdir(parents=True, exist_ok=True)
export_stl(result, _exports / 'model.stl')
export_step(result, _exports / 'model.step')
