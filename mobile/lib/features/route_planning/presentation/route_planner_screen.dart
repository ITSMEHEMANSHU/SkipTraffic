import 'dart:async';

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
  final _searchCtrl = TextEditingController();
  Timer? _searchDebounce;
  int _searchRequestId = 0;
  bool _searching = false;
  MapLibreMapController? _mapCtrl;
  GeoPointModel? _origin;
  GeoPointModel? _destination;
  bool _loading = false;
  String? _error;
  List<GeoPointModel> _suggestions = [];

  static const _quickCategories = [
    ('electric_two_wheeler', 'EV Scooter', Icons.bolt),
    ('petrol_two_wheeler', 'Petrol Bike', Icons.two_wheeler),
    ('electric_car', 'EV Car', Icons.battery_charging_full),
    ('petrol_car', 'Petrol Car', Icons.directions_car),
  ];

  @override
  void dispose() {
    _searchDebounce?.cancel();
    _searchCtrl.dispose();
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
      await _mapCtrl?.animateCamera(
        CameraUpdate.newLatLngZoom(LatLng(loc.lat, loc.lon), 13.8),
      );
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    }
  }

  void _onSearchChanged(String value) {
    _searchDebounce?.cancel();
    final trimmed = value.trim();
    if (trimmed.length < 3) {
      _searchRequestId++;
      setState(() {
        _destination = null;
        _suggestions = [];
        _searching = false;
      });
      return;
    }
    setState(() => _destination = null);
    _searchDebounce = Timer(const Duration(milliseconds: 400), () {
      _searchPlaces(trimmed);
    });
  }

  Future<void> _searchPlaces(String query) async {
    _searchDebounce?.cancel();
    final trimmed = query.trim();
    if (trimmed.length < 3) {
      _searchRequestId++;
      setState(() {
        _suggestions = [];
        _searching = false;
      });
      return;
    }
    final requestId = ++_searchRequestId;
    setState(() => _searching = true);
    try {
      final results = await ref.read(apiRepositoryProvider).geocodeSearch(trimmed);
      if (mounted && requestId == _searchRequestId) {
        setState(() {
          _suggestions = results;
          _searching = false;
          _error = null;
        });
      }
    } catch (e) {
      if (mounted && requestId == _searchRequestId) {
        setState(() {
          _searching = false;
          _error = 'Search unavailable: $e';
        });
      }
    }
  }

  Future<void> _selectDestination(GeoPointModel place) async {
    _searchDebounce?.cancel();
    _searchRequestId++;
    setState(() {
      _destination = place;
      _searchCtrl.text = place.label ?? '${place.lat.toStringAsFixed(4)}, ${place.lon.toStringAsFixed(4)}';
      _suggestions = [];
      _searching = false;
      _error = null;
    });
    await _mapCtrl?.clearCircles();
    await _mapCtrl?.addCircle(
      CircleOptions(
        geometry: LatLng(place.lat, place.lon),
        circleRadius: 8.0,
        circleColor: '#0EA5E9',
        circleStrokeWidth: 2.5,
        circleStrokeColor: '#FFFFFF',
      ),
    );
    await _mapCtrl?.animateCamera(
      CameraUpdate.newLatLngZoom(LatLng(place.lat, place.lon), 13.2),
    );
  }

  Future<void> _planRoute() async {
    if (_destination == null) {
      if (_searchCtrl.text.trim().length >= 3) {
        await _searchPlaces(_searchCtrl.text);
        if (_suggestions.isNotEmpty) {
          await _selectDestination(_suggestions.first);
        }
      }
      if (_destination == null) {
        setState(() => _error = 'Search and choose a destination in Pune first.');
        return;
      }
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
            // Honest fallback to Pune center only when GPS permission/service is unavailable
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

      final vehicle = ref.read(selectedVehicleProvider);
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
    final vehicle = ref.watch(selectedVehicleProvider);
    final usableRange = computeEstimatedUsableKm(vehicle);

    return Scaffold(
      body: Stack(
        children: [
          // Full-bleed MapLibre street map (OpenFreeMap dark/light vector tiles)
          MapLibreMap(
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
              if (dest != null) {
                _mapCtrl?.addCircle(
                  CircleOptions(
                    geometry: LatLng(dest.lat, dest.lon),
                    circleRadius: 8.0,
                    circleColor: '#0EA5E9',
                    circleStrokeWidth: 2.5,
                    circleStrokeColor: '#FFFFFF',
                  ),
                );
              }
            },
          ),

          // Top floating translucent search bar + vehicle filter chips
          SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                mainAxisSize: MainAxisSize.min,
                children: [
                  StitchGlassSurface(
                    borderRadius: BorderRadius.circular(999),
                    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
                    child: Row(
                      children: [
                        Icon(Icons.search, color: tokens.electricTeal, size: 22),
                        const SizedBox(width: 10),
                        Expanded(
                          child: TextField(
                            controller: _searchCtrl,
                            decoration: InputDecoration(
                              hintText: 'Search destination in Pune...',
                              hintStyle: TextStyle(color: tokens.onSurfaceVariant, fontSize: 14),
                              border: InputBorder.none,
                              isDense: true,
                            ),
                            textInputAction: TextInputAction.search,
                            onChanged: _onSearchChanged,
                            onSubmitted: _searchPlaces,
                          ),
                        ),
                        if (_searching)
                          const Padding(
                            padding: EdgeInsets.only(right: 8),
                            child: SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            ),
                          ),
                        if (_searchCtrl.text.isNotEmpty)
                          IconButton(
                            icon: Icon(Icons.close, size: 18, color: tokens.onSurfaceVariant),
                            onPressed: () {
                              _searchDebounce?.cancel();
                              _searchRequestId++;
                              setState(() {
                                _searchCtrl.clear();
                                _destination = null;
                                _suggestions = [];
                                _searching = false;
                              });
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
                  const SizedBox(height: 10),
                  SizedBox(
                    height: 36,
                    child: ListView.separated(
                      scrollDirection: Axis.horizontal,
                      itemCount: _quickCategories.length,
                      separatorBuilder: (_, _) => const SizedBox(width: 8),
                      itemBuilder: (context, idx) {
                        final (cat, label, icon) = _quickCategories[idx];
                        final selected = vehicle.category == cat;
                        return GestureDetector(
                          onTap: () => ref.read(selectedVehicleProvider.notifier).selectPresetCategory(cat),
                          child: StitchGlassSurface(
                            borderRadius: BorderRadius.circular(999),
                            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                            backgroundColor: selected
                                ? tokens.secondaryContainer.withValues(alpha: 0.92)
                                : tokens.surfaceContainerLow.withValues(alpha: 0.88),
                            borderColor: selected ? tokens.electricTeal : tokens.outlineVariant,
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Icon(
                                  icon,
                                  size: 14,
                                  color: selected ? tokens.onSecondaryContainer : tokens.onSurfaceVariant,
                                ),
                                const SizedBox(width: 5),
                                Text(
                                  label,
                                  style: Theme.of(context).textTheme.labelSmall?.copyWith(
                                        color: selected
                                            ? tokens.onSecondaryContainer
                                            : Theme.of(context).colorScheme.onSurface,
                                      ),
                                ),
                              ],
                            ),
                          ),
                        );
                      },
                    ),
                  ),
                  if (_suggestions.isNotEmpty) ...[
                    const SizedBox(height: 8),
                    StitchGlassSurface(
                      borderRadius: BorderRadius.circular(18),
                      padding: const EdgeInsets.symmetric(vertical: 4),
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(maxHeight: 220),
                        child: ListView.separated(
                          shrinkWrap: true,
                          itemCount: _suggestions.length,
                          separatorBuilder: (_, _) => Divider(height: 1, color: tokens.outlineVariant),
                          itemBuilder: (context, idx) {
                            final place = _suggestions[idx];
                            return ListTile(
                              dense: true,
                              leading: Icon(Icons.place_outlined, color: tokens.electricTeal, size: 20),
                              title: Text(
                                place.label ?? '${place.lat}, ${place.lon}',
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                              ),
                              onTap: () => _selectDestination(place),
                            );
                          },
                        ),
                      ),
                    ),
                  ],
                  if (_error != null) ...[
                    const SizedBox(height: 8),
                    SpatialFloatingTag(
                      icon: Icons.warning_amber_rounded,
                      label: _error!,
                      iconColor: tokens.onErrorContainer,
                      backgroundColor: tokens.errorContainer.withValues(alpha: 0.94),
                      borderColor: tokens.redCongestion,
                      textColor: tokens.onErrorContainer,
                    ),
                  ],
                ],
              ),
            ),
          ),

          // Bottom-right map controls + minimal bottom vehicle & Plan Route capsule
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
                    icon: Icons.ev_station,
                    tooltip: 'Nearby Stations',
                    onTap: () => context.push('/stations'),
                  ),
                  const SizedBox(height: 8),
                  _CircleMapControl(
                    icon: Icons.explore,
                    tooltip: 'Reset North',
                    onTap: () => _mapCtrl?.animateCamera(CameraUpdate.bearingTo(0)),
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
                                VehicleThumb(category: vehicle.category, size: 42, radius: 21),
                                const SizedBox(width: 10),
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      Text(
                                        '${vehicle.displayName} · ${vehicle.levelPct.round()}%',
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: Theme.of(context).textTheme.titleMedium?.copyWith(fontSize: 15),
                                      ),
                                      Text(
                                        'Est. ${usableRange.round()} km range',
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
