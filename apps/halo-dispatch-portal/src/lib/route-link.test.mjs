import assert from "node:assert/strict";
import test from "node:test";
import { build } from "esbuild";

const { outputFiles } = await build({
  entryPoints: [new URL("./route-link.ts", import.meta.url).pathname],
  bundle: true,
  format: "esm",
  write: false,
});
const source = Buffer.from(outputFiles[0].contents).toString("base64");
const { buildPlaceUrl, buildRoute, getRouteVisits, siteLocation } = await import(
  `data:text/javascript;base64,${source}`
);

await test("maps the mobile-compatible prefix in schedule order with supported waypoint syntax", () => {
  const route = buildRoute(["first", "second", "third", "fourth", "last included", "omitted"]);
  const { pathname, searchParams } = new URL(route.url);
  assert.equal(pathname, "/maps/dir/");
  assert.equal(route.count, 5);
  assert.equal(searchParams.get("origin"), "first");
  assert.equal(searchParams.get("destination"), "last included");
  assert.equal(searchParams.get("waypoints"), "second|third|fourth");
});

await test("routes a single visit as a destination and excludes overlong URLs", () => {
  const query = new URL(buildRoute(["39.8,-86.2"]).url).searchParams;
  assert.equal(query.get("destination"), "39.8,-86.2");
  assert.equal(query.has("origin"), false);
  assert.equal(buildRoute([]), undefined);
  assert.equal(buildRoute(["First", "A".repeat(2048)]).count, 1);
});

await test("uses a verified map pin or address for directions", () => {
  assert.equal(siteLocation({ lat: 39.8, lon: -86.2, address: "123 Main St" }), "39.8,-86.2");
  const address = siteLocation({ lat: null, lon: null, address: "123 Main St" });
  assert.equal(address, "123 Main St");
  const directions = new URL(buildRoute([address]).url);
  assert.equal(directions.searchParams.get("destination"), "123 Main St");
  assert.equal(siteLocation({ lat: null, lon: null, address: "", name: "HQ" }), undefined);
});

await test("routes only timed onsite appointments with an explicit appointment site", () => {
  const appointment = (id, hour, overrides) => ({
    id: String(id),
    startTime: new Date(2026, 11, 7, hour),
    ...overrides,
  });
  const visits = getRouteVisits([
    appointment(4, 12, { appointmentSiteId: 18 }),
    appointment(2, 8, { appointmentSiteId: 0, site_name: "Default ticket site" }),
    appointment(3, 10, { appointmentSiteId: 19, isOnlineMeeting: true }),
    appointment(-1, 0, { appointmentSiteId: 19 }),
    appointment(5, 9, { appointmentSiteId: 19, isAllDay: true }),
    appointment(6, 9, { appointmentSiteId: 20 }),
  ]);
  assert.deepEqual(
    visits.map(({ id }) => id),
    ["6", "4"],
  );
});

await test("enforces Google's URL limit for per-site searches after encoding", () => {
  assert.equal(new URL(buildPlaceUrl("HQ & Annex")).searchParams.get("query"), "HQ & Annex");
  assert.equal(buildPlaceUrl("é".repeat(400)), undefined);
});
