import assert from "node:assert/strict";
import {readdirSync, readFileSync} from "node:fs";
import test from "node:test";

const directory = new URL("../public/locales/", import.meta.url);

function readLocale(file) {
    return JSON.parse(readFileSync(new URL(file, directory), "utf8"));
}

function checkTranslations(source, translation, path) {
    if (typeof source !== "string") {
        assert.deepEqual(Object.keys(translation).sort(), Object.keys(source).sort(), path);

        for (const [key, value] of Object.entries(source)) {
            checkTranslations(value, translation[key], path + "." + key);
        }

        return;
    }

    assert.equal(typeof translation, "string", path);
    assert.ok(translation.trim(), path);
    const parameters = /{{[^{}]+}}/g;
    const tags = /<\/?[a-zA-Z]+>/g;
    assert.deepEqual(translation.match(parameters)?.sort(), source.match(parameters)?.sort(), path);
    assert.deepEqual(translation.match(tags), source.match(tags), path);
}

const english = readLocale("en_US.json");

for (const file of readdirSync(directory).filter((name) => name.endsWith(".json"))) {
    test(file + " has all translations, substitutions and markup", () => {
        checkTranslations(english, readLocale(file), file);
    });
}
