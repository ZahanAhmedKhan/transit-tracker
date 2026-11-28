# GO Transit real-time feed (Milestone 0)

Checked on 2026-11-27 at about 20:05 Toronto time with `python check_feeds.py`, using the
Metrolinx Open Data API key from `.env`.

## Endpoints

Base URL: `https://api.openmetrolinx.com/OpenDataAPI/api/V1/Gtfs/Feed/`. The key goes in the
query string (`?key=...`), and the `Accept: application/x-protobuf` header asks for protobuf.
Without a valid key every endpoint returns HTTP 401 with an empty body.

| Feed | Path | HTTP status | Format | Entities | Size |
|---|---|---|---|---|---|
| Trip updates | `TripUpdates` | 200 | GTFS-Realtime protobuf 2.0 | 78 | 34,677 bytes |
| Vehicle positions | `VehiclePosition` | 200 | GTFS-Realtime protobuf 2.0 | 78 | 12,843 bytes |
| Alerts | `Alerts` | 200 | GTFS-Realtime protobuf 2.0 | 75 | 95,038 bytes |

All three work with the key; none is restricted. The tracker stores trip updates and vehicle
positions. Alerts are not stored (they describe station notices and service changes, not arrivals).

## What a trip update looks like

```
trip_update {
  trip {
    trip_id: "20261127-41-41731"
    start_time: "19:55:00"
    start_date: "20261127"
    schedule_relationship: SCHEDULED
    route_id: "09261126-41"
    direction_id: 1
  }
  stop_time_update {
    departure { delay: 2933  time: 1795839893  uncertainty: 0 }
    stop_id: "00139"
    schedule_relationship: SCHEDULED
  }
  ... one stop_time_update per remaining stop
}
```

Things that matter for the tracker:

- **No `stop_sequence`.** Every stop-time update has a `stop_id` but none has a
  `stop_sequence` (0 of 1,038 in one snapshot). `refresh_metrics.py` therefore finds the
  scheduled stop by trip and `stop_id`.
- **Only departures.** Every update has a `departure` (time and delay) and none has an
  `arrival`. The departure time is used as the observed time at the stop.
- **Passed stops drop out.** A trip lists only its upcoming stops, starting with the stop it
  is approaching; stops passed a few minutes ago can still appear (the earliest was 5 minutes
  before the snapshot). So the last update seen for a stop is the one closest to the real event.
- **Predictions reach far ahead.** One snapshot had 1,038 stop predictions for 80 trips,
  reaching up to 153 minutes ahead; 235 of them were within 15 minutes of the snapshot.
- `start_date` is filled, so the service date comes straight from the feed.
- No cancelled trips or skipped stops were in the snapshot, so those code paths are covered
  by the tests with hand-made feeds only.

## trip_id match with the static schedule

All 78 trip_ids in the live TripUpdates and VehiclePosition feeds were found in the static
`trips` table: **match rate 100.0%** (78 of 78), measured by `check_feeds.py` with
`SELECT trip_id FROM trips WHERE trip_id = ANY(...)`. GO's trip_ids start with the service
date (`20261127-41-41731`), and the schedule window (3 days back to 14 days ahead) covers today.
