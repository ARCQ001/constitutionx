// The Quiz API contract over the real client stack — section 22 (REQ-QZ-001,
// REQ-QZ-005); spec v3.4 REQ-QZ-006, §11 `GivenAnswer`; ADR 0014.

import 'dart:convert';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/core/security/session_signal.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:constitutionx/features/quiz/data/quiz_wire.dart';
import 'package:constitutionx/features/quiz/data/remote_quiz_repository.dart';
import 'package:constitutionx/features/quiz/domain/quiz.dart';
import 'package:constitutionx/features/quiz/domain/quiz_repository.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';
import '../../../support/fake_token_store.dart';
import '../../../support/quiz_support.dart';

Future<(RemoteQuizRepository, FakeApiAdapter)> _repository({
  String owner = 'user-a',
}) async {
  final api = FakeApiAdapter();
  final session = ActiveSession(
    FakeTokenStore(stored: sessionOf(jwtFor(owner), 'refresh-1')),
  );
  await session.restore();
  return (
    RemoteQuizRepository(
      buildApiClient(
        config: fakeConfig,
        session: session,
        signal: SessionSignal(),
        debugLogging: false,
        adapter: api,
      ),
    ),
    api,
  );
}

Map<String, Object?> _detail({String type = 'mcq'}) => {
  'data': {
    'id': 'quiz-1',
    'title': 'Fixture quiz',
    'topic': null,
    'difficulty': null,
    'version': fixtureVersion,
    'source': null,
    'questions': [
      {
        'id': 'q-1',
        'question_type': type,
        'prompt': 'Fixture question one?',
        'options': [
          {'id': 'a', 'text': 'Fixture option a'},
        ],
        'difficulty': null,
        // Never sent before submission; if it were, it would not be read.
        'correct_answer': {
          'option_ids': ['a'],
        },
        'explanation': 'Fixture secret explanation',
      },
    ],
  },
  'meta': <String, Object?>{},
};

Map<String, Object?> _attempt({bool replayed = false, bool history = true}) => {
  'data': {
    'id': 'attempt-1',
    'quiz_id': 'quiz-1',
    'score': 66.67,
    'total': 3,
    'correct': 2,
    'submitted_at': '2026-10-12T09:30:00Z',
    'xp_awarded': 14,
    'history_available': history,
    'answers': [
      {
        'question_id': 'q-1',
        'given_answer': history
            ? {
                'option_ids': ['a'],
              }
            : null,
        'is_correct': true,
        'correct_answer': history
            ? {
                'option_ids': ['a'],
              }
            : null,
        'explanation': history ? 'Fixture explanation' : null,
      },
    ],
  },
  'meta': {'replayed': replayed},
};

const _body = '{"version":"x","answers":[]}';

void main() {
  test('a quiz is read without its answers', () async {
    final (repo, api) = await _repository();
    api.on('GET', quizPath('quiz-1'), (_) => json(200, _detail()));

    final quiz = await repo.fetchQuiz('quiz-1');

    expect(quiz.version, fixtureVersion);
    final question = quiz.questions.single;
    expect(
      (question.type, question.options.single.text),
      (QuestionType.mcq, 'Fixture option a'),
    );
    // The model has no field that could carry a key or an explanation.
    expect(question.toString(), isNot(contains('secret')));
  });

  test('a question type this app cannot grade is refused, not shown', () async {
    final (repo, api) = await _repository();
    api.on(
      'GET',
      quizPath('quiz-1'),
      (_) => json(200, _detail(type: 'article_match')),
    );

    expect(
      repo.fetchQuiz('quiz-1'),
      throwsA(const AppError(AppErrorCode.internal)),
    );
  });

  test('an attempt is posted with its key and exact body; 201 and a replayed '
      '200 are both graded', () async {
    final (repo, api) = await _repository();
    api.on('POST', attemptsPath('quiz-1'), (_) => json(201, _attempt()));

    final fresh = await repo.submit(
      quizId: 'quiz-1',
      key: 'key-0000-0001',
      payload: _body,
      owner: 'user-a',
    );

    final request = api.requests.single;
    expect(
      (request.headers['Idempotency-Key'], request.data),
      ('key-0000-0001', _body),
    );
    final graded = fresh as SubmitGraded;
    expect(
      (graded.replayed, graded.result.score, graded.result.xpAwarded),
      (false, 66.67, 14),
    );
    expect(graded.result.answers.single.given, const OptionsChoice({'a'}));

    api.on(
      'POST',
      attemptsPath('quiz-1'),
      (_) => json(200, _attempt(replayed: true)),
    );
    final again = await repo.submit(
      quizId: 'quiz-1',
      key: 'key-0000-0001',
      payload: _body,
      owner: 'user-a',
    );
    expect((again as SubmitGraded).replayed, isTrue);
  });

  test('a legacy attempt decodes with its details unavailable', () async {
    final (repo, api) = await _repository();
    api.on(
      'POST',
      attemptsPath('quiz-1'),
      (_) => json(200, _attempt(replayed: true, history: false)),
    );

    final outcome = await repo.submit(
      quizId: 'quiz-1',
      key: 'k-legacy-01',
      payload: _body,
      owner: 'user-a',
    );

    final result = (outcome as SubmitGraded).result;
    expect(result.historyAvailable, isFalse);
    final answer = result.answers.single;
    expect(
      (answer.given, answer.correct, answer.explanation),
      (null, null, null),
    );
  });

  test(
    'conflicts and validation are refused; offline and 5xx are uncertain',
    () async {
      final (repo, api) = await _repository();
      Future<SubmitOutcome> send() => repo.submit(
        quizId: 'quiz-1',
        key: 'key-0000-0001',
        payload: _body,
        owner: 'user-a',
      );
      for (final (status, code, expected) in [
        (409, 'CONFLICT_QUIZ_CHANGED', AppErrorCode.quizChanged),
        (
          409,
          'CONFLICT_IDEMPOTENCY_KEY_REUSED',
          AppErrorCode.idempotencyKeyReused,
        ),
        (400, 'VALIDATION_FAILED', AppErrorCode.validationFailed),
        (404, 'RESOURCE_NOT_FOUND', AppErrorCode.notFound),
      ]) {
        api.on(
          'POST',
          attemptsPath('quiz-1'),
          (_) => json(status, envelope(code)),
        );
        expect((await send() as SubmitRefused).error, AppError(expected));
      }
      api.on('POST', attemptsPath('quiz-1'), offline);
      expect(await send(), isA<SubmitUncertain>());
      api.on(
        'POST',
        attemptsPath('quiz-1'),
        (_) => json(429, envelope('RATE_LIMITED')),
      );
      expect(
        (await send() as SubmitUncertain).retryAfter,
        const Duration(seconds: 60),
        reason: 'a 429 without Retry-After still waits',
      );
    },
  );

  test("an attempt owned by another user is never sent", () async {
    final (repo, api) = await _repository(owner: 'user-b');

    final outcome = await repo.submit(
      quizId: 'quiz-1',
      key: 'key-0000-0001',
      payload: _body,
      owner: 'user-a',
    );

    expect(outcome, isA<SubmitSessionEnded>());
    expect(api.requests, isEmpty);
  });

  test('the stored body is canonical, and a restored body gives back the '
      'same choices', () {
    final one = submissionPayload(fixtureVersion, {
      'q-2': const BooleanChoice(true),
      'q-1': const OptionsChoice({'b', 'a'}),
    });
    final two = submissionPayload(fixtureVersion, {
      'q-1': const OptionsChoice({'a', 'b'}),
      'q-2': const BooleanChoice(true),
    });

    expect(one, two);
    expect(jsonDecode(one), {
      'version': fixtureVersion,
      'answers': [
        {
          'question_id': 'q-1',
          'option_ids': ['a', 'b'],
        },
        {'question_id': 'q-2', 'boolean': true},
      ],
    });
    expect(choicesOf(one), {
      'q-1': const OptionsChoice({'a', 'b'}),
      'q-2': const BooleanChoice(true),
    });
  });
}
