import assert from "node:assert/strict";
import test from "node:test";
import {completionDefaults, completionState, changeCompletion} from "../src/components/completion.ts";

const empty = {completed_dir: "", remembered_completed_dir: ""};
const active = {completed_dir: "D:/Done", remembered_completed_dir: ""};
const remembered = {completed_dir: "", remembered_completed_dir: "D:/Done"};

test("one-off moves do not enable future transfers", () => {
    const state = {...completionState(empty), enabled: true, path: "D:/Done"};
    assert.deepEqual(completionDefaults(state), empty);
    assert.deepEqual(completionDefaults({...state, remember: true}), remembered);
    assert.equal(completionState(remembered).enabled, false);
    assert.equal(completionState(remembered).path, "D:/Done");
});

test("enabling the default also remembers the folder", () => {
    const state = {...completionState(empty), enabled: true, path: "D:/Done"};
    const next = changeCompletion({state, change: {byDefault: true}});
    assert.equal(next.remember, true);
    assert.deepEqual(completionDefaults(next), active);
    assert.deepEqual(completionDefaults({...next, byDefault: false}), remembered);
    assert.deepEqual(completionDefaults(changeCompletion({state: next, change: {remember: false}})), empty);
});

test("legacy active paths survive and disabling one download does not clear the default", () => {
    const state = completionState({completed_dir: "D:/Done"});
    assert.equal(state.enabled, true);
    assert.deepEqual(completionDefaults({...state, enabled: false}), active);
    assert.deepEqual(completionDefaults({...state, path: "   "}), empty);
});
