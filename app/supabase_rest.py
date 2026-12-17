"""Shared Supabase REST settings for the scripts. Reads keys from .env, never prints them."""
import os

from dotenv import load_dotenv

load_dotenv()

TABLES = {
    "cancelled_bookings": ("data/cancelled_bookings_denver_storm.csv", "booking_id"),
    "flight_seat_availability": ("data/flight_seat_availability.csv", "flight_no"),
}


def rest(table):
    """Return (url, headers) for a table, or raise if the Supabase settings are missing."""
    url, key = os.getenv("SUPABASE_URL", "").rstrip("/"), os.getenv("SUPABASE_SECRET_KEY", "")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SECRET_KEY must be set in .env")
    headers = {"apikey": key}
    if not key.startswith("sb_"):  # legacy service_role JWT also goes in Authorization
        headers["Authorization"] = f"Bearer {key}"
    return f"{url}/rest/v1/{table}", headers
