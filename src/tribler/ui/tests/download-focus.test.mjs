import assert from "node:assert/strict";
import test from "node:test";
import {requestDownloadFocus} from "../src/components/download-focus.ts";

function setup(context, focused) {
    globalThis.document = Object.assign(new EventTarget(), {
        title: "Tribler",
        hidden: !focused,
        hasFocus: () => focused,
    });
    globalThis.window = new EventTarget();
    window.focus = context.mock.fn();
    context.after(() => {
        delete globalThis.window;
        delete globalThis.document;
    });
}

test("an active tab does not need a focus request or title change", (context) => {
    setup(context, true);
    requestDownloadFocus({label: "New download"});
    assert.equal(window.focus.mock.callCount(), 0);
    assert.equal(document.title, "Tribler");
});

test("successful focus leaves the title alone", (context) => {
    setup(context, false);
    window.focus = () => {
        document.hidden = false;
        document.hasFocus = () => true;
    };
    requestDownloadFocus({label: "New download"});
    assert.equal(document.title, "Tribler");
});

test("blocked focus marks the tab until focus or dialog cleanup", (context) => {
    setup(context, false);
    requestDownloadFocus({label: "New download"});
    assert.equal(window.focus.mock.callCount(), 1);
    assert.equal(document.title, "New download · Tribler");
    window.dispatchEvent(new Event("focus"));
    assert.equal(document.title, "Tribler");
    const cleanup = requestDownloadFocus({label: "New download"});
    cleanup();
    assert.equal(document.title, "Tribler");
    document.title = "Another page";
    window.dispatchEvent(new Event("focus"));
    assert.equal(document.title, "Another page");
});

test("only the receiving tab displays the temporary desktop marker until selected", (context) => {
    setup(context, false);
    context.mock.timers.enable({apis: ["setTimeout"]});
    requestDownloadFocus({label: "New download", marker: "1234567890abcdef"});
    assert.equal(document.title, "New download · Tribler [1234567890abcdef]");
    document.hidden = false;
    document.dispatchEvent(new Event("visibilitychange"));
    context.mock.timers.runAll();
    assert.equal(document.title, "Tribler");
});

test("if the desktop cannot select the tab the localized notification remains", (context) => {
    setup(context, false);
    context.mock.timers.enable({apis: ["setTimeout"]});
    const cleanup = requestDownloadFocus({label: "New download", marker: "1234567890abcdef"});
    context.mock.timers.runAll();
    assert.equal(document.title, "New download · Tribler");
    cleanup();
    assert.equal(document.title, "Tribler");
});

test("an explicit focus denial still leaves a notification and cleanup cancels the timer", (context) => {
    setup(context, false);
    window.focus = () => {
        throw new DOMException("Focus denied");
    };
    context.mock.timers.enable({apis: ["setTimeout"]});
    const cleanup = requestDownloadFocus({label: "New download", marker: "1234567890abcdef"});
    assert.equal(document.title, "New download · Tribler [1234567890abcdef]");
    cleanup();
    context.mock.timers.runAll();
    assert.equal(document.title, "Tribler");
});
