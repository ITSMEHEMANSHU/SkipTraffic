import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../config/app_config.dart';
import '../../../config/theme.dart';
import '../../../core/providers/app_providers.dart';
import '../../../core/widgets/stitch_widgets.dart';
import '../../../data/models/models.dart';

class StationsScreen extends ConsumerStatefulWidget {
  const StationsScreen({super.key});

  @override
  ConsumerState<StationsScreen> createState() => _StationsScreenState();
}

class _StationsScreenState extends ConsumerState<StationsScreen> {
  String _stationType = 'all';
  bool _loading = false;
  String? _error;
  List<StationModel> _stations = [];

  Future<void> _searchNearby() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      GeoPointModel center;
      try {
        final loc = await ref.read(locationServiceProvider).getCurrentLocation();
        center = GeoPointModel(lat: loc.lat, lon: loc.lon, label: 'Current Location');
      } catch (_) {
        center = const GeoPointModel(
          lat: AppConfig.defaultLat,
          lon: AppConfig.defaultLon,
          label: 'Pune Center',
        );
      }
      final results = await ref.read(apiRepositoryProvider).searchStations(
            center: center,
            radiusKm: 5.0,
            stationType: _stationType,
          );
      if (mounted) setState(() => _stations = results);
    } catch (e) {
      if (mounted) setState(() => _error = 'Station discovery failed: $e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(
          icon: const Icon(Icons.arrow_back),
          onPressed: () => context.canPop() ? context.pop() : context.go('/plan'),
        ),
        title: const Text('Fuel & EV Stations'),
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(1),
          child: Divider(height: 1, color: tokens.outlineVariant),
        ),
      ),
      body: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          children: [
            Row(
              children: [
                Expanded(
                  child: SegmentedButton<String>(
                    segments: const [
                      ButtonSegment(value: 'all', label: Text('All')),
                      ButtonSegment(value: 'petrol', label: Text('Petrol')),
                      ButtonSegment(value: 'ev', label: Text('EV')),
                    ],
                    selected: {_stationType},
                    onSelectionChanged: (sel) => setState(() => _stationType = sel.first),
                  ),
                ),
                const SizedBox(width: 8),
                FilledButton(onPressed: _loading ? null : _searchNearby, child: const Text('Search')),
              ],
            ),
            const SizedBox(height: 12),
            if (_error != null)
              Text(_error!, style: TextStyle(color: tokens.redCongestion)),
            if (_loading)
              const Padding(
                padding: EdgeInsets.all(24),
                child: CircularProgressIndicator(),
              )
            else if (_stations.isEmpty)
              Expanded(
                child: Center(
                  child: Text(
                    'Tap Search to query OSM/Overpass stations around Pune.',
                    style: TextStyle(color: tokens.onSurfaceVariant),
                  ),
                ),
              )
            else
              Expanded(
                child: ListView.builder(
                  itemCount: _stations.length,
                  itemBuilder: (context, idx) {
                    final st = _stations[idx];
                    return Container(
                      margin: const EdgeInsets.only(bottom: 10),
                      padding: const EdgeInsets.all(14),
                      decoration: BoxDecoration(
                        color: tokens.surfaceContainerLow,
                        borderRadius: BorderRadius.circular(16),
                        border: Border.all(color: tokens.outlineVariant),
                      ),
                      child: Row(
                        children: [
                          Icon(
                            st.stationType == 'ev' ? Icons.ev_station : Icons.local_gas_station,
                            color: st.stationType == 'ev' ? tokens.greenFeasible : tokens.amberWarning,
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(st.name, style: Theme.of(context).textTheme.titleMedium),
                                const SizedBox(height: 4),
                                Text(
                                  '${st.distanceKm?.toStringAsFixed(1) ?? "?"} km · ${st.verificationStatus} · ${st.availabilityStatus}',
                                  style: Theme.of(context)
                                      .textTheme
                                      .bodySmall
                                      ?.copyWith(color: tokens.onSurfaceVariant),
                                ),
                                const SizedBox(height: 4),
                                FeasibilityPill(
                                  text: st.availabilityDisclaimer,
                                  status: 'warning',
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    );
                  },
                ),
              ),
          ],
        ),
      ),
    );
  }
}
