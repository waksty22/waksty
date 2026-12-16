import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const source = await readFile(new URL("../static/js/vocabulary.js", import.meta.url), "utf8");
const { correctDefinition } = await import(
    "data:text/javascript;base64," + Buffer.from(source).toString("base64")
);
const fields = { word: "coq", meaning: "un oiseau mâle", evidence: "Le créateur précise le sens du mot." };

test("a missing definition or proof never prompts or submits", async () => {
    for (const invalid of [{ word: "" }, { meaning: "" }, { evidence: "court" }]) {
        await assert.rejects(correctDefinition({ ...fields, ...invalid }, assert.fail, assert.fail),
            /Indique|Décris/);
    }
});

test("cancelled corrections never submit", async () => {
    assert.equal(await correctDefinition(fields, () => false, assert.fail), false);
});

test("an explicit correction submits the reviewed definition without progression", async () => {
    const calls = [];
    assert.equal(await correctDefinition(fields, message => {
        assert.ok(message.includes(fields.word) && message.includes(fields.meaning));
        return true;
    }, (...args) => calls.push(args)), true);
    assert.deepEqual(calls, [["/api/language/correct", {
        method: "POST", body: { ...fields, supervisor_approved: true }
    }]]);
});
