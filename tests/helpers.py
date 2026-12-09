def visibility_trace(start, end, changes=(), initial="visible"):
    """Build a canonical visibility record on the observation clock.

    ``changes`` is a sequence of ``(offset_ms, state)`` transitions relative to
    the operation start. The baseline event pins the state at the window start.
    """
    events = [{"state": initial, "time": start}]
    for offset, state in changes:
        events.append({"state": state, "time": start + offset})
    return {"initial": initial, "start": start, "end": end, "events": events}


def observation(ticket, elapsed=50, compute=4, blocking=0, transfer=2500,
               visibility_trace_value="clean", **conditions):
    baseline = {
        "agent": "Local Chromium test fixture",
        "platform": "Win32",
        "language": "en-GB",
        "zone": "Europe/London",
        "width": 1280,
        "height": 813,
        "dpr": 1,
        "threads": 8,
        "memory": 8,
        "visibility": "visible",
        "network": {"type": "4g", "rtt": 0, "downlink": 10, "saveData": False},
        "reducedMotion": False,
        "timeOrigin": 1700000000000,
    }
    baseline.update(conditions)
    start = 100
    end = start + elapsed
    marks = [
        ("start", start), ("module-ready", start + 1),
        ("data-ready", start + 2), ("computed", start + 2 + compute),
        ("committed", start + 3 + compute), ("presented", end),
    ]
    if visibility_trace_value == "clean":
        visibility = visibility_trace(start, end)
    elif visibility_trace_value == "mid-loss":
        # Leaves the foreground 20ms in and returns 25ms before the end.
        visibility = visibility_trace(
            start, end, [(20, "hidden"), (elapsed - 25, "visible")],
        )
    elif visibility_trace_value == "post-end":
        # A switch after the measurement window must not taint the sample.
        visibility = visibility_trace(start, end, [(elapsed + 25, "hidden")])
    elif visibility_trace_value == "initially-hidden":
        visibility = visibility_trace(start, end, initial="hidden")
        baseline["visibility"] = "hidden"
    elif visibility_trace_value == "missing":
        visibility = None
    elif isinstance(visibility_trace_value, dict):
        visibility = visibility_trace_value
    elif visibility_trace_value is None:
        visibility = None
    else:
        raise ValueError("Unknown visibility_trace_value")
    payload = {
        "scene": ticket["scene"],
        "build": ticket["build"],
        "conditions": baseline,
        "timeline": {
            "start": start, "end": end, "supported": True,
            "marks": [{"name": name, "time": when} for name, when in marks],
            "tasks": [{"name": "self", "start": start - 50, "duration": 50 + blocking}]
                if blocking else [],
            "resources": [{
                "path": "/assets/specimen/" + ticket["build"] + ".js",
                "initiator": "script", "protocol": "http/1.1",
                "start": start, "end": start + 1, "duration": 1,
                "transfer": transfer, "encoded": transfer, "decoded": transfer,
            }],
        },
        "frames": {"first": end - 3, "second": end - 1},
        "output": {"shown": 10, "shipments": 1500, "weight": 300000, "first": "3", "last": "8"},
        "navigation": {"type": "navigate", "responseStart": 1, "responseEnd": 3,
                       "domInteractive": 20, "encodedBodySize": 1300},
    }
    if visibility is not None:
        payload["visibility"] = visibility
    return payload
