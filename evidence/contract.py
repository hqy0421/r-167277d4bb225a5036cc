from lab.plan import bounded_text
from lab.policy import finite_number, whole


class Conflict(ValueError):
    pass


class Missing(LookupError):
    pass


def object_record(value, title):
    if not isinstance(value, dict):
        raise ValueError(f"{title} must be an object")
    return value


def array_record(value, title, maximum):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(f"Invalid {title} collection")
    return value


def instant(value, title):
    return finite_number(value, title, 0, 86_400_000)


def boolean(value, title):
    if type(value) is not bool:
        raise ValueError(f"{title} must be boolean")
    return value


def read_conditions(value):
    obj = object_record(value, "conditions")
    output = {}
    for field in ("agent", "platform", "language", "zone"):
        output[field] = bounded_text(obj.get(field), field, 512)
    for field in ("width", "height"):
        output[field] = whole(obj.get(field), field, 1, 65535)
    output["dpr"] = finite_number(obj.get("dpr"), "pixel ratio", 0.1, 64)
    output["threads"] = whole(obj.get("threads"), "thread count", 1, 2048)
    memory = obj.get("memory")
    if memory is not None:
        memory = finite_number(memory, "device memory", 0, 4096)
    output["memory"] = memory
    visibility = obj.get("visibility")
    if visibility not in ("visible", "hidden"):
        raise ValueError("Invalid visibility state")
    output["visibility"] = visibility
    output["reducedMotion"] = boolean(obj.get("reducedMotion"), "motion preference")
    output["timeOrigin"] = finite_number(obj.get("timeOrigin"), "time origin", 1, 1e14)
    net = object_record(obj.get("network"), "network")
    network = {"type": bounded_text(net.get("type"), "network class", 32)}
    for field in ("rtt", "downlink"):
        number = net.get(field)
        if number is not None:
            number = finite_number(number, field, 0, 1e7)
        network[field] = number
    saving = net.get("saveData")
    network["saveData"] = None if saving is None else boolean(saving, "saveData")
    output["network"] = network
    return output


VISIBILITY_STATES = ("visible", "hidden")


def _visibility_event(item):
    if isinstance(item, (list, tuple)) and len(item) == 2:
        state, when = item
    elif isinstance(item, dict):
        state = item.get("state")
        if state is None:
            state = item.get("type", item.get("visibility"))
        when = item.get("time")
        if when is None:
            when = item.get("at", item.get("timestamp"))
    else:
        raise ValueError("Invalid visibility event")
    if state not in VISIBILITY_STATES:
        raise ValueError("Invalid visibility event state")
    return {"state": state, "time": instant(when, "visibility event time")}


def read_visibility_record(value):
    """Validate the full-window foreground evidence.

    Returns None for deliveries that predate the visibility trace (legacy
    records); the comparison layer then marks them unknown instead of accepting
    the opening snapshot as proof for the whole operation.
    """
    if value is None:
        return None
    if isinstance(value, list):
        events = [_visibility_event(item) for item in array_record(value, "visibility events", 256)]
        initial = events[0]["state"] if events else "visible"
        start = events[0]["time"] if events else 0
        end = events[-1]["time"] if events else start
        return {"initial": initial, "start": start, "end": end, "events": events}
    obj = object_record(value, "visibility record")
    initial = obj.get("initial", obj.get("initialState"))
    if initial is None:
        initial = obj.get("state", obj.get("visibility"))
    if initial is not None and initial not in VISIBILITY_STATES:
        raise ValueError("Invalid initial visibility state")
    start = obj.get("start", obj.get("started"))
    end = obj.get("end", obj.get("finished"))
    events_value = obj.get("events")
    if events_value is None:
        events_value = obj.get("changes", obj.get("entries", obj.get("transitions")))
    events = []
    if events_value is not None:
        events = [
            _visibility_event(item)
            for item in array_record(events_value, "visibility events", 256)
        ]
    for index, event in enumerate(events[1:], start=1):
        if event["time"] < events[index - 1]["time"]:
            raise ValueError("Visibility events out of order")
    if start is None:
        start = events[0]["time"] if events else 0
    if end is None:
        end = events[-1]["time"] if events else start
    start = instant(start, "visibility start")
    end = instant(end, "visibility end")
    if end < start:
        raise ValueError("Visibility window precedes the start")
    if initial is None:
        initial = events[0]["state"] if events else "visible"
    return {"initial": initial, "start": start, "end": end, "events": events}


def read_output(value):
    obj = object_record(value, "manifest result")
    output = {}
    for key in ("shown", "shipments", "weight"):
        output[key] = whole(obj.get(key), key, 0, 2 ** 52)
    for key in ("first", "last"):
        text = obj.get(key)
        if not isinstance(text, str) or len(text) > 256:
            raise ValueError(f"Invalid {key} reference")
        output[key] = text
    if output["shown"] == 0 and (output["first"] or output["last"]):
        raise ValueError("An empty manifest cannot have boundary rows")
    return output


def read_frames(value, start, end):
    obj = object_record(value, "frame delivery")
    first = instant(obj.get("first"), "first animation frame")
    second = instant(obj.get("second"), "second animation frame")
    # The callback timestamp can precede its callback's performance.now().
    if first > second or second > end + 1 or second < start - 1:
        raise ValueError("Frame delivery does not intersect the operation")
    return {"first": first, "second": second}


def read_navigation(value):
    if value is None:
        return None
    obj = object_record(value, "navigation")
    nav_type = obj.get("type")
    if nav_type not in ("navigate", "reload", "back_forward", "prerender"):
        raise ValueError("Unrecognised navigation type")
    result = {"type": nav_type}
    for key in ("responseStart", "responseEnd", "domInteractive"):
        result[key] = instant(obj.get(key), key)
    result["encodedBodySize"] = whole(obj.get("encodedBodySize"), "body bytes", 0, 1 << 32)
    return result
