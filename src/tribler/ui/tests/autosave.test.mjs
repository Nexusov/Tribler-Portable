import assert from "node:assert/strict";
import test from "node:test";
import {validBindings} from "../src/pages/Settings/bindings.ts";
import {createAutosave} from "../src/pages/Settings/autosave.ts";

const initial = {api: {key: "unchanged"}, libtorrent: {rate: 0, defaults: {hops: 1}}, list: [0]};

function setup(persist) {
    const saved = [];
    const errors = [];
    const queue = createAutosave({
        initial,
        valid: validBindings,
        persist: async (patch) => {
            saved.push(patch);
            await persist?.();
        },
        failed: (error, previous) => errors.push(previous),
    });
    return {queue, saved, errors};
}

test("opening a page makes no changes, text edits coalesce, leaving flushes", async () => {
    const {queue, saved} = setup();
    await queue.flush();
    assert.deepEqual(saved, []);
    queue.edit({...initial, list: [1]});
    queue.edit({...initial, list: [1, 2]});
    assert.deepEqual(saved, []);
    await queue.flush();
    assert.deepEqual(saved, [{list: [1, 2]}]);
});

test("changes persist in order even when reverting while the first write is slow", async () => {
    const gate = Promise.withResolvers();
    const {queue, saved} = setup(() => gate.promise);
    queue.change({...initial, libtorrent: {...initial.libtorrent, defaults: {hops: 2}}});
    queue.change(initial);
    await Promise.resolve();
    assert.deepEqual(saved, [{libtorrent: {defaults: {hops: 2}}}]);
    gate.resolve();
    await queue.flush();
    assert.deepEqual(saved[1], {libtorrent: {defaults: {hops: 1}}});
});

test("save failure restores last confirmed values and a later change can still save", async () => {
    let count = 0;
    const {queue, saved, errors} = setup(() => {
        if (++count === 2) {
            throw new Error("Offline");
        }
    });
    const first = {...initial, list: [3]};
    queue.change(first);
    queue.change({...initial, list: [4]});
    await queue.flush();
    assert.deepEqual(errors, [first]);
    queue.change({...first, libtorrent: {...first.libtorrent, rate: 38}});
    await queue.flush();
    assert.deepEqual(saved[2], {libtorrent: {rate: 38}});
});

test("validate edited bindings without blocking independent settings", () => {
    const next = {libtorrent: {listen_interface: "127.0.0.1", port: 0}};
    assert.equal(validBindings({libtorrent: {max_download_rate: 2000}}, initial), true);
    assert.equal(validBindings({libtorrent: {port: 0}}, next), true);
    assert.equal(validBindings({api: {http_port: -1}}, {api: {http_port: -1}}), false);
    assert.equal(validBindings({libtorrent: {proxy_server: "proxy:70000"}}, next), false);
    assert.equal(
        validBindings({libtorrent: {listen_interface: ""}}, {libtorrent: {listen_interface: "", port: 0}}),
        false
    );
    assert.equal(validBindings({ipv8: {interfaces: [{interface: "UDPIPv4", ip: "127."}]}}, next), false);
});

test("incomplete inputs remain editable until blur, valid text saves without blur", async (context) => {
    context.mock.timers.enable({apis: ["setTimeout"]});
    const saved = [];
    const queue = createAutosave({
        initial,
        persist: async (patch) => saved.push(patch),
        failed: assert.fail,
        valid: (patch) => patch.list.length === 2,
    });
    queue.edit({...initial, list: [1]});
    context.mock.timers.runAll();
    await Promise.resolve();
    assert.deepEqual(saved, []);
    queue.edit({...initial, list: [1, 2]});
    context.mock.timers.runAll();
    await Promise.resolve();
    assert.deepEqual(saved, [{list: [1, 2]}]);
});
