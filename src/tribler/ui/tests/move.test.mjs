import assert from "node:assert/strict";
import test from "node:test";
import {
    canMove,
    canScheduleMove,
    hasPlannedMove,
    moveState,
    moveLabel,
    moveDrive,
    compactPath,
    isCompletedTransfer,
} from "../src/pages/Downloads/move.ts";

const download = {
    status: "SEEDING",
    progress: 1,
    destination: "D:\\Temp",
    completed_dir: "E:\\Movies",
    completion_move_status: "",
    completion_move_time: 0,
    completion_move_source: "",
    completion_move_cross_volume: false,
};

test("successful moves require a receipt and retain the current seeding or stopped status", () => {
    assert.equal(moveState(download), "");
    assert.equal(moveState({...download, completion_move_source: "D:\\Temp"}), "");
    const moved = {...download, completion_move_time: 1780000000, completion_move_source: "D:\\Temp"};
    assert.equal(moveState(moved), "moved");
    assert.equal(moveState({...moved, completion_move_time: 1}), "moved");
    assert.equal(moveState({...moved, status: "STOPPED"}), "moved");
    assert.equal(moveState({...moved, status: "DOWNLOADING", progress: 0.9}), "");
    assert.equal(moveState({...moved, completion_move_status: "moving"}), "moving");
});

test("in-progress and retry states override seeding without hiding actual torrent errors", () => {
    for (const status of ["queued", "moving", "space", "network", "unavailable", "denied", "exists", "failed"]) {
        const job = {...download, completion_move_status: status};
        assert.equal(moveState(job), status);
        assert.equal(isCompletedTransfer(job), true);
        assert.equal(moveState({...job, status: "STOPPED_ON_ERROR"}), "");
    }
    assert.equal(moveState({...download, status: "MOVING"}), "moving");
    assert.equal(isCompletedTransfer({...download, status: "MOVING", progress: 0.2}), false);
    assert.equal(isCompletedTransfer({...download, status: "STOPPED"}), false);
});

test("same-volume moves, cross-volume targets and drive-specific warnings", () => {
    const label = (state, extra) => moveLabel({state, download: {...download, ...extra}});
    assert.equal(label("moving"), "MoveInProgress");
    assert.equal(label("moving", {completion_move_cross_volume: true}), "MoveToPath");
    assert.equal(label("space"), "MoveSpaceOn");
    assert.equal(label("space", {completed_dir: "/media/usb"}), "MoveSpace");
    assert.equal(label("unavailable"), "MoveDrive");
    assert.equal(label("source_unavailable"), "MoveDrive");
    assert.equal(moveDrive({state: "source_unavailable", download}), "D:");
    assert.equal(moveDrive({state: "unavailable", download}), "E:");
    assert.equal(label("unavailable", {completed_dir: "/media/usb"}), "MoveDriveUnknown");
    assert.equal(label("network"), "MoveNetwork");
    assert.equal(label("exists"), "MoveExists");
    assert.equal(label("denied"), "MoveDenied");
    assert.equal(label("failed"), "MoveFailed");
    assert.equal(label("queued"), "MoveQueued");
    assert.equal(label("moved"), "MoveSuccess");
});

test("keep the drive or server and final folder in compact paths", () => {
    assert.equal(compactPath("E:\\Movies"), "E:\\Movies");
    assert.equal(compactPath("E:\\"), "E:\\");
    assert.equal(compactPath("E:\\Cinema\\Drama\\2025\\Movies\\"), "E:\\…\\Movies");
    assert.equal(compactPath("\\\\NAS\\Media\\Family\\Movies"), "\\\\NAS\\…\\Movies");
    assert.equal(compactPath("/media/alex/archive/Films"), "/…/Films");
    for (const path of [
        "/media/users/Films",
        "Movies and trailers/Extras",
        "/a/very-long-folder-name",
        "/a-very-long-folder-name",
    ]) {
        assert.equal(compactPath(path), path);
    }
    assert.equal(compactPath("D:/Films/Downloads/Ready"), "D:/…/Ready");
});

test("schedule partial and pending jobs, but never start two moves at once", () => {
    const finished = {...download, destination: download.completed_dir};
    assert.equal(canMove(finished), true);
    assert.equal(canScheduleMove(finished), false);
    assert.equal(hasPlannedMove(finished), false);
    assert.equal(canScheduleMove({...download, completed_dir: ""}), false);
    assert.equal(canScheduleMove({...download, completed_dir: "", progress: 0.3}), true);
    assert.equal(canScheduleMove({...download, completion_move_status: "space"}), true);
    assert.equal(canMove({...download, completion_move_status: "moving"}), false);
    const queued = {...download, completion_move_status: "queued"};
    assert.equal(canScheduleMove(queued), true);
    assert.equal(canMove({...queued, completion_move_target: "D:\\Other"}), false);
    assert.equal(canScheduleMove({...download, status: "MOVING"}), false);
});
