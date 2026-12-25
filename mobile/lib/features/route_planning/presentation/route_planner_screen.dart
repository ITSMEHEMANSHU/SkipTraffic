import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:maplibre_gl/maplibre_gl.dart';

import '../../../config/app_config.dart';
import '../../../config/theme.dart';
import '../../../core/providers/app_providers.dart';
import '../../../core/widgets/stitch_widgets.dart';
import '../../../data/models/models.dart';

class RoutePlannerScreen extends ConsumerStatefulWidget {
  const RoutePlannerScreen({super.key});

  @override
  ConsumerState<RoutePlannerScreen> createState() => _RoutePlannerScreenState();
}

class _RoutePlannerScreenState extends ConsumerState<RoutePlannerScreen> {
  MapLibreMapController? _mapCtrl;
  GeoPointModel? _origin;
  GeoPointModel? _destination;
  bool _loading = false;
  bool _stationsShown = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    // Pre-fetch saved DB vehicles in background without auto-selecting any default
    Future.microtask(() => ref.read(savedVehiclesProvider.future));
  }

  @override
  void dispose() {
    _mapCtrl = null;
    super.dispose();
  }

  Future<void> _recenterGps() async {
    if (!ref.read(locationConsentProvider)) {
      setState(() => _error = 'Enable Location Consent in Trip History & Settings to use GPS.');
      return;
    }
    setState(() => _error = null);
    try {
      final loc = await ref.read(locationServiceProvider).getCurrentLocation();
      final point = GeoPointModel(lat: loc.lat, lon: loc.lon, label: 'Current Location');
      if (!mounted) return;
      setState(() => _origin = point);
      final ctrl = _mapCtrl;
      if (ctrl == null) return;
      await ctrl.animateCamera(
        CameraUpdate.newLatLngZoom(LatLng(loc.lat, loc.lon), AppConfig.defaultZoom),
      );
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    }
  }

  Future<void> _openPlaceSearch() async {
    final result = await context.push<GeoPointModel>(
      '/search',
      extra: _origin != null
          ? {'lat': _origin!.lat, 'lon': _origin!.lon}
          : {'lat': AppConfig.defaultLat, 'lon': AppConfig.defaultLon},
    );
    if (!mounted || result == null) return;
    setState(() {
      _destination = result;
      _error = null;
    });
    await _drawDestinationMarker(result);
  }

  Future<void> _drawDestinationMarker(GeoPointModel place) async {
    final ctrl = _mapCtrl;
    if (!mounted || ctrl == null) return;
    await ctrl.clearCircles();
    if (!mounted || _mapCtrl == null) return;
    await ctrl.addCircle(
      CircleOptions(
        geometry: LatLng(place.lat, place.lon),
        circleRadius: 8.5,
        circleColor: '#0EA5E9',
        circleStrokeWidth: 2.5,
        circleStrokeColor: '#FFFFFF',
      ),
    );
    if (!mounted || _mapCtrl == null) return;
    await ctrl.animateCamera(
      CameraUpdate.newLatLngZoom(LatLng(place.lat, place.lon), 15.0),
    );
  }

  Future<void> _loadStationsOverlay() async {
    final ctrl = _mapCtrl;
    if (!mounted || ctrl == null) return;
    final center = _origin ??
        const GeoPointModel(lat: AppConfig.defaultLat, lon: AppConfig.defaultLon);
    try {
      final stations = await ref.read(apiRepositoryProvider).searchStations(
            center: center,
            radiusKm: 5.0,
          );
      if (!mounted || _mapCtrl == null) return;
      for (final st in stations.take(40)) {
        if (!mounted || _mapCtrl == null) return;
        await ctrl.addCircle(
          CircleOptions(
            geometry: LatLng(st.latitude, st.longitude),
            circleRadius: 5.5,
            circleColor: st.stationType == 'ev' ? '#10B981' : '#F59E0B',
            circleStrokeWidth: 1.5,
            circleStrokeColor: '#FFFFFF',
          ),
        );
      }
      if (mounted) setState(() => _stationsShown = true);
    } catch (_) {}
  }

  Future<void> _planRoute() async {
    final vehicle = ref.read(selectedVehicleProvider);
    if (vehicle == null) {
      await context.push('/vehicles');
      return;
    }
    if (_destination == null) {
      await _openPlaceSearch();
      if (_destination == null) return;
    }

    setState(() {
      _loading = true;
      _error = null;
    });

    try {
      var origin = _origin;
      if (origin == null) {
        if (ref.read(locationConsentProvider)) {
          try {
            final loc = await ref.read(locationServiceProvider).getCurrentLocation();
            origin = GeoPointModel(lat: loc.lat, lon: loc.lon, label: 'Current Location');
            _origin = origin;
          } catch (_) {
            origin = const GeoPointModel(
              lat: AppConfig.defaultLat,
              lon: AppConfig.defaultLon,
              label: 'Shivajinagar, Pune (GPS fallback)',
            );
          }
        } else {
          origin = const GeoPointModel(
            lat: AppConfig.defaultLat,
            lon: AppConfig.defaultLon,
            label: 'Shivajinagar, Pune (Location off)',
          );
        }
      }

      final plan = await ref.read(apiRepositoryProvider).planRoutes(
            origin: origin,
            destination: _destination!,
            vehicle: vehicle,
            preference: 'energy_efficient',
          );
      ref.read(activePlanProvider.notifier).setPlan(plan);
      if (mounted) context.push('/routes');
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final vehicle = ref.watch(selectedVehicleProvider);
    final usableRange = vehicle != null ? computeEstimatedUsableKm(vehicle) : 0.0;

    return Scaffold(
      body: Stack(
        children: [
          // Full-bleed MapLibre street map isolated inside RepaintBoundary
          RepaintBoundary(
            child: MapLibreMap(
              styleString: AppConfig.mapStyleForBrightness(Theme.of(context).brightness),
              myLocationEnabled: ref.watch(locationConsentProvider),
              compassEnabled: false,
              initialCameraPosition: const CameraPosition(
                target: LatLng(AppConfig.defaultLat, AppConfig.defaultLon),
                zoom: AppConfig.defaultZoom,
              ),
              onMapCreated: (ctrl) => _mapCtrl = ctrl,
              onStyleLoadedCallback: () {
                final dest = _destination;
                if (dest != null) _drawDestinationMarker(dest);
                if (!_stationsShown) _loadStationsOverlay();
              },
            ),
          ),

          // Top floating search bar (opens full-screen Google Maps–style search)
          SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                mainAxisSize: MainAxisSize.min,
                children: [
                  StitchGlassSurface(
                    borderRadius: BorderRadius.circular(999),
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
                    child: InkWell(
                      borderRadius: BorderRadius.circular(999),
                      onTap: _openPlaceSearch,
                      child: Row(
                        children: [
                          Icon(Icons.search, color: tokens.electricTeal, size: 22),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Padding(
                              padding: const EdgeInsets.symmetric(vertical: 12),
                              child: Text(
                                _destination?.label ?? 'Search destination in Pune...',
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: TextStyle(
                                  fontSize: 14,
                                  color: _destination != null
                                      ? Theme.of(context).colorScheme.onSurface
                                      : tokens.onSurfaceVariant,
                                ),
                              ),
                            ),
                          ),
                          if (_destination != null)
                            IconButton(
                              icon: Icon(Icons.close, size: 18, color: tokens.onSurfaceVariant),
                              onPressed: () {
                                setState(() => _destination = null);
                                _mapCtrl?.clearCircles();
                              },
                            )
                          else
                            IconButton(
                              icon: Icon(Icons.history, size: 20, color: tokens.onSurfaceVariant),
                              tooltip: 'Trip History & Settings',
                              onPressed: () => context.push('/history'),
                            ),
                        ],
                      ),
                    ),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 8),
                    SpatialFloatingTag(
                      icon: Icons.warning_amber_rounded,
                      label: _error!,
                      iconColor: tokens.onErrorContainer,
                      backgroundColor: tokens.errorContainer,
                      borderColor: tokens.redCongestion,
                      textColor: tokens.onErrorContainer,
                    ),
                  ],
                ],
              ),
            ),
          ),

          // Right map controls + minimal bottom vehicle & Plan Route capsule
          Positioned(
            left: 16,
            right: 16,
            bottom: 20,
            child: SafeArea(
              top: false,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                mainAxisSize: MainAxisSize.min,
                children: [
                  _CircleMapControl(
                    icon: isDark ? Icons.light_mode_outlined : Icons.dark_mode_outlined,
                    tooltip: 'Switch Theme',
                    onTap: () => ref.read(themeModeProvider.notifier).toggle(),
                  ),
                  const SizedBox(height: 8),
                  _CircleMapControl(
                    icon: Icons.ev_station,
                    tooltip: 'Nearby Stations',
                    onTap: () => context.push('/stations'),
                  ),
                  const SizedBox(height: 8),
                  _CircleMapControl(
                    icon: Icons.explore,
                    tooltip: 'Reset North',
                    onTap: () {
                      final ctrl = _mapCtrl;
                      if (mounted && ctrl != null) ctrl.animateCamera(CameraUpdate.bearingTo(0));
                    },
                  ),
                  const SizedBox(height: 8),
                  _CircleMapControl(
                    icon: Icons.my_location,
                    iconColor: tokens.electricTeal,
                    tooltip: 'Recenter GPS',
                    onTap: _recenterGps,
                  ),
                  const SizedBox(height: 14),
                  StitchGlassSurface(
                    borderRadius: BorderRadius.circular(999),
                    padding: const EdgeInsets.fromLTRB(10, 8, 8, 8),
                    child: Row(
                      children: [
                        Expanded(
                          child: InkWell(
                            borderRadius: BorderRadius.circular(999),
                            onTap: () => context.push('/vehicles'),
                            child: Row(
                              children: [
                                if (vehicle != null)
                                  VehicleThumb(category: vehicle.category, size: 42, radius: 21)
                                else
                                  CircleAvatar(
                                    radius: 21,
                                    backgroundColor: tokens.surfaceContainerHigh,
                                    child: Icon(Icons.directions_car_outlined, color: tokens.electricTeal),
                                  ),
                                const SizedBox(width: 10),
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      Text(
                                        vehicle != null
                                            ? '${vehicle.displayName} · ${formatVehicleLevel(vehicle)}'
                                            : 'Select Vehicle',
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: Theme.of(context).textTheme.titleMedium?.copyWith(fontSize: 15),
                                      ),
                                      Text(
                                        vehicle != null
                                            ? 'Est. ${usableRange.round()} km range'
                                            : 'Tap to choose or add a vehicle',
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: Theme.of(context)
                                            .textTheme
                                            .bodySmall
                                            ?.copyWith(color: tokens.onSurfaceVariant),
                                      ),
                                    ],
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        FilledButton(
                          style: FilledButton.styleFrom(
                            shape: const StadiumBorder(),
                            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
                          ),
                          onPressed: _loading ? null : _planRoute,
                          child: _loading
                              ? const SizedBox(
                                  width: 18,
                                  height: 18,
                                  child: CircularProgressIndicator(strokeWidth: 2),
                                )
                              : const Text('Plan Route'),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _CircleMapControl extends StatelessWidget {
  final IconData icon;
  final Color? iconColor;
  final String tooltip;
  final VoidCallback onTap;

  const _CircleMapControl({
    required this.icon,
    this.iconColor,
    required this.tooltip,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    return Tooltip(
      message: tooltip,
      child: GestureDetector(
        onTap: onTap,
        child: StitchGlassSurface(
          borderRadius: BorderRadius.circular(999),
          padding: const EdgeInsets.all(10),
          child: Icon(icon, size: 20, color: iconColor ?? tokens.onSurfaceVariant),
        ),
      ),
    );
  }
}
