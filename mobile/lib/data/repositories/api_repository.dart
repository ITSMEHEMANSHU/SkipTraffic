import 'package:dio/dio.dart';

import '../../config/app_config.dart';
import '../../core/errors/api_exception.dart';
import '../models/models.dart';

class SkipTrafficApiRepository {
  final Dio _dio;
  static const _v1 = AppConfig.apiV1Prefix;

  SkipTrafficApiRepository(this._dio);

  ApiException _mapError(Object e) {
    if (e is DioException) {
      if (e.error is ApiException) return e.error as ApiException;
      return ApiException(
        code: 'network_error',
        message: e.message ?? 'Could not reach SkipTraffic backend.',
        statusCode: e.response?.statusCode,
      );
    }
    return ApiException(code: 'unknown_error', message: e.toString());
  }

  Future<Map<String, dynamic>> getHealth() async {
    try {
      final res = await _dio.get('$_v1/health');
      return Map<String, dynamic>.from(res.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> getIntegrationsHealth() async {
    try {
      final res = await _dio.get('$_v1/health/integrations');
      return Map<String, dynamic>.from(res.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<List<GeoPointModel>> geocodeSearch(
    String query, {
    int limit = 10,
    double? biasLat,
    double? biasLon,
  }) async {
    try {
      final res = await _dio.get('$_v1/geocode/search', queryParameters: {
        'q': query,
        'limit': limit,
        'lat': ?biasLat,
        'lon': ?biasLon,
      });
      final results = res.data['results'] as List<dynamic>? ?? const [];
      return results.map((e) {
        final name = (e['name'] ?? '').toString().trim();
        final display = (e['display_name'] ?? name).toString().trim();
        final subtitle = display != name && display.isNotEmpty ? display : null;
        return GeoPointModel(
          lat: (e['latitude'] as num).toDouble(),
          lon: (e['longitude'] as num).toDouble(),
          label: name.isNotEmpty ? name : display,
          subtitle: subtitle,
        );
      }).toList();
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<List<VehicleModel>> listVehicles() async {
    try {
      final res = await _dio.get('$_v1/vehicles');
      return (res.data as List<dynamic>)
          .map((e) => VehicleModel.fromJson(e as Map<String, dynamic>))
          .toList();
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<VehicleModel> createVehicle(VehicleModel vehicle) async {
    try {
      final res = await _dio.post('$_v1/vehicles', data: vehicle.toCreateJson());
      return VehicleModel.fromJson(res.data as Map<String, dynamic>);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<VehicleModel> updateVehicle(VehicleModel vehicle) async {
    if (vehicle.id == null) {
      throw const ApiException(code: 'missing_id', message: 'Cannot update unsaved vehicle.');
    }
    try {
      final res = await _dio.put('$_v1/vehicles/${vehicle.id}', data: {
        'current_level': vehicle.currentLevel,
        'efficiency_value': vehicle.efficiencyValue,
        'reserve_threshold_pct': vehicle.reserveThresholdPct,
        'ev_connectors': vehicle.evConnectors,
        'compatible_fuels': vehicle.compatibleFuels,
        if (vehicle.maxChargingKw != null) 'max_charging_kw': vehicle.maxChargingKw,
      });
      return VehicleModel.fromJson(res.data as Map<String, dynamic>);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<void> deleteVehicle(String id) async {
    try {
      await _dio.delete('$_v1/vehicles/$id');
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<RoutePlanResultModel> planRoutes({
    required GeoPointModel origin,
    required GeoPointModel destination,
    required VehicleModel vehicle,
    String preference = 'energy_efficient',
  }) async {
    try {
      final payload = <String, dynamic>{
        'origin': origin.toJson(),
        'destination': destination.toJson(),
        if (vehicle.id != null) 'vehicle_id': vehicle.id,
        if (vehicle.id == null) 'vehicle_inline': vehicle.toCreateJson(),
        'current_energy_level': vehicle.currentLevel,
        'preference': preference,
        'include_alternatives': true,
        'auto_optimise_stops': true,
      };
      final res = await _dio.post('$_v1/routes/plan', data: payload);
      return RoutePlanResultModel.fromJson(res.data as Map<String, dynamic>);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<List<StationModel>> searchStations({
    required GeoPointModel center,
    double radiusKm = 5.0,
    String stationType = 'all',
  }) async {
    try {
      final res = await _dio.post('$_v1/stations/search', data: {
        'center': center.toJson(),
        'radius_km': radiusKm,
        'station_type': stationType,
        'persist': true,
      });
      return (res.data['stations'] as List<dynamic>? ?? const [])
          .map((e) => StationModel.fromJson(e as Map<String, dynamic>))
          .toList();
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<TripStateModel> startTrip({
    required GeoPointModel origin,
    required GeoPointModel destination,
    required RouteCandidateModel route,
    required VehicleModel vehicle,
  }) async {
    try {
      final res = await _dio.post('$_v1/trips/start', data: {
        if (vehicle.id != null) 'vehicle_id': vehicle.id,
        'origin': origin.toJson(),
        'destination': destination.toJson(),
        'starting_energy_level': vehicle.currentLevel,
        'energy_unit': route.energyUnit,
        'estimated_distance_km': route.distanceKm,
        'estimated_duration_s': route.trafficAdjustedDurationS,
        'estimated_energy_consumed': route.estimatedEnergy,
        'reserve_energy': route.reserveEnergy,
        'encoded_polyline': route.encodedPolyline,
        'stops': route.stops.map((s) => s.rawJson).toList(),
        'vehicle_snapshot': vehicle.toCreateJson(),
      });
      return TripStateModel.fromJson(res.data as Map<String, dynamic>);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> sendLocationUpdate({
    required String tripId,
    required GeoPointModel location,
    double? speedKmh,
  }) async {
    try {
      final res = await _dio.post('$_v1/trips/location', data: {
        'trip_id': tripId,
        'location': location.toJson(),
        'speed_kmh': ?speedKmh,
      });
      return Map<String, dynamic>.from(res.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> rerouteTrip({
    required String tripId,
    required GeoPointModel location,
    String reason = 'deviation',
  }) async {
    try {
      final res = await _dio.post('$_v1/trips/reroute', data: {
        'trip_id': tripId,
        'current_location': location.toJson(),
        'reason': reason,
      });
      return Map<String, dynamic>.from(res.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<TripStateModel> endTrip({
    required String tripId,
    double? endingEnergyLevel,
  }) async {
    try {
      final res = await _dio.post('$_v1/trips/end', data: {
        'trip_id': tripId,
        'ending_energy_level': ?endingEnergyLevel,
        'status': 'completed',
      });
      return TripStateModel.fromJson(res.data as Map<String, dynamic>);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<List<TripStateModel>> getTripHistory() async {
    try {
      final res = await _dio.get('$_v1/trips/history');
      return (res.data as List<dynamic>)
          .map((e) => TripStateModel.fromJson(e as Map<String, dynamic>))
          .toList();
    } catch (e) {
      throw _mapError(e);
    }
  }
}
