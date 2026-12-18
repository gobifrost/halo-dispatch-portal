import type { Appointment } from "@/types";
import type { SiteAddress } from "@/types/halo";

const MAPS_URL_LIMIT = 2048;
// Mobile browsers support three intermediate waypoints.
export const MAX_ROUTE_STOPS = 5;
const MAPS_BASE = "https://www.google.com/maps";

export type RouteVisit = Appointment & { appointmentSiteId: number };

export function getRouteVisits(appointments: Appointment[]): RouteVisit[] {
  return (
    appointments
      .filter(
        (visit): visit is RouteVisit =>
          !visit.isAllDay &&
          Number(visit.id) > 0 &&
          !visit.isOnlineMeeting &&
          typeof visit.appointmentSiteId === "number" &&
          Number.isInteger(visit.appointmentSiteId) &&
          visit.appointmentSiteId > 0 &&
          visit.appointmentSiteId <= 2_147_483_647,
      )
      .sort((a, b) => a.startTime.getTime() - b.startTime.getTime())
  );
}

export function siteLocation(site: SiteAddress | undefined): string | undefined {
  if (!site) return undefined;
  if (site.lat !== null && site.lon !== null) return `${site.lat},${site.lon}`;
  return site.address || undefined;
}

export function buildPlaceUrl(location: string): string | undefined {
  const url = `${MAPS_BASE}/search/?${new URLSearchParams({ api: "1", query: location })}`;
  return url.length <= MAPS_URL_LIMIT ? url : undefined;
}

export function buildRoute(locations: string[]): { url: string; count: number } | undefined {
  for (let count = Math.min(locations.length, MAX_ROUTE_STOPS); count > 0; count--) {
    const stops = locations.slice(0, count).map((location) => location.split("|").join(" "));
    const params = new URLSearchParams({
      api: "1",
      travelmode: "driving",
      destination: stops[count - 1],
    });
    if (count > 1) params.set("origin", stops[0]);
    if (count > 2) params.set("waypoints", stops.slice(1, -1).join("|"));
    const url = `${MAPS_BASE}/dir/?${params}`;
    if (url.length <= MAPS_URL_LIMIT) return { url, count };
  }
  return undefined;
}
