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

final savedVehiclesProvider = FutureProvider<List<VehicleModel>>((ref) async {
  try {
    return await ref.watch(apiRepositoryProvider).listVehicles();
  } catch (_) {
    return const [];
  }
});

class ThemeModeNotifier extends Notifier<ThemeMode> {
  @override
  ThemeMode build() {
    _restore();
    return ThemeMode.dark;
  }

  Future<void> _restore() async {
    try {
      final saved = await ref.read(secureStorageProvider).getThemeMode();
      if (saved == 'light') state = ThemeMode.light;
      if (saved == 'dark') state = ThemeMode.dark;
    } catch (_) {}
  }

  void toggle() {
    final next = state == ThemeMode.dark ? ThemeMode.light : ThemeMode.dark;
    state = next;
    ref.read(secureStorageProvider).saveThemeMode(next == ThemeMode.dark ? 'dark' : 'light');
  }

  void setMode(ThemeMode mode) {
    state = mode;
    ref.read(secureStorageProvider).saveThemeMode(mode == ThemeMode.dark ? 'dark' : 'light');
  }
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

class SelectedVehicleNotifier extends Notifier<VehicleModel?> {
  @override
  VehicleModel? build() => null;

  void select(VehicleModel? vehicle) {
    state = vehicle;
    if (vehicle?.id != null) {
      ref.read(secureStorageProvider).saveSelectedVehicleId(vehicle!.id!);
    }
  }

  void updateCurrentLevel(double level) {
    if (state == null) return;
    state = state!.copyWith(currentLevel: level.clamp(0.0, state!.capacity));
  }
}

final selectedVehicleProvider =
    NotifierProvider<SelectedVehicleNotifier, VehicleModel?>(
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
