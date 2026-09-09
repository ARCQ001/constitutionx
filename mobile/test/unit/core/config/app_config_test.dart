// Configuration tests — section 39 (REQ-ENV-001, REQ-ENV-003), REQ-SEC-009.

import 'package:constitutionx/core/config/app_config.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('AppEnvironment.parse', () {
    test('accepts every declared environment', () {
      expect(AppEnvironment.parse('development'), AppEnvironment.development);
      expect(AppEnvironment.parse('staging'), AppEnvironment.staging);
      expect(AppEnvironment.parse('production'), AppEnvironment.production);
    });

    test('rejects an unknown environment rather than defaulting', () {
      expect(() => AppEnvironment.parse('prod'), throwsArgumentError);
      expect(() => AppEnvironment.parse(''), throwsArgumentError);
    });
  });

  group('AppConfig', () {
    test('exposes the base url and environment it was built with', () {
      const config = AppConfig(
        apiBaseUrl: 'https://api.example.test',
        environment: AppEnvironment.staging,
      );

      expect(config.apiBaseUrl, 'https://api.example.test');
      expect(config.environment, AppEnvironment.staging);
      expect(config.isProduction, isFalse);
    });

    test('flags a production build', () {
      const config = AppConfig(
        apiBaseUrl: 'https://api.example.test',
        environment: AppEnvironment.production,
      );

      expect(config.isProduction, isTrue);
    });

    test('fromEnvironment fails when API_BASE_URL was not defined', () {
      // No --dart-define is supplied by `flutter test`, so this exercises the
      // fail-fast path: a build without configuration must not start.
      expect(AppConfig.fromEnvironment, throwsArgumentError);
    });
  });

  group('AppConfig.resolve', () {
    AppConfig resolve(String url, [String env = 'development']) =>
        AppConfig.resolve(rawBaseUrl: url, rawEnvironment: env);

    test('accepts an absolute https url', () {
      expect(
        resolve('https://api.example.test').apiBaseUrl,
        'https://api.example.test',
      );
    });

    test('accepts http in development only', () {
      expect(
        resolve('http://10.0.2.2:8000').apiBaseUrl,
        'http://10.0.2.2:8000',
      );
    });

    test('rejects http in staging and production (REQ-SEC-009)', () {
      expect(
        () => resolve('http://api.example.test', 'staging'),
        throwsArgumentError,
      );
      expect(
        () => resolve('http://api.example.test', 'production'),
        throwsArgumentError,
      );
    });

    test('rejects an empty url rather than falling back to a default', () {
      expect(() => resolve(''), throwsArgumentError);
    });

    test('rejects a relative or non-http url', () {
      expect(() => resolve('/api/v1'), throwsArgumentError);
      expect(() => resolve('ftp://api.example.test'), throwsArgumentError);
      expect(() => resolve('not a url'), throwsArgumentError);
    });

    test('rejects a trailing slash so paths cannot double up', () {
      expect(() => resolve('https://api.example.test/'), throwsArgumentError);
    });

    test('rejects an unknown environment', () {
      expect(
        () => resolve('https://api.example.test', 'prod'),
        throwsArgumentError,
      );
    });
  });
}
