/// Compile-time application configuration — section 39 (REQ-ENV-001).
///
/// Flutter holds configuration only: the API base URL, the environment name and
/// feature flags. It never holds an LLM, vector-database, object-storage or
/// database credential (REQ-FE-008, REQ-AGT-004) — the boundary check in CI
/// enforces that no such provider is even named in Dart source (REQ-AI-004).
/// Every value here is supplied with `--dart-define` at build time, so a release
/// build cannot silently inherit a developer's endpoint (REQ-ENV-003).
library;

/// The deployment environment this build targets — section 39.
enum AppEnvironment {
  development,
  staging,
  production;

  static AppEnvironment parse(String raw) {
    for (final value in AppEnvironment.values) {
      if (value.name == raw) return value;
    }
    throw ArgumentError.value(
      raw,
      'APP_ENV',
      'must be one of ${AppEnvironment.values.map((e) => e.name).join(', ')}',
    );
  }
}

/// Resolved, validated configuration for this build.
class AppConfig {
  const AppConfig({required this.apiBaseUrl, required this.environment});

  /// Reads the values baked in by `--dart-define`.
  ///
  /// Throws [ArgumentError] when a value is missing or malformed, so a
  /// misconfigured build fails immediately rather than at the first request
  /// (the client-side counterpart of REQ-ENV-004).
  factory AppConfig.fromEnvironment() => AppConfig.resolve(
    rawBaseUrl: const String.fromEnvironment('API_BASE_URL'),
    rawEnvironment: const String.fromEnvironment(
      'APP_ENV',
      defaultValue: 'development',
    ),
  );

  /// Validates raw configuration strings into a usable [AppConfig].
  ///
  /// Separated from [AppConfig.fromEnvironment] because `--dart-define` values
  /// are compile-time constants: this is the seam where the validation rules
  /// can actually be exercised by tests.
  factory AppConfig.resolve({
    required String rawBaseUrl,
    required String rawEnvironment,
  }) {
    final environment = AppEnvironment.parse(rawEnvironment);
    return AppConfig(
      apiBaseUrl: _requireApiBaseUrl(rawBaseUrl, environment),
      environment: environment,
    );
  }

  /// Absolute base URL of the ConstitutionX API, without a trailing slash.
  final String apiBaseUrl;

  /// Which environment this build talks to.
  final AppEnvironment environment;

  bool get isProduction => environment == AppEnvironment.production;

  static String _requireApiBaseUrl(String raw, AppEnvironment environment) {
    if (raw.isEmpty) {
      throw ArgumentError.value(
        raw,
        'API_BASE_URL',
        'must be provided with --dart-define',
      );
    }
    final uri = Uri.tryParse(raw);
    if (uri == null ||
        !uri.isAbsolute ||
        (uri.scheme != 'http' && uri.scheme != 'https')) {
      throw ArgumentError.value(
        raw,
        'API_BASE_URL',
        'must be an absolute http or https URL',
      );
    }
    // REQ-SEC-009: staging and production traffic is encrypted. Plain http is
    // a development affordance and must never survive into a shipped build.
    if (environment != AppEnvironment.development && uri.scheme != 'https') {
      throw ArgumentError.value(
        raw,
        'API_BASE_URL',
        'must use https in ${environment.name}',
      );
    }
    if (raw.endsWith('/')) {
      throw ArgumentError.value(
        raw,
        'API_BASE_URL',
        'must not end with a slash',
      );
    }
    return raw;
  }
}
