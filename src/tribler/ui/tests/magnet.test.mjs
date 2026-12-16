import assert from "node:assert/strict";
import test from "node:test";
import {lookupMagnet, magnetPhase} from "../src/dialogs/magnet.ts";

const timeout = {errorCode: 504, error: {handled: true, message: "Timed out"}};

function setup(responses) {
    const calls = [];
    const attempts = [];
    const controller = new AbortController();
    const lookup = (hops) =>
        lookupMagnet({
            hops,
            signal: controller.signal,
            onAttempt: (attempt) => attempts.push(attempt),
            load: async (route) => {
                calls.push(route);
                return responses.shift();
            },
        });
    return {calls, attempts, controller, lookup};
}

test("a timeout retries once on the selected route, including explicit direct mode", async () => {
    for (const hops of [0, 1, 2, 3]) {
        const files = {files: [{name: "test"}]};
        const {lookup, calls, attempts} = setup([timeout, files]);
        assert.equal(await lookup(hops), files);
        assert.deepEqual(calls, [hops, hops]);
        assert.deepEqual(attempts, [1, 2]);
    }
});

test("exhausted attempts keep the error and never fall back to direct", async () => {
    const {lookup, calls} = setup([timeout, timeout]);
    assert.equal(await lookup(1), timeout);
    assert.deepEqual(calls, [1, 1]);
});

test("cancelling while waiting for metadata stops retries", async () => {
    const {lookup, calls, controller} = setup([timeout]);
    const pending = lookup(1);
    controller.abort();
    await pending;
    assert.deepEqual(calls, [1]);
});

test("invalid links and connection errors are not retried automatically", async () => {
    for (const error of [{...timeout, errorCode: 400}, undefined]) {
        const {lookup, calls} = setup([error]);
        assert.equal(await lookup(1), error);
        assert.deepEqual(calls, [1]);
    }
});

test("magnet status distinguishes exit discovery, building and peers on the selected route", () => {
    const tunnels = {tunnel_exits: 0, tunnel_ready_hops: [2]};
    assert.equal(magnetPhase({hops: 0}), "FindingPeers");
    assert.equal(magnetPhase({hops: 1}), "WaitingForExit");
    assert.equal(magnetPhase({hops: 1, tunnels}), "FindingExits");
    assert.equal(magnetPhase({hops: 2, tunnels}), "FindingPeers");
    assert.equal(magnetPhase({hops: 3, tunnels: {...tunnels, tunnel_exits: 4}}), "BuildingTunnel");
    assert.equal(magnetPhase({hops: 3, tunnels: {tunnel_exits: 4}}), "WaitingForExit");
});
