class GeoPointModel {
  final double lat;
  final double lon;
  final String? label;
  final String? subtitle;

  const GeoPointModel({required this.lat, required this.lon, this.label, this.subtitle});

  factory GeoPointModel.fromJson(Map<String, dynamic> json) => GeoPointModel(
        lat: (json['lat'] as num).toDouble(),
        lon: (json['lon'] as num).toDouble(),
        label: json['label'] as String?,
        subtitle: json['subtitle'] as String?,
      );

  Map<String, dynamic> toJson() => {
        'lat': lat,
        'lon': lon,
        if (label != null) 'label': label,
      };
}

class VehicleModel {
  final String? id;
  final String category;
  final String powertrain;
  final String manufacturer;
  final String modelName;
  final double capacity;
  final double currentLevel;
  final double efficiencyValue;
  final String efficiencyUnit;
  final double reserveThresholdPct;
  final List<String> evConnectors;
  final List<String> compatibleFuels;
  final double? maxChargingKw;
  final double? estimatedUsableRangeKm;

  const VehicleModel({
    this.id,
    required this.category,
    required this.powertrain,
    required this.manufacturer,
    required this.modelName,
    required this.capacity,
    required this.currentLevel,
    required this.efficiencyValue,
    required this.efficiencyUnit,
    this.reserveThresholdPct = 15.0,
    this.evConnectors = const [],
    this.compatibleFuels = const [],
    this.maxChargingKw,
    this.estimatedUsableRangeKm,
  });

  String get displayName => '$manufacturer $modelName';
  String get energyUnit => powertrain == 'electric' ? 'kWh' : 'L';
  double get levelPct => capacity > 0 ? (currentLevel / capacity) * 100.0 : 0.0;

  factory VehicleModel.fromJson(Map<String, dynamic> json) {
    final range = json['range_summary'] as Map<String, dynamic>?;
    return VehicleModel(
      id: json['id']?.toString(),
      category: json['category'] as String,
      powertrain: json['powertrain'] as String,
      manufacturer: json['manufacturer'] as String,
      modelName: json['model_name'] as String,
      capacity: (json['capacity'] as num).toDouble(),
      currentLevel: (json['current_level'] as num).toDouble(),
      efficiencyValue: (json['efficiency_value'] as num).toDouble(),
      efficiencyUnit: (json['efficiency_unit'] ?? (json['powertrain'] == 'electric' ? 'kWh/km' : 'km/L')) as String,
      reserveThresholdPct: (json['reserve_threshold_pct'] as num? ?? 15.0).toDouble(),
      evConnectors: List<String>.from(json['ev_connectors'] ?? const []),
      compatibleFuels: List<String>.from(json['compatible_fuels'] ?? const []),
      maxChargingKw: (json['max_charging_kw'] as num?)?.toDouble(),
      estimatedUsableRangeKm: (range?['estimated_usable_range_km'] as num?)?.toDouble(),
    );
  }

  Map<String, dynamic> toCreateJson() => {
        'category': category,
        'powertrain': powertrain,
        'manufacturer': manufacturer,
        'model_name': modelName,
        'capacity': capacity,
        'current_level': currentLevel,
        'efficiency_value': efficiencyValue,
        'efficiency_unit': efficiencyUnit,
        'reserve_threshold_pct': reserveThresholdPct,
        'ev_connectors': evConnectors,
        'compatible_fuels': compatibleFuels,
        if (maxChargingKw != null) 'max_charging_kw': maxChargingKw,
      };

  VehicleModel copyWith({double? currentLevel, double? reserveThresholdPct}) =>
      VehicleModel(
        id: id,
        category: category,
        powertrain: powertrain,
        manufacturer: manufacturer,
        modelName: modelName,
        capacity: capacity,
        currentLevel: currentLevel ?? this.currentLevel,
        efficiencyValue: efficiencyValue,
        efficiencyUnit: efficiencyUnit,
        reserveThresholdPct: reserveThresholdPct ?? this.reserveThresholdPct,
        evConnectors: evConnectors,
        compatibleFuels: compatibleFuels,
        maxChargingKw: maxChargingKw,
        estimatedUsableRangeKm: estimatedUsableRangeKm,
      );
}

class StationConnectorModel {
  final String connectorType;
  final double? powerKw;
  final int quantity;
  final String? currentType;

  const StationConnectorModel({
    required this.connectorType,
    this.powerKw,
    this.quantity = 1,
    this.currentType,
  });

  factory StationConnectorModel.fromJson(Map<String, dynamic> json) =>
      StationConnectorModel(
        connectorType: json['connector_type'] as String,
        powerKw: (json['power_kw'] as num?)?.toDouble(),
        quantity: (json['quantity'] as num? ?? 1).toInt(),
        currentType: json['current_type'] as String?,
      );
}

class StationModel {
  final String externalId;
  final String name;
  final String stationType;
  final double latitude;
  final double longitude;
  final String? address;
  final String verificationStatus;
  final String availabilityStatus;
  final List<StationConnectorModel> connectors;
  final List<String> fuelTypes;
  final double? distanceKm;
  final String availabilityDisclaimer;

  const StationModel({
    required this.externalId,
    required this.name,
    required this.stationType,
    required this.latitude,
    required this.longitude,
    this.address,
    required this.verificationStatus,
    required this.availabilityStatus,
    this.connectors = const [],
    this.fuelTypes = const [],
    this.distanceKm,
    required this.availabilityDisclaimer,
  });

  factory StationModel.fromJson(Map<String, dynamic> json) => StationModel(
        externalId: json['external_id'] as String,
        name: json['name'] as String,
        stationType: json['station_type'] as String,
        latitude: (json['latitude'] as num).toDouble(),
        longitude: (json['longitude'] as num).toDouble(),
        address: json['address'] as String?,
        verificationStatus: (json['verification_status'] ?? 'mapped') as String,
        availabilityStatus: (json['availability_status'] ?? 'unknown') as String,
        connectors: (json['connectors'] as List<dynamic>? ?? const [])
            .map((e) => StationConnectorModel.fromJson(e as Map<String, dynamic>))
            .toList(),
        fuelTypes: List<String>.from(json['fuel_types'] ?? const []),
        distanceKm: (json['distance_from_point_km'] as num?)?.toDouble(),
        availabilityDisclaimer: (json['availability_disclaimer'] ??
                'OSM-mapped station; live availability not confirmed.')
            as String,
      );
}

class StopPlanModel {
  final int sequenceOrder;
  final StationModel station;
  final double detourDistanceKm;
  final double detourDurationS;
  final double energyOnArrival;
  final double energyOnDeparture;
  final double replenishAmount;
  final double replenishDurationS;
  final String energyUnit;
  final String reason;
  final Map<String, dynamic> rawJson;

  const StopPlanModel({
    required this.sequenceOrder,
    required this.station,
    required this.detourDistanceKm,
    required this.detourDurationS,
    required this.energyOnArrival,
    required this.energyOnDeparture,
    required this.replenishAmount,
    required this.replenishDurationS,
    required this.energyUnit,
    required this.reason,
    required this.rawJson,
  });

  factory StopPlanModel.fromJson(Map<String, dynamic> json) => StopPlanModel(
        sequenceOrder: (json['sequence_order'] as num).toInt(),
        station: StationModel.fromJson(json['station'] as Map<String, dynamic>),
        detourDistanceKm: (json['detour_distance_km'] as num).toDouble(),
        detourDurationS: (json['detour_duration_s'] as num).toDouble(),
        energyOnArrival: (json['energy_on_arrival'] as num).toDouble(),
        energyOnDeparture: (json['energy_on_departure'] as num).toDouble(),
        replenishAmount: (json['replenish_amount'] as num).toDouble(),
        replenishDurationS: (json['replenish_duration_s'] as num).toDouble(),
        energyUnit: json['energy_unit'] as String,
        reason: json['reason'] as String,
        rawJson: json,
      );
}

class RouteCandidateModel {
  final int routeIndex;
  final String label;
  final double distanceKm;
  final double durationS;
  final double trafficAdjustedDurationS;
  final double estimatedEnergy;
  final String energyUnit;
  final double remainingEnergy;
  final double reserveEnergy;
  final String feasibilityStatus;
  final String trafficStatus;
  final String? trafficDisclaimer;
  final String encodedPolyline;
  final List<StopPlanModel> stops;

  const RouteCandidateModel({
    required this.routeIndex,
    required this.label,
    required this.distanceKm,
    required this.durationS,
    required this.trafficAdjustedDurationS,
    required this.estimatedEnergy,
    required this.energyUnit,
    required this.remainingEnergy,
    required this.reserveEnergy,
    required this.feasibilityStatus,
    required this.trafficStatus,
    this.trafficDisclaimer,
    required this.encodedPolyline,
    this.stops = const [],
  });

  factory RouteCandidateModel.fromJson(Map<String, dynamic> json) =>
      RouteCandidateModel(
        routeIndex: (json['route_index'] as num).toInt(),
        label: json['label'] as String,
        distanceKm: (json['distance_km'] as num).toDouble(),
        durationS: (json['duration_s'] as num).toDouble(),
        trafficAdjustedDurationS:
            (json['traffic_adjusted_duration_s'] as num).toDouble(),
        estimatedEnergy: (json['estimated_energy'] as num).toDouble(),
        energyUnit: json['energy_unit'] as String,
        remainingEnergy: (json['remaining_energy'] as num).toDouble(),
        reserveEnergy: (json['reserve_energy'] as num).toDouble(),
        feasibilityStatus: json['feasibility_status'] as String,
        trafficStatus: json['traffic_status'] as String,
        trafficDisclaimer: json['traffic_disclaimer'] as String?,
        encodedPolyline: (json['encoded_polyline'] ?? '') as String,
        stops: (json['stops'] as List<dynamic>? ?? const [])
            .map((e) => StopPlanModel.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}

class RoutePlanResultModel {
  final GeoPointModel origin;
  final GeoPointModel destination;
  final int selectedRouteIndex;
  final List<RouteCandidateModel> candidates;
  final String trafficStatus;
  final List<String> notes;

  const RoutePlanResultModel({
    required this.origin,
    required this.destination,
    required this.selectedRouteIndex,
    required this.candidates,
    required this.trafficStatus,
    this.notes = const [],
  });

  factory RoutePlanResultModel.fromJson(Map<String, dynamic> json) =>
      RoutePlanResultModel(
        origin: GeoPointModel.fromJson(json['origin'] as Map<String, dynamic>),
        destination:
            GeoPointModel.fromJson(json['destination'] as Map<String, dynamic>),
        selectedRouteIndex: (json['selected_route_index'] as num).toInt(),
        candidates: (json['candidates'] as List<dynamic>)
            .map((e) => RouteCandidateModel.fromJson(e as Map<String, dynamic>))
            .toList(),
        trafficStatus: json['traffic_status'] as String,
        notes: List<String>.from(json['notes'] ?? const []),
      );
}

class TripStateModel {
  final String tripId;
  final String status;
  final GeoPointModel origin;
  final GeoPointModel destination;
  final double startingEnergyLevel;
  final double currentEnergyLevel;
  final double estimatedEnergyConsumed;
  final double? actualEnergyConsumed;
  final double estimatedDistanceKm;
  final double estimatedDurationS;
  final String energyUnit;
  final String encodedPolyline;
  final int rerouteCount;
  final DateTime startedAt;
  final DateTime? endedAt;

  const TripStateModel({
    required this.tripId,
    required this.status,
    required this.origin,
    required this.destination,
    required this.startingEnergyLevel,
    required this.currentEnergyLevel,
    required this.estimatedEnergyConsumed,
    this.actualEnergyConsumed,
    required this.estimatedDistanceKm,
    required this.estimatedDurationS,
    required this.energyUnit,
    required this.encodedPolyline,
    this.rerouteCount = 0,
    required this.startedAt,
    this.endedAt,
  });

  factory TripStateModel.fromJson(Map<String, dynamic> json) => TripStateModel(
        tripId: json['trip_id'].toString(),
        status: json['status'] as String,
        origin: GeoPointModel.fromJson(json['origin'] as Map<String, dynamic>),
        destination:
            GeoPointModel.fromJson(json['destination'] as Map<String, dynamic>),
        startingEnergyLevel: (json['starting_energy_level'] as num).toDouble(),
        currentEnergyLevel: (json['current_energy_level'] as num).toDouble(),
        estimatedEnergyConsumed:
            (json['estimated_energy_consumed'] as num).toDouble(),
        actualEnergyConsumed:
            (json['actual_energy_consumed'] as num?)?.toDouble(),
        estimatedDistanceKm: (json['estimated_distance_km'] as num).toDouble(),
        estimatedDurationS: (json['estimated_duration_s'] as num).toDouble(),
        energyUnit: json['energy_unit'] as String,
        encodedPolyline: (json['encoded_polyline'] ?? '') as String,
        rerouteCount: (json['reroute_count'] as num? ?? 0).toInt(),
        startedAt: DateTime.parse(json['started_at'] as String),
        endedAt: json['ended_at'] != null
            ? DateTime.parse(json['ended_at'] as String)
            : null,
      );
}
