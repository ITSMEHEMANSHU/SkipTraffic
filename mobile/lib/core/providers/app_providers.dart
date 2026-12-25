import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/local/app_database.dart';
import '../../data/models/models.dart';
import '../../data/repositories/api_repository.dart';
import '../location/location_service.dart';
import '../network/dio_client.dart';
import '../storage/secure_storage_service.dart';

final secureStorageProvider = Provider<SecureStorageService>(
  (ref) => SecureStorageService(),
);

final apiRepositoryProvider = Provider<SkipTrafficApiRepository>((ref) {
  final storage = ref.watch(secureStorageProvider);
  final dio = createApiDio(storage);
  return SkipTrafficApiRepository(dio);
});

final locationServiceProvider = Provider<LocationService>(
  (ref) => LocationService(),
);

final localDatabaseProvider = Provider<AppDatabase>((ref) {
  final db = AppDatabase();
  ref.onDispose(db.close);
  return db;
});

final backendHealthProvider = FutureProvider<Map<String, dynamic>>((ref) async {
  return ref.watch(apiRepositoryProvider).getHealth();
});

final integrationsHealthProvider = FutureProvider<Map<String, dynamic>>((ref) async {
  return ref.watch(apiRepositoryProvider).getIntegrationsHealth();
});

/// Default starter profiles matching the 4 Stitch vehicle presets.
VehicleModel defaultPresetForCategory(String category) {
  switch (category) {
    case 'petrol_two_wheeler':
      return const VehicleModel(
        category: 'petrol_two_wheeler',
        powertrain: 'petrol',
        manufacturer: 'Honda',
        modelName: 'Activa 6G',
        capacity: 5.3,
        currentLevel: 2.5,
        efficiencyValue: 45.0,
        efficiencyUnit: 'km/L',
        reserveThresholdPct: 15.0,
        compatibleFuels: ['petrol'],
        estimatedUsableRangeKm: 76.7,
      );
    case 'electric_car':
      return const VehicleModel(
        category: 'electric_car',
        powertrain: 'electric',
        manufacturer: 'Tata',
        modelName: 'Nexon EV',
        capacity: 40.5,
        currentLevel: 15.4,
        efficiencyValue: 0.145,
        efficiencyUnit: 'kWh/km',
        reserveThresholdPct: 15.0,
        evConnectors: ['CCS2', 'Type2'],
        maxChargingKw: 30.0,
        estimatedUsableRangeKm: 64.3,
      );
    case 'petrol_car':
      return const VehicleModel(
        category: 'petrol_car',
        powertrain: 'petrol',
        manufacturer: 'Hyundai',
        modelName: 'i20',
        capacity: 37.0,
        currentLevel: 14.0,
        efficiencyValue: 16.5,
        efficiencyUnit: 'km/L',
        reserveThresholdPct: 15.0,
        compatibleFuels: ['petrol'],
        estimatedUsableRangeKm: 139.4,
      );
    case 'electric_two_wheeler':
    default:
      return const VehicleModel(
        category: 'electric_two_wheeler',
        powertrain: 'electric',
        manufacturer: 'Ather',
        modelName: '450X',
        capacity: 3.7,
        currentLevel: 1.4,
        efficiencyValue: 0.032,
        efficiencyUnit: 'kWh/km',
        reserveThresholdPct: 15.0,
        evConnectors: ['Type2', 'Indian 15A'],
        maxChargingKw: 3.3,
        estimatedUsableRangeKm: 26.4,
      );
  }
}

class ThemeModeNotifier extends Notifier<ThemeMode> {
  @override
  ThemeMode build() => ThemeMode.dark;

  void toggle() => state = state == ThemeMode.dark ? ThemeMode.light : ThemeMode.dark;

  void setMode(ThemeMode mode) => state = mode;
}

final themeModeProvider = NotifierProvider<ThemeModeNotifier, ThemeMode>(
  ThemeModeNotifier.new,
);

class BoolSettingNotifier extends Notifier<bool> {
  final bool initial;
  BoolSettingNotifier(this.initial);

  @override
  bool build() => initial;

  void setValue(bool value) => state = value;
}

final mlCalibrationEnabledProvider = NotifierProvider<BoolSettingNotifier, bool>(
  () => BoolSettingNotifier(true),
);

final locationConsentProvider = NotifierProvider<BoolSettingNotifier, bool>(
  () => BoolSettingNotifier(true),
);

class SelectedVehicleNotifier extends Notifier<VehicleModel> {
  @override
  VehicleModel build() => defaultPresetForCategory('electric_two_wheeler');

  void select(VehicleModel vehicle) {
    state = vehicle;
  }

  void selectPresetCategory(String category) {
    state = defaultPresetForCategory(category);
  }

  void updateCurrentLevel(double level) {
    state = state.copyWith(currentLevel: level.clamp(0.0, state.capacity));
  }
}

final selectedVehicleProvider =
    NotifierProvider<SelectedVehicleNotifier, VehicleModel>(
  SelectedVehicleNotifier.new,
);

class ActivePlanNotifier extends Notifier<RoutePlanResultModel?> {
  @override
  RoutePlanResultModel? build() => null;

  void setPlan(RoutePlanResultModel? plan) => state = plan;
}

final activePlanProvider =
    NotifierProvider<ActivePlanNotifier, RoutePlanResultModel?>(
  ActivePlanNotifier.new,
);

class ActiveTripNotifier extends Notifier<TripStateModel?> {
  @override
  TripStateModel? build() => null;

  void setTrip(TripStateModel? trip) => state = trip;
}

final activeTripProvider = NotifierProvider<ActiveTripNotifier, TripStateModel?>(
  ActiveTripNotifier.new,
);
