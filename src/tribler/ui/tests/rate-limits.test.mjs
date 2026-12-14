import assert from "node:assert/strict";
import test from "node:test";
import {applyRateEdit} from "../src/pages/Settings/rateLimits.ts";

const schedule = Array.from({length: 48}, (_, index) => ({time: index / 2, rate_up: null, rate_down: 10}));

test("the first and last half hours can be edited independently", () => {
    for (const time of [0, 23.5]) {
        const rates = applyRateEdit({schedule, upload: true, time, value: 100});
        assert.deepEqual(rates[time * 2], [100, 10]);
        assert.equal(rates.filter(([up]) => up !== null).length, 1);
    }
});

test("fast drags fill the skipped half hours in both directions", () => {
    const start = {time: 1, value: 100};
    const end = {time: 2.5, value: 400};

    for (const [previous, current] of [
        [start, end],
        [end, start],
    ]) {
        const rates = applyRateEdit({schedule, upload: true, previous, ...current});
        assert.deepEqual(rates.slice(1, 7), [
            [null, 10],
            [100, 10],
            [200, 10],
            [300, 10],
            [400, 10],
            [null, 10],
        ]);
    }
});

test("resetting a range clears only the selected direction and times", () => {
    const rates = applyRateEdit({schedule, upload: false, previous: {time: 1, value: null}, time: 0, value: null});
    assert.deepEqual(rates.slice(0, 4), [
        [null, null],
        [null, null],
        [null, null],
        [null, 10],
    ]);
    assert.deepEqual(applyRateEdit({schedule, upload: false, value: null}), Array(48).fill([null, null]));
});
