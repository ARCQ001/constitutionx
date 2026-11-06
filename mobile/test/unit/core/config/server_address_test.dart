// The saved LAN server address: plain http only to loopback or private-network hosts.

import 'package:constitutionx/core/config/app_config.dart';
import 'package:constitutionx/core/config/server_address.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('a LAN address is normalised', () {
    expect(
      validateServerAddress('192.168.1.5:8000'),
      'http://192.168.1.5:8000',
    );
    expect(
      validateServerAddress(' http://10.0.0.7:8000/ '),
      'http://10.0.0.7:8000',
    );
    expect(
      validateServerAddress('http://172.20.1.2:8000'),
      'http://172.20.1.2:8000',
    );
  });

  test('plain http to a public host, a path or garbage is refused', () {
    for (final bad in [
      'http://example.com:8000',
      'http://8.8.8.8',
      'http://192.168.1.5:8000/api',
      'ftp://192.168.1.5',
      '',
    ]) {
      expect(
        () => validateServerAddress(bad),
        throwsFormatException,
        reason: bad,
      );
    }
    expect(validateServerAddress('https://example.com'), 'https://example.com');
  });

  test('private ranges are recognised exactly', () {
    expect(isLocalHost('172.15.0.1'), isFalse);
    expect(isLocalHost('172.31.255.1'), isTrue);
    expect(isLocalHost('192.169.0.1'), isFalse);
    expect(isLocalHost('10.0.2.2'), isTrue);
  });

  test('a saved address applies only to development builds', () async {
    const prod = AppConfig(
      apiBaseUrl: 'https://api.example.com',
      environment: AppEnvironment.production,
    );
    expect(
      await withSavedServer(prod, const _Saved('http://192.168.1.5:8000')),
      same(prod),
    );
    const dev = AppConfig(
      apiBaseUrl: 'http://127.0.0.1:8000',
      environment: AppEnvironment.development,
    );
    expect(
      (await withSavedServer(
        dev,
        const _Saved('http://192.168.1.5:8000'),
      )).apiBaseUrl,
      'http://192.168.1.5:8000',
    );
    expect(
      (await withSavedServer(dev, const _Saved('http://8.8.8.8'))).apiBaseUrl,
      'http://127.0.0.1:8000',
    );
  });
}

class _Saved extends ServerAddressStore {
  const _Saved(this.value);
  final String value;
  @override
  Future<String?> read() async => value;
}
