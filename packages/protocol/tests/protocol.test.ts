import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {KINDS,eventSchema} from "../src/index.ts";
test("shared synthetic fixture is versioned and within protocol limits",()=>{
 const fixture=JSON.parse(readFileSync("tests/fixtures/events.json","utf8"));
 assert.equal(fixture.version,1);
 assert.ok(KINDS.includes(fixture.kind));
 assert.ok(fixture.summary.length<=500);
 for(const key of eventSchema.required) assert.ok(Object.hasOwn(fixture,key),key);
 assert.deepEqual(Object.keys(fixture).sort(),[...eventSchema.required].sort());
});
