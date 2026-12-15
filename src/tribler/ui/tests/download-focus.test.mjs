import assert from "node:assert/strict";
import test from "node:test";
import {requestDownloadFocus} from "../src/components/download-focus.ts";

function setup(context, focused) {
    globalThis.document = {title: "Tribler", hidden: !focused, hasFocus: () => focused};
    globalThis.window = new EventTarget();
    window.focus = context.mock.fn();
    context.after(() => {
        delete globalThis.window;
        delete globalThis.document;
    });
}

test("an active tab does not need a focus request or title change", (context) => {
    setup(context, true);
    requestDownloadFocus("New download");
    assert.equal(window.focus.mock.callCount(), 0);
    assert.equal(document.title, "Tribler");
});

test("successful focus leaves the title alone", (context) => {
    setup(context, false);
    window.focus = () => {
        document.hidden = false;
        document.hasFocus = () => true;
    };
    requestDownloadFocus("New download");
    assert.equal(document.title, "Tribler");
});

test("blocked focus marks the tab until focus or dialog cleanup", (context) => {
    setup(context, false);
    requestDownloadFocus("New download");
    assert.equal(window.focus.mock.callCount(), 1);
    assert.equal(document.title, "New download · Tribler");
    window.dispatchEvent(new Event("focus"));
    assert.equal(document.title, "Tribler");
    const cleanup = requestDownloadFocus("New download");
    cleanup();
    assert.equal(document.title, "Tribler");
    document.title = "Another page";
    window.dispatchEvent(new Event("focus"));
    assert.equal(document.title, "Another page");
});
