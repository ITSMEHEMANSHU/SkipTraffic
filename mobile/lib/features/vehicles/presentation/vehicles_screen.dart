import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../config/theme.dart';
import '../../../core/providers/app_providers.dart';
import '../../../core/widgets/stitch_widgets.dart';
import '../../../data/models/models.dart';

class VehiclesScreen extends ConsumerStatefulWidget {
  const VehiclesScreen({super.key});

  @override
  ConsumerState<VehiclesScreen> createState() => _VehiclesScreenState();
}

class _VehiclesScreenState extends ConsumerState<VehiclesScreen> {
  late String _category;
  late double _levelPct;
  late double _reservePct;
  late TextEditingController _makeCtrl;
  late TextEditingController _modelCtrl;
  late TextEditingController _capacityCtrl;
  late TextEditingController _effCtrl;

  List<String> _connectors = ['Type2', 'Indian 15A'];
  List<String> _fuels = ['petrol'];
  bool _showAdvanced = false;
  bool _saving = false;
  bool _loadingRemote = false;
  List<VehicleModel> _savedVehicles = const [];
  String? _statusMsg;

  static const _types = [
    ('electric_two_wheeler', 'E-Scooter'),
    ('petrol_two_wheeler', 'Petrol Bike'),
    ('electric_car', 'EV Car'),
    ('petrol_car', 'Petrol Car'),
  ];

  @override
  void initState() {
    super.initState();
    final active = ref.read(selectedVehicleProvider);
    _category = active.category;
    _levelPct = active.levelPct.clamp(1.0, 100.0);
    _reservePct = active.reserveThresholdPct.clamp(5.0, 40.0);
    _makeCtrl = TextEditingController(text: active.manufacturer);
    _modelCtrl = TextEditingController(text: active.modelName);
    _capacityCtrl = TextEditingController(text: active.capacity.toString());
    _effCtrl = TextEditingController(text: active.efficiencyValue.toString());
    _connectors = List<String>.from(active.evConnectors);
    _fuels = List<String>.from(active.compatibleFuels);
    _loadRemoteVehicles();
  }

  Future<void> _loadRemoteVehicles() async {
    setState(() => _loadingRemote = true);
    try {
      final list = await ref.read(apiRepositoryProvider).listVehicles();
      if (mounted) setState(() => _savedVehicles = list);
    } catch (_) {
      // Backend DB may not be running; keep preset & local selection working
    } finally {
      if (mounted) setState(() => _loadingRemote = false);
    }
  }

  @override
  void dispose() {
    _makeCtrl.dispose();
    _modelCtrl.dispose();
    _capacityCtrl.dispose();
    _effCtrl.dispose();
    super.dispose();
  }

  bool get _isElectric => _category.startsWith('electric_');

  void _selectCategory(String category) {
    final preset = defaultPresetForCategory(category);
    setState(() {
      _category = category;
      _makeCtrl.text = preset.manufacturer;
      _modelCtrl.text = preset.modelName;
      _capacityCtrl.text = preset.capacity.toString();
      _effCtrl.text = preset.efficiencyValue.toString();
      _levelPct = preset.levelPct;
      _reservePct = preset.reserveThresholdPct;
      _connectors = List<String>.from(preset.evConnectors);
      _fuels = List<String>.from(preset.compatibleFuels);
      _statusMsg = null;
    });
  }

  VehicleModel _buildDraftVehicle() {
    final cap = double.tryParse(_capacityCtrl.text) ?? 40.0;
    final eff = double.tryParse(_effCtrl.text) ?? (_isElectric ? 0.145 : 20.0);
    final currentLevel = (cap * (_levelPct / 100.0)).clamp(0.0, cap);

    return VehicleModel(
      category: _category,
      powertrain: _isElectric ? 'electric' : 'petrol',
      manufacturer: _makeCtrl.text.trim().isEmpty ? 'SkipTraffic' : _makeCtrl.text.trim(),
      modelName: _modelCtrl.text.trim().isEmpty ? vehicleShortLabel(_category) : _modelCtrl.text.trim(),
      capacity: cap,
      currentLevel: double.parse(currentLevel.toStringAsFixed(2)),
      efficiencyValue: eff,
      efficiencyUnit: _isElectric ? 'kWh/km' : 'km/L',
      reserveThresholdPct: _reservePct.roundToDouble(),
      evConnectors: _isElectric ? _connectors : const [],
      compatibleFuels: _isElectric ? const [] : _fuels,
      maxChargingKw: _category == 'electric_car' ? 30.0 : (_isElectric ? 3.3 : null),
    );
  }

  Future<void> _saveVehicle() async {
    final draft = _buildDraftVehicle();
    setState(() {
      _saving = true;
      _statusMsg = null;
    });

    try {
      final created = await ref.read(apiRepositoryProvider).createVehicle(draft);
      ref.read(selectedVehicleProvider.notifier).select(created);
      if (mounted) context.pop();
    } catch (_) {
      // Backend DB might not be configured yet; preserve profile locally so planning works
      ref.read(selectedVehicleProvider.notifier).select(draft);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Vehicle profile applied locally (Supabase DB sync unavailable).'),
          ),
        );
        context.pop();
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    final draft = _buildDraftVehicle();
    final estRangeKm = computeEstimatedUsableKm(draft);

    return Scaffold(
      appBar: AppBar(
        leading: IconButton(
          icon: const Icon(Icons.arrow_back),
          onPressed: () => context.canPop() ? context.pop() : context.go('/plan'),
        ),
        title: const Text('Vehicle Profile Setup'),
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(1),
          child: Divider(height: 1, color: tokens.outlineVariant),
        ),
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text('Select Vehicle Type', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 10),
          GridView.count(
            crossAxisCount: 2,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 12,
            crossAxisSpacing: 12,
            childAspectRatio: 1.25,
            children: _types.map((entry) {
              final (cat, label) = entry;
              final selected = _category == cat;
              return InkWell(
                borderRadius: BorderRadius.circular(16),
                onTap: () => _selectCategory(cat),
                child: Container(
                  decoration: BoxDecoration(
                    color: selected ? tokens.secondaryContainer : tokens.surfaceContainerLow,
                    borderRadius: BorderRadius.circular(16),
                    border: Border.all(
                      color: selected ? tokens.electricTeal : tokens.outlineVariant,
                      width: selected ? 2 : 1,
                    ),
                  ),
                  padding: const EdgeInsets.all(12),
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      VehicleThumb(category: cat, size: 58, radius: 14),
                      const SizedBox(height: 8),
                      Text(
                        label,
                        style: Theme.of(context).textTheme.titleMedium?.copyWith(
                              fontSize: 15,
                              color: selected
                                  ? tokens.onSecondaryContainer
                                  : Theme.of(context).colorScheme.onSurface,
                            ),
                      ),
                    ],
                  ),
                ),
              );
            }).toList(),
          ),
          const SizedBox(height: 18),
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: tokens.surfaceContainerLow,
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: tokens.outlineVariant),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Battery / Fuel Level: ${_levelPct.round()}% (Est. ${estRangeKm.round()} km)',
                  style: Theme.of(context).textTheme.labelLarge,
                ),
                Slider(
                  value: _levelPct,
                  min: 5,
                  max: 100,
                  activeColor: tokens.electricTeal,
                  inactiveColor: tokens.surfaceContainerHigh,
                  onChanged: (v) => setState(() => _levelPct = v),
                ),
                const SizedBox(height: 6),
                Text(
                  'Reserve Buffer: ${_reservePct.round()}% (Low Range Warning)',
                  style: Theme.of(context).textTheme.labelLarge,
                ),
                Slider(
                  value: _reservePct,
                  min: 5,
                  max: 40,
                  activeColor: tokens.amberWarning,
                  inactiveColor: tokens.surfaceContainerHigh,
                  onChanged: (v) => setState(() => _reservePct = v),
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),
          Text('Compatibility', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              _CompatibilityChip(
                icon: Icons.ev_station,
                label: 'CCS2 / 15A Socket',
                selected: _isElectric,
                onTap: () {
                  if (!_isElectric) _selectCategory('electric_two_wheeler');
                },
              ),
              _CompatibilityChip(
                icon: Icons.local_gas_station,
                label: 'Petrol',
                selected: !_isElectric,
                onTap: () {
                  if (_isElectric) _selectCategory('petrol_two_wheeler');
                },
              ),
            ],
          ),
          const SizedBox(height: 14),
          InkWell(
            onTap: () => setState(() => _showAdvanced = !_showAdvanced),
            child: Row(
              children: [
                Text(
                  'Vehicle Specs (${_makeCtrl.text} ${_modelCtrl.text})',
                  style: Theme.of(context)
                      .textTheme
                      .bodySmall
                      ?.copyWith(color: tokens.onSurfaceVariant),
                ),
                Icon(
                  _showAdvanced ? Icons.expand_less : Icons.expand_more,
                  size: 18,
                  color: tokens.onSurfaceVariant,
                ),
              ],
            ),
          ),
          if (_showAdvanced) ...[
            const SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _makeCtrl,
                    decoration: const InputDecoration(labelText: 'Make', border: OutlineInputBorder()),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: TextField(
                    controller: _modelCtrl,
                    decoration: const InputDecoration(labelText: 'Model', border: OutlineInputBorder()),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _capacityCtrl,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true),
                    decoration: InputDecoration(
                      labelText: _isElectric ? 'Capacity (kWh)' : 'Tank (L)',
                      border: const OutlineInputBorder(),
                    ),
                    onChanged: (_) => setState(() {}),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: TextField(
                    controller: _effCtrl,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true),
                    decoration: InputDecoration(
                      labelText: _isElectric ? 'Usage (kWh/km)' : 'Mileage (km/L)',
                      border: const OutlineInputBorder(),
                    ),
                    onChanged: (_) => setState(() {}),
                  ),
                ),
              ],
            ),
          ],
          if (_statusMsg != null) ...[
            const SizedBox(height: 10),
            Text(_statusMsg!, style: TextStyle(color: tokens.amberWarning)),
          ],
          if (_loadingRemote)
            const Padding(
              padding: EdgeInsets.only(top: 14),
              child: LinearProgressIndicator(minHeight: 2),
            )
          else if (_savedVehicles.isNotEmpty) ...[
            const SizedBox(height: 16),
            Text('Saved on Server', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            ..._savedVehicles.map(
              (v) => Container(
                margin: const EdgeInsets.only(bottom: 8),
                decoration: BoxDecoration(
                  color: tokens.surfaceContainerLow,
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(color: tokens.outlineVariant),
                ),
                child: ListTile(
                  leading: VehicleThumb(category: v.category, size: 38, radius: 10),
                  title: Text(v.displayName),
                  subtitle: Text('${v.currentLevel}/${v.capacity} ${v.energyUnit}'),
                  trailing: TextButton(
                    onPressed: () {
                      ref.read(selectedVehicleProvider.notifier).select(v);
                      if (context.canPop()) context.pop();
                    },
                    child: const Text('Use'),
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 20),
          child: SizedBox(
            height: 50,
            child: FilledButton(
              style: FilledButton.styleFrom(shape: const StadiumBorder()),
              onPressed: _saving ? null : _saveVehicle,
              child: Text(_saving ? 'Saving...' : 'Save Vehicle'),
            ),
          ),
        ),
      ),
    );
  }
}

class _CompatibilityChip extends StatelessWidget {
  final IconData icon;
  final String label;
  final bool selected;
  final VoidCallback onTap;

  const _CompatibilityChip({
    required this.icon,
    required this.label,
    required this.selected,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    return GestureDetector(
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
        decoration: BoxDecoration(
          color: selected ? tokens.secondaryContainer : tokens.surfaceContainerLow,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(
            color: selected ? tokens.electricTeal : tokens.outlineVariant,
          ),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              icon,
              size: 16,
              color: selected ? tokens.onSecondaryContainer : tokens.onSurfaceVariant,
            ),
            const SizedBox(width: 6),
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
  }
}
