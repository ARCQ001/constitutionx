/// The saved server address for local same-Wi-Fi (LAN) use — development builds only.
///
/// A development (local) APK is built with a default `API_BASE_URL`. On a phone on the same
/// Wi-Fi as the laptop, the user saves the laptop's address here instead of rebuilding when the
/// laptop's IP changes. It applies from the next app start. Plain `http` is accepted only for
/// a loopback or private-network host (10/8, 172.16/12, 192.168/16, 127/8, the emulator's
/// 10.0.2.2, or a `.local` name); staging and production builds ignore any saved address.
library;

import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'app_config.dart';

const _key = 'cx_server_address';

/// The normalised address, or throws [FormatException] with a message for the user.
String validateServerAddress(String raw) {
  var text = raw.trim();
  if (text.isEmpty) throw const FormatException('Enter the laptop address.');
  if (!text.contains('://')) text = 'http://$text';
  while (text.endsWith('/')) {
    text = text.substring(0, text.length - 1);
  }
  final uri = Uri.tryParse(text);
  if (uri == null ||
      !uri.isAbsolute ||
      uri.host.isEmpty ||
      (uri.scheme != 'http' && uri.scheme != 'https')) {
    throw const FormatException(
      'Use the form http://192.168.1.5:8000 (the address the launcher shows).',
    );
  }
  if (uri.path.isNotEmpty || uri.hasQuery || uri.hasFragment) {
    throw const FormatException(
      'Give only the address and port, without a path.',
    );
  }
  if (uri.scheme == 'http' && !isLocalHost(uri.host)) {
    throw const FormatException(
      'Plain http is allowed only for a laptop on this Wi-Fi '
      '(a private address such as 192.168.x.x or 10.x.x.x).',
    );
  }
  return text;
}

/// A loopback or private-network host: the only hosts plain http may reach.
bool isLocalHost(String host) {
  if (host == 'localhost' || host == '10.0.2.2' || host.endsWith('.local')) {
    return true;
  }
  final parts = host.split('.');
  if (parts.length != 4) return false;
  final octets = parts.map(int.tryParse).toList();
  if (octets.any((o) => o == null || o < 0 || o > 255)) return false;
  final a = octets[0]!, b = octets[1]!;
  return a == 10 ||
      a == 127 ||
      (a == 192 && b == 168) ||
      (a == 172 && b >= 16 && b <= 31);
}

class ServerAddressStore {
  const ServerAddressStore([this._storage = const FlutterSecureStorage()]);

  final FlutterSecureStorage _storage;

  Future<String?> read() async {
    try {
      return await _storage.read(key: _key);
    } on Exception {
      return null;
    }
  }

  Future<void> write(String address) =>
      _storage.write(key: _key, value: validateServerAddress(address));

  Future<void> clear() => _storage.delete(key: _key);
}

/// [base], or the saved address in a development build when one is saved and valid.
Future<AppConfig> withSavedServer(
  AppConfig base, [
  ServerAddressStore store = const ServerAddressStore(),
]) async {
  if (base.environment != AppEnvironment.development) return base;
  final saved = await store.read();
  if (saved == null) return base;
  try {
    return AppConfig(
      apiBaseUrl: validateServerAddress(saved),
      environment: base.environment,
    );
  } on FormatException {
    return base;
  }
}

/// Whether the ConstitutionX API answers at [address] (its liveness check), within 5 s.
Future<bool> serverAnswers(String address) async {
  final dio = Dio(
    BaseOptions(
      connectTimeout: const Duration(seconds: 5),
      receiveTimeout: const Duration(seconds: 5),
    ),
  );
  try {
    final response = await dio.get<Object?>('$address/api/v1/health/live');
    return response.statusCode == 200;
  } on DioException {
    return false;
  } finally {
    dio.close();
  }
}
