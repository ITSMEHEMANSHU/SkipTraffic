import 'package:geolocator/geolocator.dart';

class LocationResult {
  final double lat;
  final double lon;
  final double? speedKmh;
  final bool isFallback;
  final String? notice;

  const LocationResult({
    required this.lat,
    required this.lon,
    this.speedKmh,
    this.isFallback = false,
    this.notice,
  });
}

class LocationService {
  Future<LocationResult> getCurrentLocation() async {
    final serviceEnabled = await Geolocator.isLocationServiceEnabled();
    if (!serviceEnabled) {
      throw Exception('Location services are disabled on this device.');
    }

    var permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied) {
      permission = await Geolocator.requestPermission();
    }
    if (permission == LocationPermission.denied) {
      throw Exception('Location permission denied. Enable location to plan routes.');
    }
    if (permission == LocationPermission.deniedForever) {
      throw Exception(
        'Location permission permanently denied. Enable it in Android app settings.',
      );
    }

    final pos = await Geolocator.getCurrentPosition(
      locationSettings: const LocationSettings(
        accuracy: LocationAccuracy.high,
        timeLimit: Duration(seconds: 12),
      ),
    );
    return LocationResult(
      lat: pos.latitude,
      lon: pos.longitude,
      speedKmh: pos.speed >= 0 ? pos.speed * 3.6 : null,
    );
  }

  Stream<Position> positionStream({int distanceFilterMeters = 25}) {
    return Geolocator.getPositionStream(
      locationSettings: LocationSettings(
        accuracy: LocationAccuracy.high,
        distanceFilter: distanceFilterMeters,
      ),
    );
  }
}
