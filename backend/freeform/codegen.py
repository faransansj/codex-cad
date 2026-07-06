from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from llm_provider import provider_from_environment


def generate_code(decomposition: dict[str, Any]) -> str:
    provider = provider_from_environment()
    prompt = f"""Generate model.py from this decomposition JSON only:

{_json(decomposition)}
"""
    raw = provider.complete(prompt, system_prompt=SYSTEM_PROMPT)
    code = normalize_dimension_constants(extract_python_code(raw))
    if not code.strip():
        raise ValueError("LLM did not return Python code.")
    return code


def repair_code(script: str, feedback: str, decomposition: dict[str, Any], attempt: int) -> str:
    provider = provider_from_environment()
    prompt = f"""Repair this build123d script with the minimal necessary change.
Return ONLY one Python code block.

Attempt: {attempt}
Feedback:
{feedback}

Decomposition JSON:
{_json(decomposition)}

Script:
```python
{script}
```
"""
    return normalize_dimension_constants(extract_python_code(provider.complete(prompt, system_prompt=SYSTEM_PROMPT)))


def extract_python_code(text: str) -> str:
    match = re.search(r"```(?:python)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    return (match.group(1) if match else text).strip()


def normalize_dimension_constants(code: str) -> str:
    lines: list[str] = []
    constant_pattern = re.compile(r"^([A-Z][A-Z0-9_]*(?:_MM|MM|DIAMETER|HEIGHT|WIDTH|LENGTH|DEPTH|RADIUS)[A-Z0-9_]*)\s*=\s*(-?\d+)(\s*(?:#.*)?)$")
    for line in code.splitlines():
        match = constant_pattern.match(line)
        if match:
            line = f"{match.group(1)} = {match.group(2)}.0{match.group(3)}"
        lines.append(line)
    return "\n".join(lines).strip()


def _json(value: Any) -> str:
    import json

    return json.dumps(value, indent=2, sort_keys=True)


def _build123d_version() -> str:
    requirements = Path(__file__).resolve().parents[2] / "requirements.txt"
    if requirements.exists():
        for line in requirements.read_text(encoding="utf-8").splitlines():
            if line.startswith("build123d=="):
                return line.split("==", 1)[1].strip()
    return "unknown"


SYSTEM_PROMPT = f"""You generate build123d Python for a single CAD part.
build123d API version pinned in this repo: {_build123d_version()}.
Allowed API cheat-sheet: BuildPart, Box, Cylinder, Hole, fillet, chamfer, Locations,
GridLocations, extrude, revolve, sweep, loft, shell, mirror, Pos, Rot, Mode,
export_step, export_stl.
Respond with ONLY a Python code block, no prose.
All dimensions must come from the constants block; no magic numbers in geometry calls.
Write dimensional constants as float literals, for example OUTER_DIAMETER_MM = 10.0.
Fillet/chamfer guidance:
- Do not blindly fillet every edge of thin or holed solids; build123d may raise "Failed creating a fillet".
- Prefer selecting simple exterior edges, or wrap optional fillets in try/except ValueError and keep the unfilleted valid result if they fail.
- For thin plates, fillet radius must be less than half the smallest local thickness.
Example:
try:
    result = fillet(result.edges().filter_by(Axis.Z), radius=FILLET_RADIUS_MM)
except ValueError:
    pass
The script must:
- import from build123d only, plus math if needed
- define top-of-file constants for every dimension in decomposition parameters
- build features in depends_on topological order
- assign final Part to result
- not perform file I/O; the harness appends the audited STEP/STL export footer
"""
