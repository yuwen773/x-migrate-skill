"""Minimal CDP client for the local bridge (cdp-bridge.mjs).

The bridge keeps a single WebSocket to the user's Chrome, so every helper here
shares one authorised debugging session. Import this module rather than opening
your own connection: Chrome only allows one at a time.
"""
import json
import os
import time
import urllib.request

BRIDGE = "http://127.0.0.1:" + os.environ.get("XCDP_PORT", "3457")


def _request(path, payload=None, timeout=30, method=None):
    url = f"{BRIDGE}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def cdp(method, params=None, target=None, timeout=30, fresh=False):
    """Send a raw CDP command. `target` scopes it to a tab's session."""
    path = "/cdp" + (f"?target={target}" if target else "")
    if fresh and target:
        path += "&fresh=1"
    out = _request(path, {"method": method, "params": params or {}}, timeout=timeout)
    if isinstance(out, dict) and "error" in out and "result" not in out:
        raise RuntimeError(f"{method} failed: {out['error']}")
    return out


def targets(timeout=20):
    """All page targets, each with the browserContextId of its Chrome profile."""
    return _request("/targets", None, timeout=timeout)


def attach(target_id, timeout=25, fresh=True):
    """Attach a session to a tab. Later calls reuse it.

    `fresh=False` reuses the session the bridge already holds, which is what
    you want when probing a tab: re-attaching detaches whoever was driving it.
    """
    return cdp("Target.attachToTarget", {"targetId": target_id, "flatten": True},
               timeout=timeout, fresh=fresh)["sessionId"]


def new_tab(context_id=None, url="about:blank", timeout=25):
    """Open a tab. `context_id` selects a Chrome profile; omit it for the
    profile Chrome treats as default."""
    params = {"url": url, "background": True}
    if context_id:
        params["browserContextId"] = context_id
    return cdp("Target.createTarget", params, timeout=timeout)["targetId"]


def close_tab(target_id, timeout=20):
    return cdp("Target.closeTarget", {"targetId": target_id}, timeout=timeout)


def evaluate(target_id, expression, timeout=30):
    """Evaluate JS in the tab and return the value."""
    out = cdp("Runtime.evaluate",
              {"expression": expression, "returnByValue": True, "awaitPromise": True},
              target=target_id, timeout=timeout)
    if out.get("exceptionDetails"):
        raise RuntimeError(f"eval failed: {out['exceptionDetails'].get('text')} "
                           f"{out['exceptionDetails'].get('exception', {}).get('description', '')}")
    return out.get("result", {}).get("value")


def navigate(target_id, url, timeout=30):
    return cdp("Page.navigate", {"url": url}, target=target_id, timeout=timeout)


def add_init_script(target_id, source, timeout=20):
    """Inject a script that runs before page scripts on every future document.

    Requires Page.enable first, otherwise it silently never runs.
    """
    return cdp("Page.addScriptToEvaluateOnNewDocument", {"source": source},
               target=target_id, timeout=timeout)


def enable_page(target_id, timeout=20):
    return cdp("Page.enable", {}, target=target_id, timeout=timeout)


def bring_to_front(target_id, timeout=15):
    """Un-freeze a tab.

    Chrome freezes the renderers of windows that are occluded or in the
    background. A frozen renderer does not answer Runtime.evaluate - the
    command just hangs until it times out. Page.bringToFront wakes it up.
    """
    try:
        return cdp("Page.bringToFront", {}, target=target_id, timeout=timeout)
    except Exception:
        return None


def focus_emulation(target_id, timeout=15):
    """Keep the page treated as focused so it does not get throttled."""
    try:
        return cdp("Emulation.setFocusEmulationEnabled", {"enabled": True},
                   target=target_id, timeout=timeout)
    except Exception:
        return None


def wake(target_id):
    """bringToFront + focus emulation: call before driving a tab."""
    bring_to_front(target_id)
    focus_emulation(target_id)


def sleep(seconds):
    time.sleep(seconds)


def bridge_alive(timeout=3):
    try:
        return _request("/health", None, timeout=timeout).get("ok", False)
    except Exception:
        return False


def bridge_connected(timeout=5):
    """True when the bridge holds a live connection to Chrome."""
    try:
        return bool(_request("/health", None, timeout=timeout).get("connected"))
    except Exception:
        return False
