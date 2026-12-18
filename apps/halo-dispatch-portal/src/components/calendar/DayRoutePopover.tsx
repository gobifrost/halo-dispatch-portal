import { useEffect, useState } from "react";
import { ExternalLink, MapPin, Route } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { buildPlaceUrl, buildRoute, siteLocation, type RouteVisit } from "@/lib/route-link";
import { getSiteAddresses } from "@/services/halo-api";
import type { SiteAddress } from "@/types/halo";

const SITE_LOOKUP_LIMIT = 20;

type AddressLookup =
  | { state: "loading" }
  | { state: "error" }
  | { state: "ready"; sites: Map<number, SiteAddress> };

function DayRouteStops({ visits, siteKey }: { visits: RouteVisit[]; siteKey: string }) {
  const [lookup, setLookup] = useState<AddressLookup>({ state: "loading" });
  useEffect(() => {
    let active = true;
    getSiteAddresses(siteKey.split(",").map(Number)).then(
      ({ sites }) => {
        if (active) setLookup({ state: "ready", sites: new Map(sites.map((s) => [s.site_id, s])) });
      },
      () => {
        if (active) setLookup({ state: "error" });
      },
    );
    return () => {
      active = false;
    };
  }, [siteKey]);

  const loading = lookup.state === "loading";
  const stops = visits.map((visit) => {
    const site = lookup.state === "ready" ? lookup.sites.get(visit.appointmentSiteId) : undefined;
    return {
      visit,
      site,
      name: site?.name || visit.location?.trim(),
      location: siteLocation(site),
    };
  });
  const locations = stops.flatMap(({ location }) => (location ? [location] : []));
  const route = buildRoute(locations);

  return (
    <>
      <div className="mb-2 text-sm font-medium">Onsite visits in schedule order</div>
      <ol className="space-y-2">
        {stops.map(({ visit, site, name, location }) => {
          const query = location || [name, visit.client_name].filter(Boolean).join(", ");
          const placeUrl = name || location ? buildPlaceUrl(query) : undefined;
          return (
            <li key={visit.id} className="text-sm leading-snug">
              <div className="flex items-baseline gap-2">
                <span className="shrink-0 font-mono text-xs text-muted-foreground">
                  {visit.startTime.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}
                </span>
                <span className="min-w-0 break-words font-medium">
                  {visit.subject || visit.ticketId || "Appointment"}
                </span>
              </div>
              <div className="mt-0.5 flex items-start gap-1 text-xs text-muted-foreground">
                <MapPin aria-hidden="true" className="mt-0.5 h-3 w-3 shrink-0" />
                <div className="min-w-0 break-words">
                  {name && <div>{name}</div>}
                  {site?.address || (!loading && !location && "Address unavailable")}
                </div>
                {placeUrl && (
                  <a
                    href={placeUrl}
                    target="_blank"
                    rel="noreferrer"
                    aria-label={`Open ${name || "this site"} in Google Maps`}
                    className="shrink-0 rounded-sm p-0.5 focus-visible:outline-2"
                  >
                    <ExternalLink aria-hidden="true" className="h-3 w-3" />
                  </a>
                )}
              </div>
            </li>
          );
        })}
      </ol>
      {loading && <output className="mt-2 block text-xs">Loading addresses…</output>}
      {lookup.state === "error" && (
        <output className="mt-2 block text-xs text-destructive">
          Address lookup failed. Reopen the route to try again.
        </output>
      )}
      {route && (
        <Button asChild className="mt-3 w-full">
          <a href={route.url} target="_blank" rel="noreferrer">
            <Route /> Open route in Google Maps
          </a>
        </Button>
      )}
      {!loading && (!route || route.count < stops.length) && (
        <p className="mt-2 text-xs text-muted-foreground">
          {route
            ? `Google Maps route includes ${route.count} of ${stops.length} scheduled visits.`
            : "A street address or map pin is needed for directions."}
        </p>
      )}
    </>
  );
}

export function DayRoutePopover({
  agentName,
  visits,
}: {
  agentName: string;
  visits: RouteVisit[];
}) {
  const [open, setOpen] = useState(false);
  const siteKey = [...new Set(visits.map((visit) => visit.appointmentSiteId))]
    .slice(0, SITE_LOOKUP_LIMIT)
    .join(",");

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="h-6 w-6 shrink-0"
          title={`Day route for ${agentName}`}
          aria-label={`Day route for ${agentName}`}
        >
          <Route className="h-4 w-4" />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        aria-label={`Day route for ${agentName}`}
        className="w-80 max-w-[calc(100vw-1rem)] max-h-[min(24rem,var(--radix-popover-content-available-height))] overflow-auto"
      >
        {open && <DayRouteStops key={siteKey} visits={visits} siteKey={siteKey} />}
      </PopoverContent>
    </Popover>
  );
}
