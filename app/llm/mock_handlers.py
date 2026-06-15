"""Mock handlers for each LLM agent — deterministic, correct-by-construction.

Registering these on a MockLLMClient lets the whole pipeline run offline. Each
handler recognises its agent's prompt (by a marker in the system/user text) and
returns a canned-but-correct JSON response.
"""

from __future__ import annotations

import json
import re
from typing import Optional


def cleanup_handler(prompt: str, system: Optional[str]) -> Optional[str]:
    """Mock for the Cleanup Agent: apply a fixed set of OCR repairs.

    Deterministic — applies known OCR corrections by simple substitution so the
    pipeline runs without Groq. Real cleanup quality is the Groq backend's job;
    this only proves wiring + change-log shape.
    """
    if not system or "OCR cleanup specialist" not in system:
        return None

    # Pull the OCR text out of the prompt (between the --- fences).
    m = re.search(r"---\n(.*?)\n---", prompt, re.DOTALL)
    text = m.group(1) if m else prompt

    # Known deterministic OCR repairs (the noise we actually observed on ICICI p.5).
    repairs = [
        ("ICIC!", "ICICI", "exclamation misread for final I in known entity name"),
        ("ICIC1", "ICICI", "digit 1 misread for final I in known entity name"),
        ("subrnission", "submission", "rn->m OCR confusion"),
        ("Suppl1er", "Supplier", "digit 1 inside known defined term"),
    ]
    changes = []
    corrected = text
    for frm, to, reason in repairs:
        if frm in corrected:
            corrected = corrected.replace(frm, to)
            changes.append({"from": frm, "to": to, "reason": reason})

    # Strip lone stray icon glyphs (© ® on their own line) left by cover/iconography.
    cleaned_lines = []
    for line in corrected.splitlines():
        if line.strip() in {"©", "®", ")", "("}:
            changes.append({"from": line.strip(), "to": "", "reason": "stray icon glyph removed"})
            continue
        cleaned_lines.append(line)
    corrected = "\n".join(cleaned_lines)

    return json.dumps({"corrected_text": corrected, "changes": changes})


def register_all(mock) -> None:
    """Register every agent's mock handler on a MockLLMClient."""
    mock.register("cleanup", cleanup_handler)
