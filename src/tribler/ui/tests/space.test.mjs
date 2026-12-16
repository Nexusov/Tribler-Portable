import assert from "node:assert/strict";
import test from "node:test";
import {hasMoveShortfall, spaceRows} from "../src/dialogs/space.ts";

const drive = {free: 100, planned: 80};
const plan = {destination: {free: 200, planned: 10}, completion: drive, same_volume: false, incomplete: false};

test("a third 40 GB download exceeds 100 GB with two transfers pending", () => {
    const [download, move] = spaceRows({plan, moving: true, required: 40});
    assert.equal(download.short, 0);
    assert.equal(move.available, 20);
    assert.equal(move.short, 20);
    assert.equal(spaceRows({plan, moving: true, required: 20})[1].short, 0);
});

test("same drive and disabled moves only count the source once", () => {
    const shared = spaceRows({plan: {...plan, same_volume: true}, moving: true, required: 20});
    assert.equal(shared.length, 1);
    assert.equal(shared[0].label, "SpaceShared");
    assert.equal(spaceRows({plan, moving: false, required: 20}).length, 1);
});

test("unavailable drives and unknown torrent sizes do not report a false zero", () => {
    const rows = spaceRows({plan: {...plan, completion: null}, moving: true});
    assert.equal(rows[1].disk, null);
    assert.equal(rows[0].short, undefined);
});

test("overcommitted disk shows the full deficit and no negative availability", () => {
    const [row] = spaceRows({plan: {...plan, destination: {free: 10, planned: 30}}, moving: false, required: 40});
    assert.equal(row.available, 0);
    assert.equal(row.short, 60);
});

test("show the table only for a known shortage on the move target", () => {
    const estimate = {plan, moving: true, required: 40};
    assert.equal(hasMoveShortfall(spaceRows(estimate)), true);
    assert.equal(hasMoveShortfall(spaceRows({...estimate, required: 20})), false);
    assert.equal(hasMoveShortfall(spaceRows({...estimate, required: 10})), false);
    assert.equal(hasMoveShortfall(spaceRows({plan, moving: true})), false);
    assert.equal(hasMoveShortfall(spaceRows({...estimate, plan: {...plan, completion: null}})), false);
});

test("a shortage on the download drive alone does not display the transfer table", () => {
    const sourceFull = {...plan, destination: drive, completion: plan.destination};
    const estimate = {plan: sourceFull, moving: true, required: 40};
    assert.equal(spaceRows(estimate)[0].short, 20);
    assert.equal(hasMoveShortfall(spaceRows(estimate)), false);
    assert.equal(hasMoveShortfall(spaceRows({...estimate, moving: false})), false);
    assert.equal(hasMoveShortfall(spaceRows({...estimate, plan: {...sourceFull, same_volume: true}})), false);
});
