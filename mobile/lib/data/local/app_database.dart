import 'dart:io';

import 'package:drift/drift.dart';
import 'package:drift/native.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import '../models/models.dart';

/// Local Drift/SQLite cache database for offline vehicle profiles and recent trips.
/// Uses Drift's raw SQL execution API so it compiles cleanly without requiring build_runner codegen.
class AppDatabase extends GeneratedDatabase {
  AppDatabase() : super(_openConnection());

  @override
  int get schemaVersion => 1;

  @override
  Iterable<TableInfo<Table, dynamic>> get allTables => const [];

  @override
  MigrationStrategy get migration => MigrationStrategy(
        onCreate: (m) async {
          await customStatement('''
            CREATE TABLE IF NOT EXISTS cached_vehicles (
              local_key TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at INTEGER NOT NULL
            )
          ''');
          await customStatement('''
            CREATE TABLE IF NOT EXISTS cached_trips (
              trip_id TEXT PRIMARY KEY,
              origin_label TEXT,
              destination_label TEXT,
              distance_km REAL NOT NULL,
              estimated_energy REAL NOT NULL,
              actual_energy REAL,
              energy_unit TEXT NOT NULL,
              status TEXT NOT NULL,
              started_at TEXT NOT NULL
            )
          ''');
        },
      );

  Future<void> upsertTripSummary(TripStateModel trip) async {
    await customStatement(
      '''
      INSERT INTO cached_trips
        (trip_id, origin_label, destination_label, distance_km, estimated_energy, actual_energy, energy_unit, status, started_at)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(trip_id) DO UPDATE SET
        actual_energy = excluded.actual_energy,
        status = excluded.status
      ''',
      [
        trip.tripId,
        trip.origin.label ?? 'Origin',
        trip.destination.label ?? 'Destination',
        trip.estimatedDistanceKm,
        trip.estimatedEnergyConsumed,
        trip.actualEnergyConsumed,
        trip.energyUnit,
        trip.status,
        trip.startedAt.toIso8601String(),
      ],
    );
  }

  Future<List<Map<String, dynamic>>> getCachedTrips() async {
    final rows = await customSelect(
      'SELECT * FROM cached_trips ORDER BY started_at DESC LIMIT 50',
    ).get();
    return rows.map((r) => r.data).toList();
  }
}

LazyDatabase _openConnection() {
  return LazyDatabase(() async {
    final dir = await getApplicationDocumentsDirectory();
    final file = File(p.join(dir.path, 'skiptraffic_local.sqlite'));
    return NativeDatabase.createInBackground(file);
  });
}
