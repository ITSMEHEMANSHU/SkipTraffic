import 'package:dio/dio.dart';

import '../../config/app_config.dart';
import '../errors/api_exception.dart';
import '../storage/secure_storage_service.dart';

Dio createApiDio(SecureStorageService storage) {
  final dio = Dio(
    BaseOptions(
      baseUrl: AppConfig.apiBaseUrl,
      connectTimeout: const Duration(seconds: 12),
      receiveTimeout: const Duration(seconds: 25),
      sendTimeout: const Duration(seconds: 15),
      headers: const {'Content-Type': 'application/json'},
    ),
  );

  dio.interceptors.add(
    InterceptorsWrapper(
      onRequest: (options, handler) async {
        final token = await storage.getAccessToken();
        if (token != null && token.isNotEmpty) {
          options.headers['Authorization'] = 'Bearer $token';
        }
        handler.next(options);
      },
      onError: (err, handler) {
        final data = err.response?.data;
        if (data is Map<String, dynamic> && data.containsKey('message')) {
          handler.reject(
            DioException(
              requestOptions: err.requestOptions,
              response: err.response,
              type: err.type,
              error: ApiException(
                code: (data['code'] ?? 'api_error').toString(),
                message: data['message'].toString(),
                statusCode: err.response?.statusCode,
              ),
            ),
          );
          return;
        }
        handler.next(err);
      },
    ),
  );

  return dio;
}
