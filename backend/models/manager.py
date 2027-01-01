"""Server-side AI Model Manager with fallback config, honest status, and cost metering."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from backend.audit.logger import AuditLogger
from backend.budget.controller import BudgetController
from backend.config import Settings
from backend.database import BaseStore, gen_id, now_iso

# Approximate USD per 1K tokens (used solely for cost estimation when live calls occur).
MODEL_PRICING_PER_1K: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.00015, 0.00060),
    "gemini-2.5-pro": (0.00125, 0.00500),
    "gpt-4o-mini": (0.00015, 0.00060),
    "gpt-4o": (0.00250, 0.01000),
    "claude-3-5-sonnet": (0.00300, 0.01500),
    "none": (0.0, 0.0),
}


class AIModelManager:
    def __init__(self, store: BaseStore, settings: Settings, budget: BudgetController, audit: AuditLogger):
        self.store = store
        self.settings = settings
        self.budget = budget
        self.audit = audit
        if not self.store.get("system_settings", "model_config"):
            self.store.set(
                "system_settings",
                "model_config",
                {
                    "default_provider": settings.default_model_provider,
                    "default_model": settings.default_model_name,
                    "fallback_provider": settings.fallback_model_provider,
                    "fallback_model": settings.fallback_model_name,
                    "per_agent_overrides": {},
                    "rate_limit_rpm": 30,
                    "max_output_tokens": 2048,
                },
            )

    def get_config(self) -> dict[str, Any]:
        cfg = self.store.get("system_settings", "model_config") or {}
        providers = {
            "gemini": {
                "label": "Google Gemini",
                "configured": self.settings.provider_configured("gemini"),
                "models": ["gemini-2.5-flash", "gemini-2.5-pro"],
                "env_var": "GEMINI_API_KEY",
            },
            "openai": {
                "label": "OpenAI",
                "configured": self.settings.provider_configured("openai"),
                "models": ["gpt-4o-mini", "gpt-4o"],
                "env_var": "OPENAI_API_KEY",
            },
            "anthropic": {
                "label": "Anthropic Claude",
                "configured": self.settings.provider_configured("anthropic"),
                "models": ["claude-3-5-sonnet"],
                "env_var": "ANTHROPIC_API_KEY",
            },
        }
        return {
            **cfg,
            "providers": providers,
            "any_live_provider": any(p["configured"] for p in providers.values()),
            "secrets_exposure": "none (server-side environment variables only)",
        }

    def resolve_for_agent(self, agent_id: str) -> dict[str, Any]:
        cfg = self.store.get("system_settings", "model_config") or {}
        overrides = cfg.get("per_agent_overrides", {})
        chosen = overrides.get(agent_id) or {
            "provider": cfg.get("default_provider", "gemini"),
            "model": cfg.get("default_model", "gemini-2.5-flash"),
        }
        provider = chosen.get("provider", "gemini")
        model = chosen.get("model", "gemini-2.5-flash")
        configured = self.settings.provider_configured(provider)
        fb_provider = cfg.get("fallback_provider", "unconfigured")
        fb_model = cfg.get("fallback_model", "none")
        fb_configured = self.settings.provider_configured(fb_provider)
        return {
            "agent_id": agent_id,
            "provider": provider,
            "model": model,
            "connected": configured,
            "status": "connected" if configured else "unconfigured",
            "fallback_provider": fb_provider,
            "fallback_model": fb_model,
            "fallback_connected": fb_configured,
        }

    def update_config(
        self,
        actor_uid: str,
        default_provider: str | None = None,
        default_model: str | None = None,
        fallback_provider: str | None = None,
        fallback_model: str | None = None,
        agent_override: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        cfg = self.store.get("system_settings", "model_config") or {}
        patch: dict[str, Any] = {}
        if default_provider is not None:
            patch["default_provider"] = default_provider
        if default_model is not None:
            patch["default_model"] = default_model
        if fallback_provider is not None:
            patch["fallback_provider"] = fallback_provider
        if fallback_model is not None:
            patch["fallback_model"] = fallback_model
        if agent_override and agent_override.get("agent_id"):
            overrides = dict(cfg.get("per_agent_overrides", {}))
            aid = agent_override["agent_id"]
            overrides[aid] = {
                "provider": agent_override.get("provider", cfg.get("default_provider", "gemini")),
                "model": agent_override.get("model", cfg.get("default_model", "gemini-2.5-flash")),
            }
            patch["per_agent_overrides"] = overrides
        updated = self.store.update("system_settings", "model_config", patch)
        self.audit.record(actor_uid, "owner", "model_config_updated", "model_config", details=patch)
        return updated

    def invoke(self, agent_id: str, system_prompt: str, user_prompt: str, task_id: str = "") -> dict[str, Any]:
        """Execute a server-side model call with fallback, budget check, and honest unconfigured reporting."""
        resolved = self.resolve_for_agent(agent_id)
        candidates = [(resolved["provider"], resolved["model"])]
        if resolved["fallback_connected"]:
            candidates.append((resolved["fallback_provider"], resolved["fallback_model"]))

        live_error: str | None = None
        for provider, model in candidates:
            if not self.settings.provider_configured(provider):
                continue
            self.budget.check_allowed(agent_id, estimated_cost_usd=0.01)
            try:
                if provider == "gemini":
                    return self._call_gemini(agent_id, model, system_prompt, user_prompt, task_id)
            except Exception as exc:
                live_error = f"{provider}/{model}: {exc}"
                self.audit.record(agent_id, "system", "model_call_failed", task_id, severity="warning", details={"error": live_error})

        # Honest non-connected response: never claim a live AI API answered when none is configured.
        self.record_usage(
            agent_id=agent_id,
            provider="none",
            model="unconfigured",
            input_tokens=0,
            output_tokens=0,
            cost_usd=0.0,
            status="unconfigured" if not live_error else "error",
            task_id=task_id,
            note=live_error or "No server-side AI provider API key configured.",
        )
        return {
            "mode": "offline_structured",
            "connected": False,
            "provider": resolved["provider"],
            "model": resolved["model"],
            "text": None,
            "error": live_error or f"Provider '{resolved['provider']}' API key is missing in server environment.",
        }

    def _call_gemini(self, agent_id: str, model: str, system_prompt: str, user_prompt: str, task_id: str) -> dict[str, Any]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={self.settings.gemini_api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = ""
        cands = body.get("candidates") or []
        if cands:
            parts = (cands[0].get("content") or {}).get("parts") or []
            text = "\n".join(p.get("text", "") for p in parts if "text" in p)
        usage = body.get("usageMetadata") or {}
        in_tok = int(usage.get("promptTokenCount", 0))
        out_tok = int(usage.get("candidatesTokenCount", 0))
        in_rate, out_rate = MODEL_PRICING_PER_1K.get(model, (0.0002, 0.0008))
        cost = round((in_tok / 1000.0) * in_rate + (out_tok / 1000.0) * out_rate, 6)
        self.record_usage(agent_id, "gemini", model, in_tok, out_tok, cost, "ok", task_id)
        return {"mode": "live", "connected": True, "provider": "gemini", "model": model, "text": text, "cost_usd": cost}

    def record_usage(
        self,
        agent_id: str,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        status: str,
        task_id: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        uid = gen_id("USE")
        return self.store.set(
            "api_usage",
            uid,
            {
                "id": uid,
                "agent_id": agent_id,
                "task_id": task_id,
                "provider": provider,
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "estimated_cost_usd": round(cost_usd, 6),
                "status": status,
                "note": note,
                "created_at": now_iso(),
            },
        )
