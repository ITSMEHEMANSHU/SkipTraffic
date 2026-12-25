import 'dart:math' as math;

class LatLngPoint {
  final double lat;
  final double lon;

  const LatLngPoint(this.lat, this.lon);
}

/// Decodes Valhalla polyline6 strings into latitude/longitude coordinate pairs.
List<LatLngPoint> decodePolyline6(String encoded, {int precision = 6}) {
  if (encoded.isEmpty) return const [];
  final inv = 1.0 / math.pow(10, precision);
  final coords = <LatLngPoint>[];
  var index = 0;
  var lat = 0;
  var lon = 0;

  while (index < encoded.length) {
    var shift = 0;
    var result = 0;
    int byte;
    do {
      byte = encoded.codeUnitAt(index++) - 63;
      result |= (byte & 0x1F) << shift;
      shift += 5;
    } while (byte >= 0x20 && index < encoded.length);
    lat += (result & 1) != 0 ? ~(result >> 1) : (result >> 1);

    if (index >= encoded.length) break;
    shift = 0;
    result = 0;
    do {
      byte = encoded.codeUnitAt(index++) - 63;
      result |= (byte & 0x1F) << shift;
      shift += 5;
    } while (byte >= 0x20 && index < encoded.length);
    lon += (result & 1) != 0 ? ~(result >> 1) : (result >> 1);

    coords.add(LatLngPoint(lat * inv, lon * inv));
  }
  return coords;
}
