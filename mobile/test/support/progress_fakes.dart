// A progress repository with nothing recorded, for screens tested in isolation.
//
// Article and Learn module screens show the progress panel, which reads the
// caller's progress. Tests of those screens that are not about progress give
// it this: no items, no XP, and no event ever sent.

import 'package:constitutionx/features/progress/application/progress_controller.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:constitutionx/features/progress/domain/progress_repository.dart';
import 'package:dio/dio.dart';
import 'package:flutter_riverpod/misc.dart';

class EmptyProgressRepository implements ProgressRepository {
  const EmptyProgressRepository();

  @override
  Future<ProgressPage> fetchProgress({
    int page = 1,
    int pageSize = 100,
    CancelToken? cancelToken,
  }) async => ProgressPage(items: const [], page: page, hasNext: false);

  @override
  Future<GamificationSummary> fetchSummary({CancelToken? cancelToken}) async =>
      const GamificationSummary(xpTotal: 0, streakDays: 0);

  @override
  Future<SendOutcome> sendEvent({
    required String key,
    required String payload,
    required String owner,
  }) => throw StateError('no event is sent in this test');
}

/// Overrides that give a screen an empty progress record.
final List<Override> noProgress = [
  progressRepositoryProvider.overrideWithValue(const EmptyProgressRepository()),
];

/// [log] without the progress panel's own reads (`GET /progress`, `GET
/// /gamification/summary`), for tests whose subject is another request flow.
List<String> withoutProgressReads(List<String> log) => [
  for (final line in log)
    if (!line.startsWith('GET /progress ') &&
        !line.startsWith('GET /gamification/summary '))
      line,
];

/// Whether [log] shows the progress panel read the caller's progress.
bool readProgress(List<String> log) =>
    log.any((line) => line.startsWith('GET /progress ')) &&
    log.any((line) => line.startsWith('GET /gamification/summary '));
