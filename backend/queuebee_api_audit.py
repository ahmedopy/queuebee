"""QueueBee API inventory and contract audit (read-only).

Place next to manage.py and run: python queuebee_api_audit.py
Creates queuebee_api_audit.html and queuebee_api_audit.json.

Checks: installed models, registered URL routes, DRF view classes and HTTP methods.
Does NOT send HTTP requests, write to the database, or verify permissions/CRUD outcomes.
"""

import html
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
try:
    import django
    django.setup()
    from django.apps import apps
    from django.urls import URLPattern, URLResolver, get_resolver
except Exception as exc:
    print(f"Cannot load Django project: {type(exc).__name__}: {exc}")
    print("Run this file from the backend folder with its venv activated.")
    raise SystemExit(2)

# This contract matches the currently shared QueueBee URL files, including
# the latest businesses/urls.py multi-branch additions.
# If you intentionally change an API route, update it here too.
CONTRACT = {
    "coreauth": {
        "models": ["User"],
        "routes": {
            "auth/csrf/": ("GET", "User"),
            "auth/register-business/": ("POST", "User, Business, Membership, Subscription"),
            "auth/login/": ("POST", "User, Membership"),
            "auth/me/": ("GET", "User, Membership"),
            "auth/change-password/": ("POST", "User"),
            "auth/logout/": ("POST", "User"),
        },
    },
    "accounts": {
        "models": ["Membership"],
        "routes": {
            "memberships/": ("GET POST", "Membership"),
            "memberships/<int:member_id>/": ("PATCH DELETE", "Membership"),
        },
    },
    "businesses": {
        "models": ["Business", "Branch", "Service", "BranchService", "Counter", "CounterService", "SaaSPlan", "Subscription"],
        "routes": {
            "businesses/": ("GET POST", "Business"),
            "plans/": ("GET", "SaaSPlan"),
            "subscription/": ("GET", "Subscription"),
            "subscription/change-plan/": ("POST", "Subscription"),
            "branches/": ("GET POST", "Branch"),
            "branches/<int:object_id>/": ("GET PUT PATCH DELETE", "Branch"),
            "services/": ("GET POST", "Service"),
            "services/<int:object_id>/": ("GET PUT PATCH DELETE", "Service"),
            "branch-services/": ("GET POST", "BranchService"),
            "branch-services/<int:object_id>/": ("GET PUT PATCH DELETE", "BranchService"),
            "counters/": ("GET POST", "Counter"),
            "counters/<int:object_id>/": ("GET PUT PATCH DELETE", "Counter"),
            "counter-services/": ("GET POST", "CounterService"),
            "counter-services/<int:object_id>/": ("GET PUT PATCH DELETE", "CounterService"),
        },
    },
    "queues": {
        "models": ["Ticket", "TicketEvent"],
        "routes": {
            "public/<slug:slug>/services/": ("GET", "BranchService / Service"),
            "public/<slug:slug>/join/": ("POST", "Ticket"),
            "public/tickets/<uuid:ticket_uuid>/": ("GET", "Ticket"),
            "public/tickets/<uuid:ticket_uuid>/cancel/": ("POST", "Ticket, TicketEvent"),
            "tickets/": ("GET", "Ticket"),
            "queue/summary/": ("GET", "Ticket"),
            "counters/<int:counter_id>/open/": ("POST", "Counter"),
            "counters/<int:counter_id>/close/": ("POST", "Counter"),
            "counters/<int:counter_id>/call-next/": ("POST", "Ticket, Counter, TicketEvent"),
            "tickets/<int:ticket_id>/start/": ("POST", "Ticket, TicketEvent"),
            "tickets/<int:ticket_id>/complete/": ("POST", "Ticket, TicketEvent"),
            "tickets/<int:ticket_id>/no-show/": ("POST", "Ticket, TicketEvent"),
        },
    },
}

BASE = "api/v1/"


def walk_patterns(patterns, prefix=""):
    """Traverse Django's *actual* URL resolver, including include() routes."""
    for entry in patterns:
        combined = prefix + str(entry.pattern)
        if isinstance(entry, URLResolver):
            yield from walk_patterns(entry.url_patterns, combined)
        elif isinstance(entry, URLPattern):
            yield combined, entry.callback


def methods_for(callback):
    cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
    if cls is not None:
        allowed = [m for m in ("GET", "POST", "PUT", "PATCH", "DELETE") if callable(getattr(cls, m.lower(), None))]
        serializer = getattr(cls, "serializer_class", None)
        if serializer is None and callable(getattr(cls, "get_serializer_class", None)):
            serializer_name = "dynamic"
        else:
            serializer_name = getattr(serializer, "__name__", "-")
        return allowed, cls.__name__, serializer_name
    explicit = getattr(callback, "actions", None)
    if explicit:
        return [m.upper() for m in explicit if m.upper() in ("GET", "POST", "PUT", "PATCH", "DELETE")], str(callback), "viewset"
    return [], getattr(callback, "__name__", "function"), "-"


def source_model_info():
    result = []
    for app, spec in CONTRACT.items():
        try:
            config = apps.get_app_config(app)
            installed = {model.__name__ for model in config.get_models()}
            app_error = None
        except LookupError as exc:
            installed = set()
            app_error = str(exc)
        for model in spec["models"]:
            result.append({"app": app, "model": model, "status": "FOUND" if model in installed else "MISSING", "error": app_error})
    return result



def frontend_calls(registered):
    """Scan Next.js API helper calls; compare URL *shapes* to Django routes."""
    frontend_root = Path.cwd().parent / "frontend" / "src"
    if not frontend_root.is_dir():
        frontend_root = Path.cwd() / "frontend" / "src"
    if not frontend_root.is_dir():
        return {"found": False, "searched_at": str(frontend_root), "calls": []}

    patterns = [path.removeprefix(BASE) for path in registered]
    backend_shapes = {re.sub(r"<[^>]+>", "{var}", path): path for path in patterns}
    calls = []
    regex = re.compile(r"\b(?:api|apiAll)\s*\(\s*([\"'`])(.+?)\1")
    for path in sorted(frontend_root.rglob("*")):
        if path.suffix not in (".js", ".jsx", ".ts", ".tsx"):
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for found in regex.finditer(content):
            raw = found.group(2)
            if not raw.startswith("/"):
                continue
            relative = raw.removeprefix("/api/v1/").lstrip("/")
            dynamic = "${" in relative
            shape = re.sub(r"\$\{[^}]+\}", "{var}", relative)
            # '/counters/${id}/' can be a URL prefix later extended with a verb.
            route_match = shape in backend_shapes
            prefix_match = any(route.startswith(relative.split("${", 1)[0]) for route in patterns)
            if route_match:
                state = "SHAPE MATCH (dynamic)" if dynamic else "MATCH"
            elif dynamic and prefix_match:
                state = "REVIEW (composed URL)"
            else:
                state = "MISSING FROM BACKEND"
            line = content.count("\n", 0, found.start()) + 1
            calls.append({"file": str(path.relative_to(frontend_root.parent)), "line": line,
                          "frontend_path": raw, "status": state})
    return {"found": True, "searched_at": str(frontend_root), "calls": calls}

def run_audit():
    registered = {}
    for path, callback in walk_patterns(get_resolver().url_patterns):
        if not path.startswith(BASE):
            continue
        methods, view, serializer = methods_for(callback)
        registered[path] = {"methods": methods, "view": view, "serializer": serializer}

    model_info = source_model_info()
    frontend = frontend_calls(registered)
    checked = []
    for app, spec in CONTRACT.items():
        for relpath, (verb_text, model_text) in spec["routes"].items():
            route = BASE + relpath
            required = verb_text.split()
            actual = registered.get(route)
            if actual is None:
                state = "MISSING ROUTE"
                missing_methods = required
            else:
                missing_methods = [m for m in required if m not in actual["methods"]]
                state = "MISSING METHOD" if missing_methods else "REGISTERED"
            checked.append({
                "app": app, "model": model_text,
                "path": "/" + route, "required_methods": required,
                "found_methods": actual["methods"] if actual else [],
                "missing_methods": missing_methods,
                "view": actual["view"] if actual else "-",
                "serializer": actual["serializer"] if actual else "-",
                "status": state,
            })
    known = set(BASE + p for spec in CONTRACT.values() for p in spec["routes"])
    extra = [{"path": "/" + path, **details} for path, details in sorted(registered.items()) if path not in known]
    summary = Counter(row["status"] for row in checked)
    summary["MISSING MODEL"] = sum(item["status"] == "MISSING" for item in model_info)
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Static URL/method/model audit only. NOT live integration testing.",
        "summary": dict(summary), "models": model_info,
        "routes": checked, "other_registered_routes": extra, "frontend": frontend,
    }


def h(value):
    return html.escape(str(value), quote=True)


def render_html(report):
    total = len(report["routes"])
    registered = report["summary"].get("REGISTERED", 0)
    missing = total - registered
    found_models = sum(m["status"] == "FOUND" for m in report["models"])
    model_total = len(report["models"])
    rows = []
    for route in report["routes"]:
        state = route["status"]
        cls = "ok" if state == "REGISTERED" else "bad"
        path = h(route["path"])
        href = ("http://127.0.0.1:8000" + route["path"])
        if "<" not in route["path"] and "GET" in route["required_methods"]:
            cell = f'<a href="{h(href)}" target="_blank" rel="noopener">{path}</a>'
        else:
            cell = f'<code>{path}</code>'
        rows.append(f'<tr><td>{h(route["app"])}</td><td>{h(route["model"])}</td><td>{cell}</td>'
                    f'<td>{h(" ".join(route["required_methods"]))}</td>'
                    f'<td>{h(" ".join(route["found_methods"]))}</td>'
                    f'<td>{h(route["view"])}</td><td><span class="{cls}">{h(state)}</span></td></tr>')
    modelrows = ''.join(f'<tr><td>{h(x["app"])}</td><td>{h(x["model"])}</td><td class="{"ok" if x["status"] == "FOUND" else "bad"}">{h(x["status"])}</td></tr>' for x in report["models"])
    frontend_info = report["frontend"]
    frontendrows = ''.join(f'<tr><td>{h(c["file"])}:{c["line"]}</td><td><code>{h(c["frontend_path"])}</code></td><td class="{"bad" if c["status"] == "MISSING FROM BACKEND" else "ok"}">{h(c["status"])}</td></tr>' for c in frontend_info["calls"])
    extrarows = ''.join(f'<tr><td>{h(x["path"])}</td><td>{h(" ".join(x["methods"]))}</td><td>{h(x["view"])}</td></tr>' for x in report["other_registered_routes"])
    return f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>QueueBee API Audit</title>
<style>body{{font:14px/1.55 system-ui,Segoe UI,Arial;margin:0;background:#f4f7f6;color:#163c39}}header{{background:#063f3a;color:white;padding:32px max(20px,calc((100vw - 1180px)/2))}}h1{{margin:0}}header p{{color:#cce4df}}main{{max-width:1180px;margin:28px auto;padding:0 16px}}.grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}}.card{{background:white;padding:20px;border:1px solid #dce8e5;border-radius:12px}}.metric{{font-size:32px;font-weight:750}}.hint{{background:#fff8e6;border:1px solid #f1d898;padding:14px 18px;border-radius:10px;margin:18px 0}}table{{border-collapse:collapse;width:100%;background:white;border-radius:8px;overflow:hidden;font-size:13px}}th,td{{border-bottom:1px solid #e4eeeb;text-align:left;padding:10px 11px;vertical-align:top}}th{{background:#e9f4f1;position:sticky;top:0}}code{{white-space:normal;overflow-wrap:anywhere}}a{{color:#087e74}}.ok{{color:#08715c;font-weight:700}}.bad{{color:#bc3939;font-weight:700}}.scroll{{overflow:auto;border-radius:10px}}h2{{margin-top:32px}}@media(max-width:680px){{.grid{{grid-template-columns:1fr}}}}</style></head><body>
<header><h1>QueueBee · API Audit</h1><p>Registered routes, supported HTTP methods, and installed models · {h(report["generated_at_utc"][:19])} UTC</p></header><main>
<div class="grid"><div class="card"><div>Routes registered</div><div class="metric">{registered} / {total}</div></div><div class="card"><div>Routes/method issues</div><div class="metric">{missing}</div></div><div class="card"><div>Models found</div><div class="metric">{found_models} / {model_total}</div></div></div>
<div class="hint"><b>Important:</b> REGISTERED means the URL and expected HTTP method exist in Django. It does <b>not</b> prove the endpoint can authenticate, save data, enforce tenant isolation, or work with the new multi-branch models. Add integration tests for those outcomes. This report performs <b>no HTTP calls or database writes</b>.</div>
<h2>Endpoint contract ({total})</h2><div class="scroll"><table><thead><tr><th>App</th><th>Model / Purpose</th><th>Endpoint</th><th>Expected</th><th>Found</th><th>View</th><th>Status</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<h2>Installed models ({model_total})</h2><div class="scroll"><table><thead><tr><th>App</th><th>Model</th><th>Status</th></tr></thead><tbody>{modelrows}</tbody></table></div>
<h2>Next.js frontend API references ({len(frontend_info["calls"])})</h2><p>{h(frontend_info["searched_at"])} · API URL shape only; composed JavaScript URLs require inspection.</p><div class="scroll"><table><thead><tr><th>File:Line</th><th>Frontend API path</th><th>Backend match</th></tr></thead><tbody>{frontendrows or '<tr><td colspan="3">Frontend not found or no literal API helper calls discovered.</td></tr>'}</tbody></table></div>
<h2>Additional registered routes ({len(report["other_registered_routes"])})</h2><div class="scroll"><table><thead><tr><th>Endpoint</th><th>Methods</th><th>View</th></tr></thead><tbody>{extrarows or '<tr><td colspan="3">None</td></tr>'}</tbody></table></div>
<p>Recommended next checks: browser workflows for registration and branch setup; automated isolated-DB tests for status codes, payloads, permissions, plan quotas, branch isolation, queue concurrency and ticket events.</p>
</main></body></html>'''


def main():
    report = run_audit()
    out = Path.cwd()
    html_path = out / "queuebee_api_audit.html"
    json_path = out / "queuebee_api_audit.json"
    html_path.write_text(render_html(report), encoding="utf-8")
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\nQUEUEBEE API AUDIT (read-only; no HTTP requests)\n" + "=" * 60)
    for app in CONTRACT:
        rows = [x for x in report["routes"] if x["app"] == app]
        ok = sum(x["status"] == "REGISTERED" for x in rows)
        print(f"{app:12} {ok:>2}/{len(rows):<2} endpoints/methods registered")
    print(f"Models: {sum(m['status'] == 'FOUND' for m in report['models'])}/{len(report['models'])} found")
    problems = [r for r in report["routes"] if r["status"] != "REGISTERED"]
    problems += [m for m in report["models"] if m["status"] != "FOUND"]
    if problems:
        print("\nISSUES:")
        for item in problems:
            print(f" - {item.get('path', item.get('app', '')+'.'+item.get('model', ''))}: {item['status']}",
                  f"({', '.join(item.get('missing_methods', []))})" if item.get("missing_methods") else "")
    else:
        print("\nALL EXPECTED ROUTES/METHODS/MODELS REGISTERED (runtime behavior not tested).")
    print(f"\nOpen report: {html_path}\nMachine-readable: {json_path}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
