/// The app's one local database, provided — section 8.1 (Drift).
///
/// Opened by `main.dart`'s bootstrap and supplied by override, like the
/// configuration; read before that it fails loudly. Tests supply a database of
/// their own (in memory, or a scratch file).
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'app_database.dart';

final appDatabaseProvider = Provider<AppDatabase>(
  (ref) => throw StateError('appDatabaseProvider has not been overridden'),
);

/// The clock local bookkeeping uses (queue backoff, event times).
final localClockProvider = Provider<DateTime Function()>((ref) => DateTime.now);
