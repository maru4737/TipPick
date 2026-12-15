from __future__ import annotations


ALLOWED_PROVIDERS = {"local", "chat_web", "codex_cli"}


def resolve_route(task_kind: str, routing: dict) -> dict:
    routes = routing.get("routes", {})
    route = routes.get(task_kind)
    if not route:
        raise KeyError(f"no route configured for task kind: {task_kind}")
    provider = route.get("provider")
    if provider not in ALLOWED_PROVIDERS:
        raise ValueError(f"unsupported provider: {provider}")
    profile_key = route.get("profile_key")
    if not profile_key:
        raise ValueError(f"route has no profile_key: {task_kind}")
    return {"provider": provider, "profile_key": profile_key, "route_version": routing.get("version", "unknown")}
