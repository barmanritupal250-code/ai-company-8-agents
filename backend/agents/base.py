"""Base agent definition contract."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentSpec:
    id: str
    number: int
    name: str
    role: str
    short_label: str
    description: str
    accent_color: str
    system_instructions: str
    skills: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    allowed_actions: list[str] = field(default_factory=list)
    forbidden_actions: list[str] = field(default_factory=list)
    default_permissions_summary: str = ""
    reports_to: str = "ceo"

    def to_agent_doc(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "number": self.number,
            "name": self.name,
            "role": self.role,
            "short_label": self.short_label,
            "description": self.description,
            "accent_color": self.accent_color,
            "system_instructions": self.system_instructions,
            "skills": self.skills,
            "tools": self.tools,
            "reports_to": self.reports_to,
            "paused": False,
            "disabled": False,
            "current_task_id": None,
            "tasks_completed": 0,
            "tasks_failed": 0,
            "error_history": [],
            "budget_used_usd": 0.0,
        }

    def to_role_doc(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "role": self.role,
            "reports_to": self.reports_to,
            "number": self.number,
        }

    def to_permission_doc(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "allowed_actions": self.allowed_actions,
            "forbidden_actions": self.forbidden_actions,
            "summary": self.default_permissions_summary,
            "can_approve_tasks": False,
            "can_modify_permissions": False,
            "can_bypass_ceo": False,
            "can_read_secrets": False,
        }
