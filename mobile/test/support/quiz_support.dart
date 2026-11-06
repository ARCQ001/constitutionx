// A scripted quiz repository and fixture quizzes for quiz tests.
//
// Every prompt, option and explanation is a visible fixture string; nothing is
// real quiz content.

import 'dart:async';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/quiz/domain/quiz.dart';
import 'package:constitutionx/features/quiz/domain/quiz_repository.dart';
import 'package:dio/dio.dart';

const fixtureVersion =
    'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';

const fixtureQuiz = QuizDetail(
  id: 'quiz-1',
  title: 'Fixture quiz',
  topic: 'Fixture topic',
  version: fixtureVersion,
  questions: [
    QuizQuestion(
      id: 'q-1',
      type: QuestionType.mcq,
      prompt: 'Fixture question one?',
      options: [
        QuestionOption(id: 'a', text: 'Fixture option a'),
        QuestionOption(id: 'b', text: 'Fixture option b'),
      ],
    ),
    QuizQuestion(
      id: 'q-2',
      type: QuestionType.trueFalse,
      prompt: 'Fixture question two?',
      options: [],
    ),
  ],
);

QuizAttemptResult fixtureResult({int xp = 12, bool history = true}) =>
    QuizAttemptResult(
      attemptId: 'attempt-1',
      quizId: 'quiz-1',
      score: 50,
      correct: 1,
      total: 2,
      xpAwarded: xp,
      historyAvailable: history,
      answers: history
          ? const [
              AnswerResult(
                questionId: 'q-1',
                isCorrect: true,
                given: OptionsChoice({'b'}),
                correct: OptionsChoice({'b'}),
                explanation: 'Fixture explanation one',
              ),
              AnswerResult(
                questionId: 'q-2',
                isCorrect: false,
                given: BooleanChoice(false),
                correct: BooleanChoice(true),
                explanation: 'Fixture explanation two',
              ),
            ]
          : const [
              AnswerResult(questionId: 'q-1', isCorrect: true),
              AnswerResult(questionId: 'q-2', isCorrect: false),
            ],
    );

typedef SentAttempt = ({
  String quizId,
  String key,
  String payload,
  String owner,
});

class ScriptedQuizRepository implements QuizRepository {
  QuizDetail detail = fixtureQuiz;
  final submitted = <SentAttempt>[];
  final outcomes = <SubmitOutcome>[];
  Completer<void>? gate;
  int detailLoads = 0;

  @override
  Future<QuizPage> fetchQuizzes({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) async => const QuizPage(items: [], page: 1, hasNext: false);

  @override
  Future<QuizDetail> fetchQuiz(String id, {CancelToken? cancelToken}) async {
    detailLoads++;
    return detail;
  }

  @override
  Future<SubmitOutcome> submit({
    required String quizId,
    required String key,
    required String payload,
    required String owner,
  }) async {
    submitted.add((quizId: quizId, key: key, payload: payload, owner: owner));
    final hold = gate;
    if (hold != null) await hold.future;
    return outcomes.isEmpty
        ? SubmitGraded(fixtureResult(), replayed: false)
        : outcomes.removeAt(0);
  }
}

const uncertainOffline = SubmitUncertain(AppError(AppErrorCode.offline));
