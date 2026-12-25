-- Supabase Row Level Security (RLS) policies for SkipTraffic
-- Run after applying Alembic migration 0001_initial_schema on Supabase.
-- Note: FastAPI uses server-side DATABASE_URL credentials and enforces user_id scoping.
-- These policies ensure direct Supabase PostgREST/anon access cannot leak user data.

ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.vehicles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.vehicle_energy_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.trips ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.routes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.route_segments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.trip_stops ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.energy_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reroute_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.stations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.station_connectors ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.station_fuel_types ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.traffic_observations ENABLE ROW LEVEL SECURITY;

-- Users can only read/update their own profile
CREATE POLICY users_self_select ON public.users
    FOR SELECT USING (auth.uid() = id);
CREATE POLICY users_self_update ON public.users
    FOR UPDATE USING (auth.uid() = id);

-- Vehicles scoped to owner
CREATE POLICY vehicles_owner_all ON public.vehicles
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY vehicle_energy_profiles_owner_all ON public.vehicle_energy_profiles
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.vehicles v
            WHERE v.id = vehicle_id AND v.user_id = auth.uid()
        )
    );

-- Trips & child records scoped to owner
CREATE POLICY trips_owner_all ON public.trips
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY routes_owner_all ON public.routes
    FOR ALL USING (
        trip_id IS NULL OR EXISTS (
            SELECT 1 FROM public.trips t WHERE t.id = trip_id AND t.user_id = auth.uid()
        )
    );

CREATE POLICY trip_stops_owner_all ON public.trip_stops
    FOR ALL USING (
        EXISTS (SELECT 1 FROM public.trips t WHERE t.id = trip_id AND t.user_id = auth.uid())
    );

CREATE POLICY energy_records_owner_all ON public.energy_records
    FOR ALL USING (
        EXISTS (SELECT 1 FROM public.trips t WHERE t.id = trip_id AND t.user_id = auth.uid())
    );

CREATE POLICY reroute_events_owner_all ON public.reroute_events
    FOR ALL USING (
        EXISTS (SELECT 1 FROM public.trips t WHERE t.id = trip_id AND t.user_id = auth.uid())
    );

-- Public read access for stations & traffic observations (writes restricted to backend service role)
CREATE POLICY stations_public_read ON public.stations
    FOR SELECT USING (true);
CREATE POLICY station_connectors_public_read ON public.station_connectors
    FOR SELECT USING (true);
CREATE POLICY station_fuel_types_public_read ON public.station_fuel_types
    FOR SELECT USING (true);
CREATE POLICY traffic_observations_public_read ON public.traffic_observations
    FOR SELECT USING (true);
