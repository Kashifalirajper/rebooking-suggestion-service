-- Run once in the Supabase SQL Editor.
-- Columns match the two CSVs in data/. Times have no time zone (spec OQ-7).

create table if not exists cancelled_bookings (
  booking_id                    text primary key,
  party_size                    int not null check (party_size > 0),
  lead_passenger_name           text,
  cancelled_flight_no           text,
  origin_airport                text not null,
  destination_airport           text not null,
  scheduled_departure           timestamp,
  cancellation_time             timestamp,
  fare_class                    text not null,
  fare_paid_usd                 numeric(10,2),
  waiver_eligible               boolean not null,
  onward_connection_flight_no   text,
  has_checked_bags              boolean,
  needs_wheelchair_assist       boolean,
  travels_with_infant           boolean,
  loyalty_tier                  text,
  hotel_voucher_issued          boolean,
  earliest_acceptable_departure timestamp not null,
  agent_note                    text
);

create table if not exists flight_seat_availability (
  flight_no               text primary key,
  origin_airport          text not null,
  destination_airport     text not null,
  departure_datetime      timestamp not null,
  arrival_datetime        timestamp,
  aircraft_type           text,
  open_seats_total        int not null check (open_seats_total >= 0),
  open_seats_adjacent_max int not null check (open_seats_adjacent_max >= 0),
  fare_class_open         text,
  base_fare_usd           numeric(10,2),
  flight_status           text not null check (flight_status in ('scheduled', 'delayed', 'cancelled')),
  weather_risk_flag       boolean
);

-- The service reads these with the secret key on the server. Keep them closed to the public API.
alter table cancelled_bookings enable row level security;
alter table flight_seat_availability enable row level security;
grant select, insert, update on cancelled_bookings, flight_seat_availability to service_role;

-- Output of POST /api/suggestions/run: one row per booking, latest run wins until the agent confirms.
create table if not exists rebooking_suggestions (
  booking_id  text primary key references cancelled_bookings (booking_id),
  status      text not null check (status in ('ready_to_confirm', 'split_party_confirm', 'no_option_found')),
  ladder_step text,
  flight_nos  text,
  picked_by   text,
  suggestion  jsonb not null,
  created_at  timestamptz not null default now(),
  confirmed_at timestamptz  -- set by POST /api/bookings/{id}/confirm; the booking then leaves the waiting list
);
alter table rebooking_suggestions enable row level security;
grant select, insert, update on rebooking_suggestions to service_role;

-- Upgrading a database made before the agent page:
-- delete from rebooking_suggestions;
-- alter table rebooking_suggestions drop constraint if exists rebooking_suggestions_status_check;
-- alter table rebooking_suggestions add constraint rebooking_suggestions_status_check
--   check (status in ('ready_to_confirm', 'split_party_confirm', 'no_option_found'));
-- alter table rebooking_suggestions add column if not exists confirmed_at timestamptz;
