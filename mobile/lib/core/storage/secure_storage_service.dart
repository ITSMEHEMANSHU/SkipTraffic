import 'package:flutter_secure_storage/flutter_secure_storage.dart';

class SecureStorageService {
  static const _accessTokenKey = 'supabase_access_token';
  static const _userEmailKey = 'user_email';
  static const _themeModeKey = 'theme_mode';
  static const _selectedVehicleIdKey = 'selected_vehicle_id';

  final FlutterSecureStorage _storage;

  SecureStorageService({FlutterSecureStorage? storage})
      : _storage = storage ?? const FlutterSecureStorage();

  Future<void> saveAccessToken(String token) =>
      _storage.write(key: _accessTokenKey, value: token);

  Future<String?> getAccessToken() => _storage.read(key: _accessTokenKey);

  Future<void> saveUserEmail(String email) =>
      _storage.write(key: _userEmailKey, value: email);

  Future<String?> getUserEmail() => _storage.read(key: _userEmailKey);

  Future<void> saveThemeMode(String mode) =>
      _storage.write(key: _themeModeKey, value: mode);

  Future<String?> getThemeMode() => _storage.read(key: _themeModeKey);

  Future<void> saveSelectedVehicleId(String id) =>
      _storage.write(key: _selectedVehicleIdKey, value: id);

  Future<String?> getSelectedVehicleId() => _storage.read(key: _selectedVehicleIdKey);

  Future<void> clearSession() async {
    await _storage.delete(key: _accessTokenKey);
    await _storage.delete(key: _userEmailKey);
  }
}
