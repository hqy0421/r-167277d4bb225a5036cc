// Foreground-visibility evidence for one measured operation.
//
// The measurement clock is the same performance.now() clock used by
// ActivityWindow marks and Resource/Task timing. The watch records every
// visibilitychange transition together with its timestamp; the server is the
// authority that clips intervals to [timeline.start, timeline.end] and decides
// whether the operation stayed foreground-visible for its whole window.

export const VISIBLE = "visible";
export const HIDDEN = "hidden";

function asNumber(value) {
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
}

// Derive the hidden (foreground-lost) intervals that intersect the operation
// window. `events` is a list of { state, time } records in arrival order.
// Transitions at or before `start` only set the state at the window boundary;
// transitions at or after `end` cannot change evidence inside the window
// (switching away after the measurement finishes must not affect the result).
export function hiddenIntervals(events, start, end, initial = VISIBLE) {
    const ordered = [...events].sort((left, right) => asNumber(left.time) - asNumber(right.time));
    const intervals = [];
    let state = initial;
    let openStart = state === HIDDEN ? start : null;

    for (const event of ordered) {
        const when = asNumber(event.time);
        if (when === null) {
            continue;
        }
        const next = event.state;
        if (next !== VISIBLE && next !== HIDDEN) {
            continue;
        }
        if (when <= start) {
            state = next;
            openStart = state === HIDDEN ? start : null;
            continue;
        }
        if (when >= end) {
            break;
        }
        if (next === state) {
            continue;
        }
        state = next;
        if (state === HIDDEN) {
            openStart = when;
        } else if (openStart !== null) {
            intervals.push({ start: openStart, end: when });
            openStart = null;
        }
    }
    if (openStart !== null) {
        intervals.push({ start: openStart, end });
    }

    return intervals
        .map(interval => ({
            start: Math.max(asNumber(interval.start), start),
            end: Math.min(asNumber(interval.end), end),
        }))
        .filter(interval => interval.end > interval.start)
        .map(interval => ({ ...interval, duration: interval.end - interval.start }));
}

export class VisibilityWatch {
    constructor() {
        this.events = [];
        this.initial = null;
        this.listener = null;
    }

    open(windowStart) {
        if (this.listener !== null) {
            throw new Error("Visibility watch already open");
        }
        this.initial = document.visibilityState;
        this.events.push({ state: this.initial, time: windowStart });
        this.listener = () => {
            this.events.push({
                state: document.visibilityState,
                time: performance.now(),
            });
        };
        document.addEventListener("visibilitychange", this.listener);
    }

    finish(windowEnd) {
        if (this.listener === null) {
            throw new Error("Visibility watch is not open");
        }
        document.removeEventListener("visibilitychange", this.listener);
        this.listener = null;
        return {
            initial: this.initial,
            start: this.events[0].time,
            end: windowEnd,
            events: this.events.map(event => ({ ...event })),
        };
    }
}
