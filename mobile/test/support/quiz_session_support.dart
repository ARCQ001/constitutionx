// The real quiz session controller and submission store over a real SQLite
// file, for quiz session tests. The repository is scripted, the owner and the
// clock are fields the test moves, and a "restart" closes the database, opens
// the same file again and builds a new container.

import 'package:constitutionx/core/cache/app_database.dart';
import 'package:constitutionx/core/cache/database_provider.dart';
import 'package:constitutionx/core/security/session_owner.dart';
import 'package:constitutionx/features/progress/application/progress_controller.dart';
import 'package:constitutionx/features/quiz/application/quiz_list_controller.dart';
import 'package:constitutionx/features/quiz/application/quiz_session_controller.dart';
import 'package:constitutionx/features/quiz/domain/quiz.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'progress_queue_support.dart';
import 'quiz_support.dart';

class QuizSessionApp {
  QuizSessionApp(this.db, this.repository) {
    addTearDown(container.dispose);
  }

  final AppDatabase db;
  final ScriptedQuizRepository repository;
  final progress = ScriptedProgressRepository();
  String? owner = 'user-a';

  /// The app's clock: moved by the test, never read from the system.
  DateTime now = DateTime.utc(2026, 10, 12, 9);

  late final container = ProviderContainer(
    overrides: [
      appDatabaseProvider.overrideWithValue(db),
      quizRepositoryProvider.overrideWithValue(repository),
      progressRepositoryProvider.overrideWithValue(progress),
      sessionOwnerProvider.overrideWithValue(() => owner),
      quizClockProvider.overrideWithValue(() => now),
    ],
  );

  QuizSessionController get session =>
      container.read(quizSessionControllerProvider('quiz-1').notifier);

  QuizSessionState get state =>
      container.read(quizSessionControllerProvider('quiz-1'));

  Future<void> open() async {
    container.listen(quizSessionControllerProvider('quiz-1'), (_, _) {});
    await session.load();
  }

  void answerAll() {
    session
      ..choose('q-1', const OptionsChoice({'b'}))
      ..choose('q-2', const BooleanChoice(false));
  }
}

Future<QuizSessionApp> openQuizSession({
  ScratchDatabase? scratch,
  ScriptedQuizRepository? repo,
  DateTime? now,
}) async {
  final file = scratch ?? ScratchDatabase.create();
  final db = file.open();
  addTearDown(db.close);
  final app = QuizSessionApp(db, repo ?? ScriptedQuizRepository());
  if (now != null) app.now = now;
  await app.open();
  return app;
}
