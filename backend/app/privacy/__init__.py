"""Consent domain: which purposes gate health processing (FR-001).

PDP-001 requires each purpose to be asked separately, so the gate names the
purposes it depends on instead of treating any consent as good enough.
"""

from __future__ import annotations

# A health question may only be asked once both the service consent and the
# cross-border transfer consent are active. Research and LLM consent are
# deliberately absent: PDP-002 says refusing those must not reduce core
# functionality.
HEALTH_PURPOSES = ("service", "cross_border")

# PRD I3 check constraint on consents.purpose.
ALL_PURPOSES = ("service", "research", "llm", "cross_border")
