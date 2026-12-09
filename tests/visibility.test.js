import assert from "node:assert/strict";
import test from "node:test";
import { HIDDEN, VISIBLE, hiddenIntervals } from "../capture/visibility.js";

const start = 100;
const end = 200;

test("a continuously visible window has no losses", () => {
    const events = [{ state: VISIBLE, time: start }];
    assert.deepEqual(hiddenIntervals(events, start, end), []);
});

test("a mid-measurement tab switch is reported as one clipped range", () => {
    const events = [
        { state: VISIBLE, time: start },
        { state: HIDDEN, time: 120 },
        { state: VISIBLE, time: 160 },
    ];
    assert.deepEqual(hiddenIntervals(events, start, end), [
        { start: 120, end: 160, duration: 40 },
    ]);
});

test("switching away after the measurement ends does not affect evidence", () => {
    const events = [
        { state: VISIBLE, time: start },
        { state: HIDDEN, time: end + 25 },
        { state: VISIBLE, time: end + 60 },
    ];
    assert.deepEqual(hiddenIntervals(events, start, end), []);
});

test("a switch exactly at the end creates no positive-length loss", () => {
    const events = [
        { state: VISIBLE, time: start },
        { state: HIDDEN, time: end },
    ];
    assert.deepEqual(hiddenIntervals(events, start, end), []);
});

test("a tab that stays hidden until the window ends is closed at the boundary", () => {
    const events = [
        { state: VISIBLE, time: start },
        { state: HIDDEN, time: 130 },
    ];
    assert.deepEqual(hiddenIntervals(events, start, end), [
        { start: 130, end: end, duration: 70 },
    ]);
});

test("an initially hidden window loses the whole span until it returns", () => {
    const events = [
        { state: HIDDEN, time: start },
        { state: VISIBLE, time: 140 },
    ];
    assert.deepEqual(
        hiddenIntervals(events, start, end, HIDDEN),
        [{ start, end: 140, duration: 40 }],
    );
});

test("a hidden interval crossing the start boundary is clipped to the window", () => {
    const events = [
        { state: HIDDEN, time: 80 },
        { state: VISIBLE, time: 130 },
    ];
    assert.deepEqual(hiddenIntervals(events, start, end, VISIBLE), [
        { start, end: 130, duration: 30 },
    ]);
});

test("multiple switches produce all clipped ranges in order", () => {
    const events = [
        { state: VISIBLE, time: start },
        { state: HIDDEN, time: 110 },
        { state: VISIBLE, time: 120 },
        { state: HIDDEN, time: 150 },
        { state: VISIBLE, time: 190 },
    ];
    assert.deepEqual(hiddenIntervals(events, start, end), [
        { start: 110, end: 120, duration: 10 },
        { start: 150, end: 190, duration: 40 },
    ]);
});
