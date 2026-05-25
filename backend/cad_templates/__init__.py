from collections.abc import Callable
from typing import Any

from cad_templates import electronics_enclosure, pcb_mounting_plate, simple_bracket


TemplateGenerator = Callable[[dict[str, Any], dict[str, Any]], str]


TEMPLATES: dict[str, TemplateGenerator] = {
    "electronics_enclosure": electronics_enclosure.generate_model_code,
    "pcb_mounting_plate": pcb_mounting_plate.generate_model_code,
    "simple_bracket": simple_bracket.generate_model_code,
}


def get_template(part_type: str) -> TemplateGenerator | None:
    return TEMPLATES.get(part_type)


def supported_part_types() -> list[str]:
    return sorted(TEMPLATES)

