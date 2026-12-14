import assert from "node:assert/strict";
import test from "node:test";
import {downloadPercent, watchUpdate} from "../src/components/layouts/watchUpdate.ts";

const available = {state: "available", version: "1.1.3"};

test("checking and downloading continue until the server returns a final status", async (t) => {
    t.mock.timers.enable({apis: ["setTimeout"]});
    const statuses = [];
    const responses = [{state: "checking", version: null}, {...available, state: "downloading"}, available];
    watchUpdate({read: async () => responses[statuses.length], report: (status) => statuses.push(status)});
    for (let tick = 0; tick < 5; tick++) {
        t.mock.timers.tick(1000);
        await Promise.resolve();
    }
    assert.deepEqual(statuses, responses);
});

test("leaving the page ignores an in-flight response", async (t) => {
    t.mock.timers.enable({apis: ["setTimeout"]});
    const statuses = [];
    const stop = watchUpdate({read: async () => available, report: (status) => statuses.push(status)});
    t.mock.timers.tick(0);
    stop();
    await Promise.resolve();
    assert.deepEqual(statuses, []);
});

test("network failure after confirmation keeps the selected version available for retry", async (t) => {
    t.mock.timers.enable({apis: ["setTimeout"]});
    const statuses = [];
    watchUpdate({
        read: async () => {
            throw new Error("offline");
        },
        version: available.version,
        report: (status) => statuses.push(status),
    });
    t.mock.timers.tick(0);
    await Promise.resolve();
    assert.deepEqual(statuses, [{state: "error", error: "local", version: available.version}]);
});

test("the sidebar distinguishes blocked GitHub from a local API failure", async (t) => {
    t.mock.timers.enable({apis: ["setTimeout"]});
    const statuses = [];
    const failure = {state: "error", version: null, error: "network"};
    watchUpdate({read: async () => failure, report: (status) => statuses.push(status)});
    t.mock.timers.tick(0);
    await Promise.resolve();
    t.mock.timers.tick(5000);
    await Promise.resolve();
    assert.deepEqual(statuses, [failure]);
});

test("download percent stays below 100 until complete and is omitted for unknown totals", () => {
    assert.equal(downloadPercent({received: 1}), undefined);
    assert.equal(downloadPercent({total: 120}), undefined);
    assert.equal(downloadPercent({received: 0, total: 0}), undefined);
    assert.equal(downloadPercent({received: 0, total: 120}), "0%");
    assert.equal(downloadPercent({received: 1999, total: 2000}), "99%");
    assert.equal(downloadPercent({received: 2000, total: 2000}), "100%");
});
