"""Milestone 0: check GO Transit's GTFS-Realtime feeds with the Metrolinx API key.

For each feed it prints the HTTP status, the format, the number of entities and one
example entity. It then checks how many trip_ids in the live feeds exist in the
static trips table. The key is read from .env and never printed.

Usage:  python check_feeds.py
"""

import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from google.protobuf import text_format
from google.transit import gtfs_realtime_pb2

from db import get_connection
from ingest import BASE_URL, safe_error

# Feed name -> path in the Metrolinx Open Data API.
FEED_PATHS = {
    "TripUpdates": "TripUpdates",
    "VehiclePositions": "VehiclePosition",
    "Alerts": "Alerts",
}
# How many lines of the example entity to show.
EXAMPLE_LINES = 40


def fetch(feed_path, api_key):
    """Call one feed and return (HTTP status, content type, body bytes)."""
    request = Request(
        BASE_URL + feed_path + "?key=" + api_key,
        headers={"Accept": "application/x-protobuf"},
    )
    try:
        with urlopen(request, timeout=60) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except HTTPError as error:
        return error.code, error.headers.get("Content-Type", ""), error.read()


def parse_protobuf(body):
    """Return the body as a FeedMessage, or None if it is not a GTFS-Realtime protobuf."""
    feed = gtfs_realtime_pb2.FeedMessage()
    try:
        feed.ParseFromString(body)
    except Exception:
        return None
    # An empty or non-protobuf body can "parse" into an empty message; require a header.
    return feed if feed.HasField("header") else None


def example_entity(feed):
    """The first entity in readable text, cut to EXAMPLE_LINES lines."""
    if not feed.entity:
        return "(no entities)"
    lines = text_format.MessageToString(feed.entity[0]).splitlines()
    if len(lines) > EXAMPLE_LINES:
        lines = lines[:EXAMPLE_LINES] + [f"... ({len(lines) - EXAMPLE_LINES} more lines)"]
    return "\n".join(lines)


def feed_trip_ids(feed):
    """Distinct trip_ids mentioned in a TripUpdates or VehiclePositions feed."""
    trip_ids = set()
    for entity in feed.entity:
        if entity.HasField("trip_update") and entity.trip_update.trip.trip_id:
            trip_ids.add(entity.trip_update.trip.trip_id)
        if entity.HasField("vehicle") and entity.vehicle.trip.trip_id:
            trip_ids.add(entity.vehicle.trip.trip_id)
    return trip_ids


def report_feed(name, path, api_key):
    """Print the check for one feed and return its parsed FeedMessage (or None)."""
    status, content_type, body = fetch(path, api_key)
    feed = parse_protobuf(body) if status == 200 else None
    print(f"=== {name}  (api/V1/Gtfs/Feed/{path})")
    print(f"HTTP status:  {status}")
    print(f"Content-Type: {content_type or '(none)'}")
    print(f"Size:         {len(body):,} bytes")
    if feed is None:
        print("Format:       not GTFS-Realtime protobuf")
        print("Body starts:  " + body[:200].decode("utf-8", errors="replace").replace(api_key, "***"))
    else:
        print("Format:       GTFS-Realtime protobuf, version " + feed.header.gtfs_realtime_version)
        print(f"Feed time:    {feed.header.timestamp}")
        print(f"Entities:     {len(feed.entity):,}")
        print("Example entity:")
        print(example_entity(feed))
    print()
    return feed


def report_match_rate(trip_ids):
    """Print how many live trip_ids exist in the static trips table."""
    if not trip_ids:
        print("No trip_ids in the live feeds, so no match rate.")
        return
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT trip_id FROM trips WHERE trip_id = ANY(%s)", (list(trip_ids),)
        ).fetchall()
    matched = {trip_id for (trip_id,) in rows}
    rate = len(matched) / len(trip_ids)
    print(f"=== trip_id match with the static trips table")
    print(f"Live trip_ids: {len(trip_ids):,}   found in trips: {len(matched):,}   match rate: {rate:.1%}")
    unmatched = sorted(trip_ids - matched)
    if unmatched:
        print("Examples not found:", ", ".join(unmatched[:10]))


def main():
    """Check every feed, then the trip_id match rate."""
    api_key = os.getenv("METROLINX_API_KEY", "").strip()
    if not api_key:
        sys.exit("METROLINX_API_KEY is not set in .env (see docs/setup.md).")
    trip_ids = set()
    for name, path in FEED_PATHS.items():
        try:
            feed = report_feed(name, path, api_key)
        except URLError as error:
            print(f"=== {name}: request failed: {safe_error(error, api_key)}\n")
            continue
        if feed is not None and name != "Alerts":
            trip_ids |= feed_trip_ids(feed)
    report_match_rate(trip_ids)


if __name__ == "__main__":
    main()
