import 'package:flutter/material.dart';

class AppConfig {
  const AppConfig._();

  /// Base URL for the FastAPI backend. Override via --dart-define=API_BASE_URL=...
  /// Android emulator default maps host localhost to 10.0.2.2.
  /// Physical device: pass `--dart-define=API_BASE_URL=http://<YOUR_LAN_IP>:8000`
  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8000',
  );

  static const String apiV1Prefix = '/api/v1';

  /// Override both themes at once if using a custom self-hosted PMTiles style URL.
  static const String mapStyleOverride = String.fromEnvironment('MAP_STYLE_URL');

  /// Real street-level vector tile styles (OpenFreeMap, no API key required).
  static const String darkMapStyleUrl = String.fromEnvironment(
    'MAP_STYLE_DARK_URL',
    defaultValue: 'https://tiles.openfreemap.org/styles/dark',
  );

  static const String lightMapStyleUrl = String.fromEnvironment(
    'MAP_STYLE_LIGHT_URL',
    defaultValue: 'https://tiles.openfreemap.org/styles/liberty',
  );

  static String mapStyleForBrightness(Brightness brightness) {
    if (mapStyleOverride.isNotEmpty) return mapStyleOverride;
    return brightness == Brightness.dark ? darkMapStyleUrl : lightMapStyleUrl;
  }

  /// Default map focus center (Shivajinagar, Pune)
  static const double defaultLat = 18.5308;
  static const double defaultLon = 73.8475;
  static const double defaultZoom = 12.6;
}
