
import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";

const root = new URL("../", import.meta.url);

function source(path) {
  const url = new URL(path, root);
  assert.ok(existsSync(url), `Missing: ${path}`);
  return readFileSync(url, "utf8");
}

test("All four private route layouts exist", () => {
  const pages = ["counters", "services", "queue", "staff"];

  for (const page of pages) {
    source(`src/app/app/${page}/layout.jsx`);
  }
});

test("Root layout uses Next.js font optimization", () => {
  assert.match(
    source("src/app/layout.jsx"),
    /next\/font\/google/
  );
});

test("QR component uses Next.js Image", () => {
  assert.match(
    source("src/components/qr-card.jsx"),
    /next\/image/
  );
});

test("Services page supports branch offerings", () => {
  assert.match(
    source("src/app/app/services/page.jsx"),
    /offerings/i
  );
});

test("Services page supports counter mappings", () => {
  assert.match(
    source("src/app/app/services/page.jsx"),
    /mappings/i
  );
});

test("Counters page supports staff-aware behavior", () => {
  assert.match(
    source("src/app/app/counters/page.jsx"),
    /STAFF/
  );
});

test("Live queue retains counter operations", () => {
  const queue = source("src/app/app/queue/page.jsx");
  assert.match(queue, /counter/i);
  assert.match(queue, /call/i);
});

test("Staff management page still exists", () => {
  source("src/app/app/staff/page.jsx");
});

test("Reports page remains available", () => {
  source("src/app/app/reports/page.jsx");
});
