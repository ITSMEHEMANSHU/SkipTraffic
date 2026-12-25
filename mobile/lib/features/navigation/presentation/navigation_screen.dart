import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';
import 'package:go_router/go_router.dart';
import 'package:maplibre_gl/maplibre_gl.dart';

import '../../../config/app_config.dart';
import '../../../config/theme.dart';
import '../../../core/providers/app_providers.dart';
import '../../../core/utils/polyline6.dart';
import '../../../core/widgets/stitch_widgets.dart';
import '../../../data/models/models.dart';

class NavigationScreen extends ConsumerStatefulWidget {
  const NavigationScreen({super.key});

  @override
  ConsumerState<NavigationScreen> createState() => _NavigationScreenState();
}

class _NavigationScreenState extends ConsumerState<NavigationScreen> {
  StreamSubscription<Position>? _sub;
  MapLibreMapController? _mapCtrl;
  Symbol? _vehicleSymbol;
  bool _puckReady = false;
  double? _distanceRemainingKm;
  double? _etaSeconds;
  double? _energyRemaining;
  String? _nextInstruction;
  String? _nextStopName;
  bool _shouldReroute = false;
  bool _muted = false;
  String _trafficStatus = 'unavailable';
  String? _statusMessage;

  @override
  void initState() {
    super.initState();
    _startGpsUpdates();
  }

  Future<void> _registerVehiclePuck(String category) async {
    final ctrl = _mapCtrl;
    if (!mounted || ctrl == null) return;
    try {
      final data = await rootBundle.load(vehicleAssetPath(category));
      if (!mounted || _mapCtrl == null) return;
      await ctrl.addImage('vehicle_puck', data.buffer.asUint8List());
      _puckReady = true;
    } catch (_) {
      _puckReady = false;
    }
  }

  Future<void> _updateVehiclePuck(double lat, double lon, double heading) async {
    final ctrl = _mapCtrl;
    if (!mounted || ctrl == null || !_puckReady) return;
    final pos = LatLng(lat, lon);
    final rot = heading >= 0 ? heading : 0.0;
    if (_vehicleSymbol == null) {
      _vehicleSymbol = await ctrl.addSymbol(
        SymbolOptions(
          geometry: pos,
          iconImage: 'vehicle_puck',
          iconSize: 0.12,
          iconRotate: rot,
        ),
      );
    } else {
      await ctrl.updateSymbol(
        _vehicleSymbol!,
        SymbolOptions(geometry: pos, iconRotate: rot),
      );
    }
  }

  Future<void> _drawActiveRoute(String polyline) async {
    final ctrl = _mapCtrl;
    if (!mounted || ctrl == null || polyline.isEmpty) return;
    await ctrl.clearLines();
    if (!mounted || _mapCtrl == null) return;
    await ctrl.clearCircles();
    final pts = decodePolyline6(polyline).map((p) => LatLng(p.lat, p.lon)).toList();
    if (pts.isEmpty || !mounted || _mapCtrl == null) return;
    await ctrl.addLine(
      LineOptions(
        geometry: pts,
        lineColor: '#0EA5E9',
        lineWidth: 7.0,
        lineOpacity: 0.95,
      ),
    );
    if (!mounted || _mapCtrl == null) return;
    await _updateVehiclePuck(pts.first.latitude, pts.first.longitude, 0.0);
    if (!mounted || _mapCtrl == null) return;
    await ctrl.animateCamera(
      CameraUpdate.newCameraPosition(
        CameraPosition(target: pts.first, zoom: 16.5, tilt: 48.0),
      ),
    );
  }

  void _startGpsUpdates() {
    final trip = ref.read(activeTripProvider);
    if (trip == null) return;

    _distanceRemainingKm = trip.estimatedDistanceKm;
    _etaSeconds = trip.estimatedDurationS;
    _energyRemaining = trip.currentEnergyLevel;
    _nextInstruction = 'Follow route toward ${trip.destination.label ?? "destination"}';

    _sub = ref.read(locationServiceProvider).positionStream().listen(
      (pos) async {
        final ctrl = _mapCtrl;
        if (mounted && ctrl != null) {
          await _updateVehiclePuck(pos.latitude, pos.longitude, pos.heading);
          if (!mounted || _mapCtrl == null) return;
          await ctrl.animateCamera(
            CameraUpdate.newCameraPosition(
              CameraPosition(
                target: LatLng(pos.latitude, pos.longitude),
                zoom: 16.5,
                tilt: 48.0,
                bearing: pos.heading >= 0 ? pos.heading : 0.0,
              ),
            ),
          );
        }
        try {
          final resp = await ref.read(apiRepositoryProvider).sendLocationUpdate(
                tripId: trip.tripId,
                location: GeoPointModel(lat: pos.latitude, lon: pos.longitude),
                speedKmh: pos.speed >= 0 ? pos.speed * 3.6 : null,
              );
          if (!mounted) return;
          final nextStop = resp['next_stop'] as Map<String, dynamic>?;
          setState(() {
            _distanceRemainingKm = (resp['distance_remaining_km'] as num?)?.toDouble();
            _etaSeconds = (resp['eta_seconds'] as num?)?.toDouble();
            _energyRemaining = (resp['estimated_energy_remaining'] as num?)?.toDouble();
            _nextInstruction = resp['next_instruction'] as String?;
            _shouldReroute = resp['should_reroute'] == true;
            _trafficStatus = (resp['traffic_status'] ?? 'unavailable').toString();
            _nextStopName = nextStop?['station']?['name'] as String?;
          });
        } catch (e) {
          if (mounted) setState(() => _statusMessage = 'Telemetry sync delayed: $e');
        }
      },
      onError: (err) {
        if (mounted) setState(() => _statusMessage = 'GPS stream unavailable: $err');
      },
    );
  }

  Future<void> _triggerReroute() async {
    final trip = ref.read(activeTripProvider);
    if (trip == null) return;
    try {
      final loc = await ref.read(locationServiceProvider).getCurrentLocation();
      final res = await ref.read(apiRepositoryProvider).rerouteTrip(
            tripId: trip.tripId,
            location: GeoPointModel(lat: loc.lat, lon: loc.lon),
            reason: 'deviation',
          );
      final newPoly = (res['encoded_polyline'] ?? '').toString();
      if (newPoly.isNotEmpty) await _drawActiveRoute(newPoly);
      if (mounted) {
        setState(() {
          _shouldReroute = false;
          _distanceRemainingKm = (res['distance_km'] as num?)?.toDouble() ?? _distanceRemainingKm;
          _etaSeconds = (res['duration_s'] as num?)?.toDouble() ?? _etaSeconds;
          _statusMessage = 'Route & stops recalculated.';
        });
      }
    } catch (e) {
      if (mounted) setState(() => _statusMessage = 'Reroute failed: $e');
    }
  }

  Future<void> _endTrip() async {
    final trip = ref.read(activeTripProvider);
    if (trip == null) return;
    try {
      final finished = await ref.read(apiRepositoryProvider).endTrip(
            tripId: trip.tripId,
            endingEnergyLevel: _energyRemaining,
          );
      await ref.read(localDatabaseProvider).upsertTripSummary(finished);
      ref.read(activeTripProvider.notifier).setTrip(null);
      if (mounted) context.go('/history');
    } catch (e) {
      if (mounted) setState(() => _statusMessage = 'Could not end trip: $e');
    }
  }

  @override
  void dispose() {
    _mapCtrl = null;
    _sub?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    final trip = ref.watch(activeTripProvider);
    final vehicle = ref.watch(selectedVehicleProvider);

    if (trip == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('Navigation')),
        body: Center(
          child: FilledButton(
            onPressed: () => context.go('/plan'),
            child: const Text('Plan a Trip'),
          ),
        ),
      );
    }

    final etaMins = ((_etaSeconds ?? 0) / 60).round();
    final arrivalTime = DateTime.now().add(Duration(minutes: etaMins));
    final hour12 = arrivalTime.hour % 12 == 0 ? 12 : arrivalTime.hour % 12;
    final minPad = arrivalTime.minute.toString().padLeft(2, '0');
    final ampm = arrivalTime.hour >= 12 ? 'PM' : 'AM';
    final etaClock = '$hour12:$minPad $ampm';

    final remEnergy = _energyRemaining ?? trip.currentEnergyLevel;
    final cap = vehicle?.capacity ?? 0.0;
    final remPct = cap > 0 ? ((remEnergy / cap) * 100.0).round() : 0;
    final reserveThreshold = vehicle?.reserveThresholdPct ?? 15.0;
    final reserveOk = remPct >= reserveThreshold;
    final isEv = (vehicle?.powertrain ?? (trip.energyUnit == 'kWh' ? 'electric' : 'petrol')) == 'electric';

    return Scaffold(
      body: Stack(
        children: [
          RepaintBoundary(
            child: MapLibreMap(
              styleString: AppConfig.mapStyleForBrightness(Theme.of(context).brightness),
              myLocationEnabled: !_puckReady && ref.watch(locationConsentProvider),
              compassEnabled: false,
              initialCameraPosition: CameraPosition(
                target: LatLng(trip.origin.lat, trip.origin.lon),
                zoom: 16.2,
                tilt: 48.0,
              ),
              onMapCreated: (ctrl) => _mapCtrl = ctrl,
              onStyleLoadedCallback: () async {
                await _registerVehiclePuck(vehicle?.category ?? 'electric_two_wheeler');
                await _drawActiveRoute(trip.encodedPolyline);
              },
            ),
          ),

          // Top slim floating maneuver banner
          SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                mainAxisSize: MainAxisSize.min,
                children: [
                  StitchGlassSurface(
                    borderRadius: BorderRadius.circular(999),
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                    child: Row(
                      children: [
                        Container(
                          width: 36,
                          height: 36,
                          decoration: BoxDecoration(
                            color: tokens.electricTeal,
                            shape: BoxShape.circle,
                          ),
                          child: const Icon(Icons.turn_right, color: Colors.black, size: 22),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Text(
                            _nextInstruction ?? 'Continue toward destination',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: Theme.of(context).textTheme.titleMedium,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 12),
                  if (_nextStopName != null)
                    Align(
                      alignment: Alignment.centerRight,
                      child: SpatialFloatingTag(
                        icon: Icons.battery_charging_full,
                        label: 'Stop: $_nextStopName',
                        backgroundColor: tokens.secondaryContainer.withValues(alpha: 0.94),
                        textColor: tokens.onSecondaryContainer,
                      ),
                    ),
                  if (_shouldReroute) ...[
                    const SizedBox(height: 8),
                    Align(
                      alignment: Alignment.centerLeft,
                      child: SpatialFloatingTag(
                        icon: Icons.warning_amber_rounded,
                        label: 'Off-route detected · Tap to Reroute',
                        iconColor: tokens.onErrorContainer,
                        backgroundColor: tokens.errorContainer.withValues(alpha: 0.94),
                        borderColor: tokens.redCongestion,
                        textColor: tokens.onErrorContainer,
                        onTap: _triggerReroute,
                      ),
                    ),
                  ] else if (_trafficStatus == 'unavailable' && _statusMessage != null) ...[
                    const SizedBox(height: 8),
                    SpatialFloatingTag(
                      icon: Icons.info_outline,
                      label: _statusMessage!,
                      iconColor: tokens.onSurfaceVariant,
                      borderColor: tokens.outlineVariant,
                    ),
                  ],
                ],
              ),
            ),
          ),

          // Bottom floating capsule HUD
          Positioned(
            left: 16,
            right: 16,
            bottom: 20,
            child: SafeArea(
              top: false,
              child: StitchGlassSurface(
                borderRadius: BorderRadius.circular(999),
                padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(
                            '$etaMins min · ${(_distanceRemainingKm ?? 0).toStringAsFixed(1)} km · $etaClock',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: Theme.of(context).textTheme.titleMedium,
                          ),
                          const SizedBox(height: 2),
                          Row(
                            children: [
                              Icon(
                                isEv ? Icons.battery_charging_full : Icons.local_gas_station,
                                size: 15,
                                color: reserveOk ? tokens.greenFeasible : tokens.amberWarning,
                              ),
                              const SizedBox(width: 4),
                              Text(
                                isEv
                                    ? '$remPct% (${reserveOk ? "Reserve OK" : "Low Reserve"})'
                                    : '${remEnergy.toStringAsFixed(1)} L (${reserveOk ? "Reserve OK" : "Low Reserve"})',
                                style: Theme.of(context).textTheme.labelSmall?.copyWith(
                                      color: reserveOk
                                          ? tokens.onSuccessContainer
                                          : tokens.onWarningContainer,
                                    ),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                    IconButton(
                      style: IconButton.styleFrom(
                        backgroundColor: tokens.surfaceContainer,
                      ),
                      icon: Icon(_muted ? Icons.volume_off : Icons.volume_up, size: 18),
                      onPressed: () => setState(() => _muted = !_muted),
                    ),
                    const SizedBox(width: 6),
                    FilledButton(
                      style: FilledButton.styleFrom(
                        backgroundColor: tokens.errorContainer,
                        foregroundColor: tokens.onErrorContainer,
                        shape: const StadiumBorder(),
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                      ),
                      onPressed: _endTrip,
                      child: const Text('End'),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
