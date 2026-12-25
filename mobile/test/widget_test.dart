import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:skiptraffic/core/utils/polyline6.dart';
import 'package:skiptraffic/core/widgets/stitch_widgets.dart';
import 'package:skiptraffic/data/models/models.dart';
import 'package:skiptraffic/features/vehicles/presentation/vehicles_screen.dart';
import 'package:flutter/material.dart';
import 'package:skiptraffic/config/theme.dart';

void main() {
  test('decodePolyline6 handles empty string safely', () {
    expect(decodePolyline6(''), isEmpty);
  });

  test('VehicleModel maps JSON and computes unit & level percentage', () {
    final model = VehicleModel.fromJson({
      'id': 'veh-1',
      'category': 'electric_car',
      'powertrain': 'electric',
      'manufacturer': 'Tata',
      'model_name': 'Nexon EV',
      'capacity': 40.0,
      'current_level': 20.0,
      'efficiency_value': 0.145,
      'efficiency_unit': 'kWh/km',
      'reserve_threshold_pct': 15.0,
      'ev_connectors': ['CCS2'],
      'compatible_fuels': [],
      'range_summary': {'estimated_usable_range_km': 96.5},
    });
    expect(model.energyUnit, 'kWh');
    expect(model.levelPct, 50.0);
    expect(model.estimatedUsableRangeKm, 96.5);
  });

  test('vehicleAssetPath maps all 4 categories to Stitch assets', () {
    expect(vehicleAssetPath('electric_two_wheeler'), 'assets/images/ev_scooter.png');
    expect(vehicleAssetPath('petrol_two_wheeler'), 'assets/images/petrol_bike.png');
    expect(vehicleAssetPath('electric_car'), 'assets/images/ev_car.png');
    expect(vehicleAssetPath('petrol_car'), 'assets/images/petrol_car.png');
  });

  testWidgets('VehiclesScreen renders Stitch vehicle profile setup grid', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          theme: SkipTrafficTheme.light(),
          darkTheme: SkipTrafficTheme.dark(),
          themeMode: ThemeMode.dark,
          home: const VehiclesScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Vehicle Profile Setup'), findsOneWidget);
    expect(find.text('E-Scooter'), findsOneWidget);
    expect(find.text('Petrol Bike'), findsOneWidget);
    expect(find.text('EV Car'), findsOneWidget);
    expect(find.text('Petrol Car'), findsOneWidget);
    expect(find.text('Save Vehicle'), findsOneWidget);
  });
}
