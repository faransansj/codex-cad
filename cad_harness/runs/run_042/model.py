from build123d import *

result = Box(20, 20, 20)

from pathlib import Path as _HarnessPath
_exports = _HarnessPath('exports')
_exports.mkdir(parents=True, exist_ok=True)
export_stl(result, _exports / 'model.stl')
export_step(result, _exports / 'model.step')
