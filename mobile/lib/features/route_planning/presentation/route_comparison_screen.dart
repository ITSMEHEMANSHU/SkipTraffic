import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:maplibre_gl/maplibre_gl.dart';

import '../../../config/app_config.dart';
import '../../../config/theme.dart';
import '../../../core/providers/app_providers.dart';
import '../../../core/utils/polyline6.dart';
import '../../../core/widgets/stitch_widgets.dart';
import '../../../data/models/models.dart';

class RouteComparisonScreen extends ConsumerStatefulWidget {
  const RouteComparisonScreen({super.key});

  @override
  ConsumerState<RouteComparisonScreen> createState() => _RouteComparisonScreenState();
}

class _RouteComparisonScreenState extends ConsumerState<RouteComparisonScreen> {
  MapLibreMapController? _mapCtrl;
  String _selectedTab = 'Feasible';
  int? _selectedCandidateIdx;
  bool _replanning = false;
  bool _startingNav = false;
  String? _error;

  static const _tabs = [
    ('Fastest', 'fastest'),
    ('Shortest', 'shortest'),
    ('Energy-Efficient', 'energy_efficient'),
    ('Feasible', 'energy_efficient'),
  ];

  RouteCandidateModel _activeCandidate(RoutePlanResultModel plan) {
    final targetIdx = _selectedCandidateIdx ?? plan.selectedRouteIndex;
    return plan.candidates.firstWhere(
      (c) => c.routeIndex == targetIdx,
      orElse: () => plan.candidates.first,
    );
  }

  @override
  void dispose() {
    _mapCtrl = null;
    super.dispose();
  }

  Future<void> _drawPlanOnMap(RoutePlanResultModel plan) async {
    final ctrl = _mapCtrl;
    if (!mounted || ctrl == null || plan.candidates.isEmpty) return;
    await ctrl.clearLines();
    if (!mounted || _mapCtrl == null) return;
    await ctrl.clearCircles();
    if (!mounted || _mapCtrl == null) return;

    final selected = _activeCandidate(plan);
    // Draw non-selected alternatives first (amber)
    for (final c in plan.candidates) {
      if (c.routeIndex == selected.routeIndex) continue;
      final pts = decodePolyline6(c.encodedPolyline).map((p) => LatLng(p.lat, p.lon)).toList();
      if (pts.isNotEmpty) {
        await ctrl.addLine(
          LineOptions(
            geometry: pts,
            lineColor: '#F59E0B',
            lineWidth: 4.5,
            lineOpacity: 0.78,
          ),
        );
      }
    }

    // Draw selected route on top in glowing cyan/teal
    final selPts = decodePolyline6(selected.encodedPolyline).map((p) => LatLng(p.lat, p.lon)).toList();
    if (selPts.isNotEmpty) {
      await ctrl.addLine(
        LineOptions(
          geometry: selPts,
          lineColor: '#0EA5E9',
          lineWidth: 6.5,
          lineOpacity: 0.95,
        ),
      );
      await ctrl.addCircle(
        CircleOptions(
          geometry: selPts.first,
          circleRadius: 7.0,
          circleColor: '#0EA5E9',
          circleStrokeWidth: 2.5,
          circleStrokeColor: '#000000',
        ),
      );
      await ctrl.addCircle(
        CircleOptions(
          geometry: selPts.last,
          circleRadius: 7.0,
          circleColor: '#FFFFFF',
          circleStrokeWidth: 2.5,
          circleStrokeColor: '#000000',
        ),
      );
      await ctrl.animateCamera(
        CameraUpdate.newLatLngZoom(selPts[selPts.length ~/ 2], 12.2),
      );
    }

    for (final stop in selected.stops) {
      if (!mounted || _mapCtrl == null) return;
      await ctrl.addCircle(
        CircleOptions(
          geometry: LatLng(stop.station.latitude, stop.station.longitude),
          circleRadius: 8.5,
          circleColor: '#10B981',
          circleStrokeWidth: 2.5,
          circleStrokeColor: '#000000',
        ),
      );
    }
  }

  Future<void> _onTabTap(String label, String backendPreference, RoutePlanResultModel plan) async {
    setState(() {
      _selectedTab = label;
      _replanning = true;
      _error = null;
    });
    try {
      final vehicle = ref.read(selectedVehicleProvider);
      if (vehicle == null) {
        if (mounted) context.push('/vehicles');
        return;
      }
      final updated = await ref.read(apiRepositoryProvider).planRoutes(
            origin: plan.origin,
            destination: plan.destination,
            vehicle: vehicle,
            preference: backendPreference,
          );
      ref.read(activePlanProvider.notifier).setPlan(updated);
      setState(() => _selectedCandidateIdx = updated.selectedRouteIndex);
      await _drawPlanOnMap(updated);
    } catch (e) {
      if (mounted) setState(() => _error = 'Failed to update route: $e');
    } finally {
      if (mounted) setState(() => _replanning = false);
    }
  }

  Future<void> _acceptAndNavigate(RoutePlanResultModel plan, RouteCandidateModel candidate) async {
    setState(() {
      _startingNav = true;
      _error = null;
    });
    try {
      final vehicle = ref.read(selectedVehicleProvider);
      if (vehicle == null) {
        if (mounted) context.push('/vehicles');
        return;
      }
      final trip = await ref.read(apiRepositoryProvider).startTrip(
            origin: plan.origin,
            destination: plan.destination,
            route: candidate,
            vehicle: vehicle,
          );
      ref.read(activeTripProvider.notifier).setTrip(trip);
      await ref.read(localDatabaseProvider).upsertTripSummary(trip);
      if (mounted) context.push('/navigate');
    } catch (e) {
      if (mounted) setState(() => _error = 'Could not start navigation: $e');
    } finally {
      if (mounted) setState(() => _startingNav = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    final plan = ref.watch(activePlanProvider);
    final vehicle = ref.watch(selectedVehicleProvider);

    if (plan == null || plan.candidates.isEmpty || vehicle == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('Select Route')),
        body: Center(
          child: FilledButton(
            onPressed: () => context.go('/plan'),
            child: const Text('Choose Vehicle & Destination'),
          ),
        ),
      );
    }

    final selected = _activeCandidate(plan);
    final mins = (selected.trafficAdjustedDurationS / 60).round();
    final remPct = vehicle.capacity > 0
        ? ((selected.remainingEnergy / vehicle.capacity) * 100.0).clamp(-100.0, 100.0)
        : 0.0;

    final riskyAlt = plan.candidates.where((c) => c.feasibilityStatus == 'infeasible').firstOrNull;
    final firstStop = selected.stops.firstOrNull;

    final statusLabel = selected.feasibilityStatus == 'infeasible'
        ? 'Insufficient range (${selected.remainingEnergy.toStringAsFixed(1)} ${selected.energyUnit})'
        : (vehicle.powertrain == 'electric'
            ? '${remPct.round()}% at destination'
            : '${selected.remainingEnergy.toStringAsFixed(1)} L at destination');

    return Scaffold(
      body: Stack(
        children: [
          RepaintBoundary(
            child: MapLibreMap(
              styleString: AppConfig.mapStyleForBrightness(Theme.of(context).brightness),
              compassEnabled: false,
              initialCameraPosition: CameraPosition(
                target: LatLng(plan.origin.lat, plan.origin.lon),
                zoom: 13.5,
              ),
              onMapCreated: (ctrl) => _mapCtrl = ctrl,
              onStyleLoadedCallback: () => _drawPlanOnMap(plan),
            ),
          ),

          // Top floating translucent header + preference tabs
          SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 10, 16, 0),
              child: StitchGlassSurface(
                borderRadius: BorderRadius.circular(20),
                padding: const EdgeInsets.fromLTRB(8, 8, 8, 0),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Row(
                      children: [
                        IconButton(
                          icon: const Icon(Icons.arrow_back),
                          onPressed: () => context.pop(),
                        ),
                        Text('Select Route', style: Theme.of(context).textTheme.headlineMedium),
                        const Spacer(),
                        if (_replanning)
                          const Padding(
                            padding: EdgeInsets.only(right: 12),
                            child: SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            ),
                          ),
                      ],
                    ),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: _tabs.map((tab) {
                        final (label, pref) = tab;
                        final active = _selectedTab == label;
                        return InkWell(
                          onTap: () => _onTabTap(label, pref, plan),
                          child: Container(
                            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 8),
                            decoration: BoxDecoration(
                              border: Border(
                                bottom: BorderSide(
                                  color: active ? tokens.electricTeal : Colors.transparent,
                                  width: 2.2,
                                ),
                              ),
                            ),
                            child: Text(
                              label,
                              style: Theme.of(context).textTheme.labelSmall?.copyWith(
                                    color: active
                                        ? Theme.of(context).colorScheme.primary
                                        : tokens.onSurfaceVariant,
                                  ),
                            ),
                          ),
                        );
                      }).toList(),
                    ),
                  ],
                ),
              ),
            ),
          ),

          // Route-anchored spatial pills (populated from real plan data)
          Positioned(
            left: 16,
            right: 16,
            top: 170,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (riskyAlt != null)
                  SpatialFloatingTag(
                    icon: Icons.warning_amber_rounded,
                    label:
                        'Low energy risk on ${riskyAlt.label}: ${riskyAlt.remainingEnergy.toStringAsFixed(1)} ${riskyAlt.energyUnit}',
                    iconColor: tokens.onWarningContainer,
                    backgroundColor: tokens.warningContainer.withValues(alpha: 0.94),
                    borderColor: tokens.amberWarning,
                    textColor: tokens.onWarningContainer,
                  ),
                if (firstStop != null) ...[
                  const SizedBox(height: 10),
                  Align(
                    alignment: Alignment.centerRight,
                    child: SpatialFloatingTag(
                      icon: Icons.battery_charging_full,
                      label:
                          '${firstStop.station.name} (+${(firstStop.detourDurationS / 60).round()}m detour)',
                      iconColor: tokens.greenFeasible,
                      borderColor: tokens.electricTeal,
                    ),
                  ),
                ],
                if (plan.trafficStatus == 'unavailable') ...[
                  const SizedBox(height: 10),
                  SpatialFloatingTag(
                    icon: Icons.info_outline,
                    label: 'Baseline speeds (Live traffic unavailable)',
                    iconColor: tokens.onSurfaceVariant,
                    borderColor: tokens.outlineVariant,
                  ),
                ],
              ],
            ),
          ),

          // Bottom floating compare sheet
          Positioned(
            left: 16,
            right: 16,
            bottom: 20,
            child: SafeArea(
              top: false,
              child: StitchGlassSurface(
                borderRadius: BorderRadius.circular(24),
                padding: const EdgeInsets.all(16),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (plan.candidates.length > 1) ...[
                      SizedBox(
                        height: 32,
                        child: ListView.separated(
                          scrollDirection: Axis.horizontal,
                          itemCount: plan.candidates.length,
                          separatorBuilder: (_, _) => const SizedBox(width: 8),
                          itemBuilder: (context, idx) {
                            final c = plan.candidates[idx];
                            final isSel = c.routeIndex == selected.routeIndex;
                            return ChoiceChip(
                              label: Text('${c.label} · ${c.distanceKm.toStringAsFixed(1)} km'),
                              selected: isSel,
                              onSelected: (_) {
                                setState(() => _selectedCandidateIdx = c.routeIndex);
                                _drawPlanOnMap(plan);
                              },
                            );
                          },
                        ),
                      ),
                      const SizedBox(height: 10),
                    ],
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                '${selected.stops.isNotEmpty ? "Smart Route" : selected.label} · '
                                '${selected.distanceKm.toStringAsFixed(1)} km · $mins min',
                                style: Theme.of(context).textTheme.titleMedium,
                              ),
                              const SizedBox(height: 6),
                              FeasibilityPill(
                                text: statusLabel,
                                status: selected.feasibilityStatus,
                              ),
                            ],
                          ),
                        ),
                        Icon(
                          vehicle.powertrain == 'electric'
                              ? Icons.bolt
                              : Icons.local_gas_station,
                          color: tokens.electricTeal,
                          size: 28,
                        ),
                      ],
                    ),
                    if (_error != null) ...[
                      const SizedBox(height: 8),
                      Text(_error!, style: TextStyle(color: tokens.redCongestion, fontSize: 12)),
                    ],
                    const SizedBox(height: 14),
                    SizedBox(
                      height: 48,
                      child: FilledButton(
                        style: FilledButton.styleFrom(shape: const StadiumBorder()),
                        onPressed: _startingNav ? null : () => _acceptAndNavigate(plan, selected),
                        child: Text(
                          _startingNav ? 'Starting...' : 'Accept Route & Navigate',
                        ),
                      ),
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
