// Real local databases and a scripted progress repository for queue tests.
//
// `scratchDatabase` opens a real SQLite file in a fresh temporary directory
// (deleted when the test ends), so a test can close it and open it again as an
// app restart would. `ScriptedProgressRepository` answers each send with the
// next scripted outcome, records exactly what was sent, and can hold a send
// open until the test releases it.

import 'dart:async';
import 'dart:io';

import 'package:constitutionx/core/cache/app_database.dart';
import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:constitutionx/features/progress/domain/progress_repository.dart';
import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show DatabaseConnection;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

/// A real SQLite database file in a scratch directory, and how to reopen it.
class ScratchDatabase {
  ScratchDatabase._(this.file);

  final File file;

  static ScratchDatabase create() {
    final dir = Directory.systemTemp.createTempSync('cx_queue_test_');
    addTearDown(() {
      if (dir.existsSync()) dir.deleteSync(recursive: true);
    });
    return ScratchDatabase._(File('${dir.path}/app.sqlite'));
  }

  /// Opens the file (a new process would see exactly this).
  AppDatabase open() => AppDatabase(
    DatabaseConnection(NativeDatabase(file), closeStreamsSynchronously: true),
  );
}

/// One send, as the repository received it.
typedef Sent = ({String key, String payload, String owner});

class ScriptedProgressRepository implements ProgressRepository {
  final sent = <Sent>[];
  final outcomes = <SendOutcome>[];
  Completer<void>? gate;
  int inFlight = 0;
  int maxInFlight = 0;
  GamificationSummary summary = const GamificationSummary(
    xpTotal: 0,
    streakDays: 0,
  );
  final summaries = <Completer<GamificationSummary>>[];
  List<ProgressItem> items = const [];

  @override
  Future<SendOutcome> sendEvent({
    required String key,
    required String payload,
    required String owner,
  }) async {
    sent.add((key: key, payload: payload, owner: owner));
    inFlight++;
    if (inFlight > maxInFlight) maxInFlight = inFlight;
    try {
      final hold = gate;
      if (hold != null) await hold.future;
      return outcomes.isEmpty ? confirmed(key) : outcomes.removeAt(0);
    } finally {
      inFlight--;
    }
  }

  @override
  Future<GamificationSummary> fetchSummary({CancelToken? cancelToken}) {
    if (summaries.isNotEmpty) return summaries.removeAt(0).future;
    return Future.value(summary);
  }

  @override
  Future<ProgressPage> fetchProgress({
    int page = 1,
    int pageSize = 100,
    CancelToken? cancelToken,
  }) async => ProgressPage(items: items, page: page, hasNext: false);
}

const articleA = ContentKey(ProgressContent.article, 'article-a');
const articleB = ContentKey(ProgressContent.article, 'article-b');
const moduleOne = ContentKey(ProgressContent.learnModule, 'module-1');

/// A confirmed answer for [key]'s event: completed, earning [xp].
SendConfirmed confirmed(
  String key, {
  ContentKey item = articleA,
  int xp = 5,
  bool replayed = false,
  ProgressStatus status = ProgressStatus.completed,
}) => SendConfirmed(
  ProgressEventResult(
    item: ProgressItem(key: item, status: status),
    xpAwarded: xp,
    replayed: replayed,
  ),
);

const offlineOutcome = SendTransient(AppError(AppErrorCode.offline));
