import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../config/theme.dart';
import '../../../core/providers/app_providers.dart';
import '../../../core/widgets/stitch_widgets.dart';

class TripHistoryScreen extends ConsumerStatefulWidget {
  const TripHistoryScreen({super.key});

  @override
  ConsumerState<TripHistoryScreen> createState() => _TripHistoryScreenState();
}

class _TripHistoryScreenState extends ConsumerState<TripHistoryScreen> {
  bool _loading = true;
  String? _notice;
  List<Map<String, dynamic>> _items = [];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _notice = null;
    });
    try {
      final remote = await ref.read(apiRepositoryProvider).getTripHistory();
      if (remote.isNotEmpty) {
        _items = remote
            .map((t) => {
                  'origin_label': t.origin.label ?? 'Origin',
                  'destination_label': t.destination.label ?? 'Destination',
                  'distance_km': t.estimatedDistanceKm,
                  'estimated_energy': t.estimatedEnergyConsumed,
                  'actual_energy': t.actualEnergyConsumed,
                  'energy_unit': t.energyUnit,
                  'status': t.status,
                })
            .toList();
      } else {
        _items = await ref.read(localDatabaseProvider).getCachedTrips();
        if (_items.isNotEmpty) {
          _notice = 'Showing offline cached trips from local SQLite store.';
        }
      }
    } catch (_) {
      _items = await ref.read(localDatabaseProvider).getCachedTrips();
      if (_items.isNotEmpty) {
        _notice = 'Remote history unavailable; showing local SQLite cache.';
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    final isDark = ref.watch(themeModeProvider) == ThemeMode.dark;
    final mlEnabled = ref.watch(mlCalibrationEnabledProvider);
    final locConsent = ref.watch(locationConsentProvider);
    final vehicle = ref.watch(selectedVehicleProvider);

    return Scaffold(
      appBar: AppBar(
        leading: IconButton(
          icon: const Icon(Icons.arrow_back),
          onPressed: () => context.canPop() ? context.pop() : context.go('/plan'),
        ),
        title: const Text('Trip History & Savings'),
        actions: [
          IconButton(
            icon: const Icon(Icons.settings_outlined),
            tooltip: 'Account & Diagnostics',
            onPressed: () => context.push('/auth'),
          ),
        ],
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(1),
          child: Divider(height: 1, color: tokens.outlineVariant),
        ),
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text('Completed Journeys', style: Theme.of(context).textTheme.titleMedium),
              IconButton(
                icon: const Icon(Icons.refresh, size: 20),
                onPressed: _load,
              ),
            ],
          ),
          if (_notice != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(
                _notice!,
                style: Theme.of(context).textTheme.bodySmall?.copyWith(color: tokens.onSurfaceVariant),
              ),
            ),
          if (_loading)
            const Padding(
              padding: EdgeInsets.all(24),
              child: Center(child: CircularProgressIndicator()),
            )
          else if (_items.isEmpty)
            Container(
              padding: const EdgeInsets.all(20),
              decoration: BoxDecoration(
                color: tokens.surfaceContainerLow,
                borderRadius: BorderRadius.circular(18),
                border: Border.all(color: tokens.outlineVariant),
              ),
              child: Text(
                'No completed trips recorded yet. Start a route from the map to track estimated vs. actual consumption.',
                style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: tokens.onSurfaceVariant),
              ),
            )
          else
            ..._items.map((item) {
              final est = (item['estimated_energy'] as num).toDouble();
              final act = (item['actual_energy'] as num?)?.toDouble();
              final unit = item['energy_unit'] as String;
              final saved = act != null && est > 0 && act <= est;
              final pctSaved = saved ? (((est - act) / est) * 100).round() : 0;
              final progress = act != null && est > 0 ? (act / est).clamp(0.0, 1.0) : 0.85;

              return Container(
                margin: const EdgeInsets.only(bottom: 12),
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: tokens.surfaceContainerLow,
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: tokens.outlineVariant),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        VehicleThumb(category: vehicle?.category ?? 'electric_two_wheeler', size: 46, radius: 10),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                '${item['origin_label']} to ${item['destination_label']} · '
                                '${(item['distance_km'] as num).toStringAsFixed(1)} km',
                                style: Theme.of(context).textTheme.titleMedium?.copyWith(fontSize: 15),
                              ),
                              const SizedBox(height: 6),
                              if (saved)
                                FeasibilityPill(
                                  text:
                                      'Est: ${est.toStringAsFixed(2)} $unit vs Actual: ${act.toStringAsFixed(2)} $unit ($pctSaved% saved)',
                                  status: 'feasible',
                                )
                              else
                                Text(
                                  'Est: ${est.toStringAsFixed(2)} $unit'
                                  '${act != null ? " · Act: ${act.toStringAsFixed(2)} $unit" : " · ${item['status']}"}',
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
                    const SizedBox(height: 10),
                    ClipRRect(
                      borderRadius: BorderRadius.circular(999),
                      child: LinearProgressIndicator(
                        value: progress,
                        minHeight: 7,
                        backgroundColor: tokens.surfaceContainerHigh,
                        valueColor: AlwaysStoppedAnimation<Color>(
                          saved ? tokens.greenFeasible : tokens.electricTeal,
                        ),
                      ),
                    ),
                  ],
                ),
              );
            }),
          const SizedBox(height: 14),
          Text('ML Energy Corrections (LightGBM)', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 10),
          Container(
            decoration: BoxDecoration(
              color: tokens.surfaceContainerLow,
              borderRadius: BorderRadius.circular(18),
              border: Border.all(color: tokens.outlineVariant),
            ),
            child: Column(
              children: [
                SwitchListTile(
                  secondary: Icon(Icons.auto_awesome, color: tokens.electricTeal),
                  title: const Text('LightGBM Range Calibration'),
                  value: mlEnabled,
                  onChanged: (v) => ref.read(mlCalibrationEnabledProvider.notifier).setValue(v),
                ),
                Divider(height: 1, color: tokens.outlineVariant),
                SwitchListTile(
                  secondary: Icon(Icons.location_on, color: tokens.greenFeasible),
                  title: const Text('Location Consent'),
                  value: locConsent,
                  onChanged: (v) => ref.read(locationConsentProvider.notifier).setValue(v),
                ),
                Divider(height: 1, color: tokens.outlineVariant),
                SwitchListTile(
                  secondary: Icon(Icons.dark_mode, color: tokens.electricTeal),
                  title: const Text('Theme: Light / Dark'),
                  value: isDark,
                  onChanged: (_) => ref.read(themeModeProvider.notifier).toggle(),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
