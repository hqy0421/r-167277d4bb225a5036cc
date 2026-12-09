"""Foreground-visibility policy for measured samples.

A release comparison may only use observations whose browser tab stayed
foreground-visible for the whole operation window. The capture page records
visibilitychange transitions on the measurement clock; this module turns that
evidence into clipped loss intervals and a classification:

* ``visible``     - evidence covers the window and no foreground loss intersects it;
* ``interrupted`` - the operation started visible but the tab lost foreground and returned;
* ``hidden``      - the operation started while the page was hidden;
* ``unknown``     - no record sufficient to prove the full-window state (legacy samples).

The interval math mirrors ``capture/visibility.js`` so the browser and the
server agree on what counts as a loss.
"""

VISIBLE = "visible"
HIDDEN = "hidden"
UNKNOWN = "unknown"
INTERRUPTED = "interrupted"

# Stable exclusion reasons (surfaced in review, the sample inspector and the
# downloaded evidence archive).
REASON_INITIALLY_HIDDEN = "page initially hidden"
REASON_INTERRUPTED = "foreground lost during measurement"
REASON_UNKNOWN = "visibility evidence missing"

RECORD_KEYS = (
    "visibility", "visibilityTrace", "visibility_trace", "visibilityLog",
    "visibility_log", "visibilityEvents", "visibility_events", "foreground",
    "foregroundTrace", "foreground_trace",
)
EVENT_KEYS = ("events", "changes", "entries", "transitions", "records")
INTERVAL_KEYS = ("losses", "gaps", "intervals", "ranges", "foregroundLosses")
STATE_KEYS = ("state", "type", "visibility")
TIME_KEYS = ("time", "at", "timestamp", "offset")
INTERVAL_START_KEYS = ("start", "from", "begin", "opened")
INTERVAL_END_KEYS = ("end", "to", "finish", "closed")


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _record_from_payload(payload):
    if not isinstance(payload, dict):
        return None
    for key in RECORD_KEYS:
        record = payload.get(key)
        if isinstance(record, dict):
            return record
        if isinstance(record, list) and record:
            return {"events": record}
    conditions = payload.get("conditions")
    if isinstance(conditions, dict):
        for key in RECORD_KEYS:
            record = conditions.get(key)
            if isinstance(record, dict):
                return record
            if isinstance(record, list) and record:
                return {"events": record}
    return None


def _raw_events(record):
    for key in EVENT_KEYS:
        value = record.get(key)
        if isinstance(value, list) and value:
            events = []
            for item in value:
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    state, when = item
                elif isinstance(item, dict):
                    state = next((item.get(k) for k in STATE_KEYS if item.get(k) is not None), None)
                    when = next((item.get(k) for k in TIME_KEYS if item.get(k) is not None), None)
                else:
                    continue
                when = _number(when)
                if state in (VISIBLE, HIDDEN) and when is not None:
                    events.append({"state": state, "time": when})
            if events:
                return sorted(events, key=lambda event: event["time"])
    return []


def _raw_intervals(record, start, end):
    intervals = []
    for key in INTERVAL_KEYS:
        value = record.get(key)
        if not isinstance(value, list):
            continue
        for item in value:
            if not isinstance(item, dict):
                continue
            lo = next((_number(item.get(k)) for k in INTERVAL_START_KEYS
                      if _number(item.get(k)) is not None), None)
            hi = next((_number(item.get(k)) for k in INTERVAL_END_KEYS
                      if _number(item.get(k)) is not None), None)
            if lo is None or hi is None:
                continue
            lo = max(lo, start)
            hi = min(hi, end)
            if hi > lo:
                intervals.append({"start": lo, "end": hi, "duration": hi - lo})
        if intervals:
            return intervals
    return []


def hidden_intervals(events, start, end, initial=VISIBLE):
    """Clip hidden intervals to the operation window.

    Events at/before ``start`` establish the state at the boundary; events at
    or after ``end`` are ignored so a tab switch after the measurement ends
    cannot change the completed evidence.
    """
    intervals = []
    state = initial if initial in (VISIBLE, HIDDEN) else VISIBLE
    open_start = start if state == HIDDEN else None
    for event in events:
        when = event["time"]
        next_state = event["state"]
        if when <= start:
            state = next_state
            open_start = start if state == HIDDEN else None
            continue
        if when >= end:
            break
        if next_state == state:
            continue
        state = next_state
        if state == HIDDEN:
            open_start = when
        elif open_start is not None:
            intervals.append({"start": open_start, "end": when})
            open_start = None
    if open_start is not None:
        intervals.append({"start": open_start, "end": end})
    result = []
    for interval in intervals:
        lo = max(interval["start"], start)
        hi = min(interval["end"], end)
        if hi > lo:
            result.append({"start": lo, "end": hi, "duration": round(hi - lo, 6)})
    return result


def _boundary_state(events, start, initial):
    """State in force at the window open, derived from the trace's own transitions.

    Events at or before ``start`` establish the boundary state; the last such
    event wins, mirroring :func:`hidden_intervals`.
    """
    boundary = initial if initial in (VISIBLE, HIDDEN) else VISIBLE
    for event in events:  # ``_raw_events`` returns times in ascending order
        if event["time"] <= start:
            boundary = event["state"]
        else:
            break
    return boundary


def visibility_assessment(payload):
    """Classify one validated sample payload.

    Returns a dict with ``status``, ``reason`` (None when usable),
    ``losses`` (clipped intervals on the measurement clock) and
    ``evidence`` (whether a full-window trace was present).
    """
    unknown = {
        "status": UNKNOWN, "reason": REASON_UNKNOWN,
        "losses": [], "evidence": False, "window": None,
    }
    if not isinstance(payload, dict) or not isinstance(payload.get("timeline"), dict):
        return unknown
    timeline = payload["timeline"]
    start = _number(timeline.get("start"))
    end = _number(timeline.get("end"))
    if start is None or end is None:
        return unknown
    window = {"start": start, "end": end}

    record = _record_from_payload(payload)
    if record is None:
        # Legacy delivery without the visibility trace. The old
        # conditions.visibility opening snapshot is exactly the initial-only
        # check the gate replaces, so it must not prove the whole window:
        # mark the record unknown (preserved, excluded from comparison, never
        # accepted as visible and never treated as corrupt).
        return {
            "status": UNKNOWN, "reason": REASON_UNKNOWN,
            "losses": [], "evidence": False, "window": window,
        }

    initial = record.get("initial", record.get("initialState"))
    if initial not in (VISIBLE, HIDDEN):
        initial = record.get("state") if record.get("state") in (VISIBLE, HIDDEN) else VISIBLE
    events = _raw_events(record)
    intervals = _raw_intervals(record, start, end)
    losses = hidden_intervals(events, start, end, initial) if events else intervals

    boundary = _boundary_state(events, start, initial)
    has_evidence = bool(events or intervals)
    if boundary == HIDDEN:
        status = HIDDEN
        reason = REASON_INITIALLY_HIDDEN
        if not losses:
            # No return transition was recorded: the tab stayed hidden until
            # the window closed, so the whole span is the observed loss.
            losses = [{"start": start, "end": end, "duration": round(end - start, 6)}]
    elif losses:
        status = INTERRUPTED
        reason = REASON_INTERRUPTED
    elif not has_evidence:
        # A record object without any transition or interval evidence cannot
        # prove coverage of the full window.
        status = UNKNOWN
        reason = REASON_UNKNOWN
    else:
        status = VISIBLE
        reason = None
    return {
        "status": status,
        "reason": reason,
        "losses": losses,
        "evidence": has_evidence,
        "window": window,
    }


def visibility_view(payload):
    """Display/archive-ready view with ranges relative to the operation start."""
    assessment = visibility_assessment(payload)
    window = assessment["window"] or {}
    start = window.get("start")
    losses = []
    for loss in assessment["losses"]:
        item = dict(loss)
        if start is not None:
            item["offset_start"] = round(loss["start"] - start, 6)
            item["offset_end"] = round(loss["end"] - start, 6)
        losses.append(item)
    return {
        "status": assessment["status"],
        "reason": assessment["reason"],
        "evidence": assessment["evidence"],
        "window": window,
        "losses": losses,
    }


def archive_visibility_entry(ticket, reason):
    """One row for the downloaded evidence archive: loss ranges plus reason."""
    payload = ticket.get("payload")
    view = visibility_view(payload) if payload is not None else None
    return {
        "sample": ticket["id"],
        "arm": ticket.get("arm"),
        "ticket_status": ticket.get("status"),
        "visibility_status": view["status"] if view else None,
        "reason": reason,
        "evidence": view["evidence"] if view else False,
        "window": view["window"] if view else None,
        "losses": view["losses"] if view else [],
    }
