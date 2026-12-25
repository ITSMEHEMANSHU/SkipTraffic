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
  String _category = 'electric_two_wheeler';
  double _batteryPct = 50.0;
  double _fuelLitres = 5.0;
  double _reservePct = 15.0;

  late TextEditingController _makeCtrl;
  late TextEditingController _modelCtrl;
  late TextEditingController _capacityCtrl;
  late TextEditingController _effCtrl;

  String? _editingVehicleId;
  bool _saving = false;
  bool _loadingRemote = false;
  List<VehicleModel> _savedVehicles = const [];
  String? _statusMsg;

  static const _types = [
    ('electric_two_wheeler', 'E-Scooter'),
    ('petrol_two_wheeler', 'Petrol Bike'),
    ('electric_car', 'EV Car'),
    ('petrol_car', 'Petrol Car'),
    ('diesel_car', 'Diesel Car'),
  ];

  bool get _isElectric => _category.startsWith('electric_');
  bool get _isDiesel => _category == 'diesel_car';
  String get _powertrain => _isElectric ? 'electric' : (_isDiesel ? 'diesel' : 'petrol');

  @override
  void initState() {
    super.initState();
    // Start with blank inputs for adding a new vehicle; tap Edit on a saved card to pre-fill.
    _makeCtrl = TextEditingController();
    _modelCtrl = TextEditingController();
    _capacityCtrl = TextEditingController();
    _effCtrl = TextEditingController();
    _loadRemoteVehicles();
  }

  Future<void> _loadRemoteVehicles() async {
    setState(() => _loadingRemote = true);
    try {
      final list = await ref.read(apiRepositoryProvider).listVehicles();
      if (mounted) setState(() => _savedVehicles = list);
    } catch (_) {
      // Backend DB may not be reachable yet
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

  void _selectCategory(String category) {
    setState(() {
      _editingVehicleId = null;
      _category = category;
      _makeCtrl.clear();
      _modelCtrl.clear();
      _capacityCtrl.clear();
      _effCtrl.clear();
      _batteryPct = 50.0;
      _fuelLitres = 0.0;
      _reservePct = 15.0;
      _statusMsg = null;
    });
  }

  void _loadForEdit(VehicleModel v) {
    setState(() {
      _editingVehicleId = v.id;
      _category = v.category;
      _makeCtrl.text = v.manufacturer;
      _modelCtrl.text = v.modelName;
      _capacityCtrl.text = v.capacity.toString();
      _effCtrl.text = v.efficiencyValue.toString();
      _reservePct = v.reserveThresholdPct.clamp(5.0, 40.0);
      if (v.powertrain == 'electric') {
        _batteryPct = v.levelPct.clamp(1.0, 100.0);
      } else {
        _fuelLitres = v.currentLevel.clamp(0.0, v.capacity);
      }
      _statusMsg = null;
    });
  }

  VehicleModel? _buildValidatedVehicle() {
    final make = _makeCtrl.text.trim();
    final model = _modelCtrl.text.trim();
    final cap = double.tryParse(_capacityCtrl.text) ?? 0.0;
    final eff = double.tryParse(_effCtrl.text) ?? 0.0;

    if (make.isEmpty || model.isEmpty || cap <= 0 || eff <= 0) {
      return null;
    }

    final currentLevel = _isElectric
        ? (cap * (_batteryPct / 100.0)).clamp(0.0, cap)
        : _fuelLitres.clamp(0.0, cap);

    return VehicleModel(
      id: _editingVehicleId,
      category: _category,
      powertrain: _powertrain,
      manufacturer: make,
      modelName: model,
      capacity: cap,
      currentLevel: double.parse(currentLevel.toStringAsFixed(2)),
      efficiencyValue: eff,
      efficiencyUnit: _isElectric ? 'kWh/km' : 'km/L',
      reserveThresholdPct: _reservePct.roundToDouble(),
      evConnectors: _category == 'electric_car'
          ? const ['CCS2', 'Type2']
          : (_category == 'electric_two_wheeler'
              ? const ['Type2', 'Indian 15A']
              : const []),
      compatibleFuels: _isElectric ? const [] : [_powertrain],
      maxChargingKw: _category == 'electric_car' ? 30.0 : (_isElectric ? 3.3 : null),
    );
  }

  Future<void> _saveVehicle() async {
    final draft = _buildValidatedVehicle();
    if (draft == null) {
      setState(() {
        _statusMsg =
            'Enter Make, Model, positive ${_isElectric ? "Battery (kWh)" : "Tank (L)"}, and ${_isElectric ? "Usage (kWh/km)" : "Mileage (km/L)"}.';
      });
      return;
    }

    setState(() {
      _saving = true;
      _statusMsg = null;
    });

    try {
      final api = ref.read(apiRepositoryProvider);
      final saved = draft.id != null
          ? await api.updateVehicle(draft)
          : await api.createVehicle(draft);
      ref.read(selectedVehicleProvider.notifier).select(saved);
      ref.invalidate(savedVehiclesProvider);
      if (mounted) context.pop();
    } catch (e) {
      ref.read(selectedVehicleProvider.notifier).select(draft);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Applied locally (DB save failed: $e)')),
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
    final capVal = double.tryParse(_capacityCtrl.text) ?? 0.0;
    final effVal = double.tryParse(_effCtrl.text) ?? 0.0;
    final sliderMaxFuel = capVal > 0 ? capVal : 60.0;
    final clampedFuel = _fuelLitres.clamp(0.0, sliderMaxFuel);

    double estUsableKm = 0.0;
    if (capVal > 0 && effVal > 0) {
      final cur = _isElectric ? capVal * (_batteryPct / 100.0) : clampedFuel;
      final reserve = capVal * (_reservePct / 100.0);
      final usable = (cur - reserve).clamp(0.0, capVal);
      estUsableKm = _isElectric ? usable / effVal : usable * effVal;
    }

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
          if (_loadingRemote)
            const Padding(
              padding: EdgeInsets.only(bottom: 10),
              child: LinearProgressIndicator(minHeight: 2),
            )
          else if (_savedVehicles.isNotEmpty) ...[
            Text('Your Vehicles', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            ..._savedVehicles.map(
              (v) => Container(
                margin: const EdgeInsets.only(bottom: 8),
                decoration: BoxDecoration(
                  color: tokens.surfaceContainerLow,
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(
                    color: ref.watch(selectedVehicleProvider)?.id == v.id
                        ? tokens.electricTeal
                        : tokens.outlineVariant,
                    width: ref.watch(selectedVehicleProvider)?.id == v.id ? 1.8 : 1,
                  ),
                ),
                child: ListTile(
                  leading: VehicleThumb(category: v.category, size: 40, radius: 10),
                  title: Text(v.displayName),
                  subtitle: Text('${formatVehicleLevel(v)} · ${vehicleShortLabel(v.category)}'),
                  onTap: () {
                    ref.read(selectedVehicleProvider.notifier).select(v);
                    if (context.canPop()) context.pop();
                  },
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      IconButton(
                        icon: const Icon(Icons.edit_outlined, size: 19),
                        tooltip: 'Edit',
                        onPressed: () => _loadForEdit(v),
                      ),
                      IconButton(
                        icon: Icon(Icons.delete_outline, size: 19, color: tokens.redCongestion),
                        tooltip: 'Delete',
                        onPressed: v.id == null
                            ? null
                            : () async {
                                try {
                                  await ref.read(apiRepositoryProvider).deleteVehicle(v.id!);
                                  if (ref.read(selectedVehicleProvider)?.id == v.id) {
                                    ref.read(selectedVehicleProvider.notifier).select(null);
                                  }
                                  ref.invalidate(savedVehiclesProvider);
                                  await _loadRemoteVehicles();
                                } catch (e) {
                                  if (mounted) {
                                    setState(() => _statusMsg = 'Delete failed: $e');
                                  }
                                }
                              },
                      ),
                    ],
                  ),
                ),
              ),
            ),
            const SizedBox(height: 12),
          ],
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
                  padding: const EdgeInsets.all(10),
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      VehicleThumb(category: cat, size: 54, radius: 14),
                      const SizedBox(height: 8),
                      Text(
                        label,
                        style: Theme.of(context).textTheme.titleMedium?.copyWith(
                              fontSize: 14,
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
          const SizedBox(height: 16),
          Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _makeCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Make (e.g. Tata)',
                    border: OutlineInputBorder(),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: TextField(
                  controller: _modelCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Model',
                    border: OutlineInputBorder(),
                  ),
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
                    labelText: _isElectric ? 'Battery (kWh)' : 'Tank Capacity (L)',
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
          const SizedBox(height: 16),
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
                  _isElectric
                      ? 'Battery Level: ${_batteryPct.round()}% (Est. ${estUsableKm.round()} km)'
                      : 'Fuel Level: ${clampedFuel.toStringAsFixed(1)} L'
                          '${capVal > 0 ? " / ${capVal.toStringAsFixed(1)} L" : ""}'
                          ' (Est. ${estUsableKm.round()} km)',
                  style: Theme.of(context).textTheme.labelLarge,
                ),
                if (_isElectric)
                  Slider(
                    value: _batteryPct,
                    min: 5,
                    max: 100,
                    activeColor: tokens.electricTeal,
                    inactiveColor: tokens.surfaceContainerHigh,
                    onChanged: (v) => setState(() => _batteryPct = v),
                  )
                else
                  Slider(
                    value: clampedFuel,
                    min: 0.0,
                    max: sliderMaxFuel,
                    activeColor: tokens.electricTeal,
                    inactiveColor: tokens.surfaceContainerHigh,
                    onChanged: (v) => setState(() => _fuelLitres = v),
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
          const SizedBox(height: 14),
          Text('Compatibility', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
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
                selected: _powertrain == 'petrol',
                onTap: () => _selectCategory('petrol_car'),
              ),
              _CompatibilityChip(
                icon: Icons.local_gas_station_outlined,
                label: 'Diesel',
                selected: _powertrain == 'diesel',
                onTap: () => _selectCategory('diesel_car'),
              ),
            ],
          ),
          if (_statusMsg != null) ...[
            const SizedBox(height: 10),
            Text(_statusMsg!, style: TextStyle(color: tokens.amberWarning)),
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
              child: Text(
                _saving
                    ? 'Saving...'
                    : (_editingVehicleId != null ? 'Update Vehicle' : 'Save Vehicle'),
              ),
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
