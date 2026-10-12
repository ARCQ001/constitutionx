/// One quiz — REQ-FE-003, REQ-ERR-003, REQ-UIX-008; section 22; spec v3.4.
///
/// Loading, a retryable error, a quiz that is not served ("Back to quizzes"),
/// then the questions. Submitting is deliberate: the button is enabled only
/// when every question is answered, and the screen then shows exactly where
/// the submission stands, each state with its next action:
///
/// - sending: answers locked;
/// - uncertain: "Send again" repeats the same request. There is no way to
///   drop it: the server may already have recorded it, and only its stored
///   key and body can recover that result. Once the server answers, the
///   attempt is resolved and a new one can be started from there;
/// - quiz changed: explains, and reloads only when the user asks;
/// - key conflict: shown as a conflict; a new attempt only on request;
/// - session ended: sign in again; the attempt is kept for this user;
/// - graded: the server's result.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_skeleton.dart';
import '../../../shared/models/view_state.dart';
import '../../auth/application/auth_controller.dart';
import '../application/quiz_session_controller.dart';
import '../domain/quiz.dart';
import 'quiz_question_card.dart';
import 'quiz_result_view.dart';

class QuizScreen extends ConsumerStatefulWidget {
  const QuizScreen({required this.quizId, super.key});

  /// From the route. Never rendered.
  final String quizId;

  @override
  ConsumerState<QuizScreen> createState() => _QuizScreenState();
}

class _QuizScreenState extends ConsumerState<QuizScreen> {
  QuizSessionController get _controller =>
      ref.read(quizSessionControllerProvider(widget.quizId).notifier);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _controller.load();
    });
  }

  void _back() => context.pop();

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(quizSessionControllerProvider(widget.quizId));
    final quiz = state.quiz;
    final title = switch (quiz) {
      ViewSuccess(:final data) => data.title,
      _ => 'Quiz',
    };
    return Scaffold(
      appBar: AppBar(title: Text(title)),
      body: SafeArea(
        child: switch (quiz) {
          ViewInitial() || ViewEmpty() => const SizedBox.shrink(),
          ViewLoading() => Semantics(
            label: 'Loading quiz',
            child: const ExcludeSemantics(
              child: Padding(
                padding: EdgeInsets.all(AppSpacing.md),
                child: Column(
                  children: [
                    AppSkeleton(height: 160),
                    SizedBox(height: AppSpacing.sm),
                    AppSkeleton(height: 160),
                  ],
                ),
              ),
            ),
          ),
          ViewError(:final message, retryable: true) => AppErrorState(
            message: message,
            onRetry: _controller.load,
          ),
          ViewError(:final message) => AppErrorState(
            message: message,
            onRetry: _back,
            retryLabel: 'Back to quizzes',
            retryIcon: Icons.arrow_back,
          ),
          ViewSuccess(:final data) => switch (state.submission) {
            SubmissionGraded(:final result, :final replayed) => QuizResultView(
              result: result,
              quiz: data,
              replayed: replayed,
              onTakeAgain: _controller.takeAgain,
              onDone: _back,
            ),
            _ => _Answering(
              quiz: data,
              state: state,
              onChoose: _controller.choose,
              onSubmit: _controller.submit,
              onStartOver: _controller.startOver,
              onReload: _controller.reload,
              onSignIn: () =>
                  ref.read(authControllerProvider.notifier).endSession(),
            ),
          },
        },
      ),
    );
  }
}

class _Answering extends StatelessWidget {
  const _Answering({
    required this.quiz,
    required this.state,
    required this.onChoose,
    required this.onSubmit,
    required this.onStartOver,
    required this.onReload,
    required this.onSignIn,
  });

  final QuizDetail quiz;
  final QuizSessionState state;
  final void Function(String questionId, Choice choice) onChoose;
  final VoidCallback onSubmit;
  final VoidCallback onStartOver;
  final VoidCallback onReload;
  final VoidCallback onSignIn;

  @override
  Widget build(BuildContext context) {
    final total = quiz.questions.length;
    return ListView(
      padding: const EdgeInsets.all(AppSpacing.md),
      children: [
        for (final (index, question) in quiz.questions.indexed)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpacing.sm),
            child: QuizQuestionCard(
              number: index + 1,
              total: total,
              question: question,
              choice: state.choices[question.id],
              enabled: state.canEdit,
              onChoose: (choice) => onChoose(question.id, choice),
            ),
          ),
        _SubmissionPanel(
          state: state,
          onSubmit: onSubmit,
          onStartOver: onStartOver,
          onReload: onReload,
          onSignIn: onSignIn,
        ),
      ],
    );
  }
}

class _SubmissionPanel extends StatelessWidget {
  const _SubmissionPanel({
    required this.state,
    required this.onSubmit,
    required this.onStartOver,
    required this.onReload,
    required this.onSignIn,
  });

  final QuizSessionState state;
  final VoidCallback onSubmit;
  final VoidCallback onStartOver;
  final VoidCallback onReload;
  final VoidCallback onSignIn;

  @override
  Widget build(BuildContext context) {
    final submission = state.submission;
    final submit = AppButton(
      label: 'Submit answers',
      icon: Icons.send,
      isLoading: submission is SubmissionSending,
      onPressed: state.isComplete && submission is! SubmissionSending
          ? onSubmit
          : null,
      isFullWidth: true,
    );
    return switch (submission) {
      SubmissionIdle() || SubmissionSending() || SubmissionGraded() => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (!state.isComplete && submission is SubmissionIdle)
            const _Note('Answer every question to submit.'),
          submit,
        ],
      ),
      SubmissionUncertain(:final message, :final waiting) => _Notice(
        message:
            '$message Your answers are kept on this device. Sending them '
            'again gets your result, and they are never counted twice.'
            '${waiting ? ' You can send them again once the wait is over.' : ''}',
        actions: [
          AppButton(
            label: 'Send again',
            icon: Icons.refresh,
            onPressed: waiting ? null : onSubmit,
          ),
        ],
      ),
      SubmissionRefused(:final error)
          when error.code == AppErrorCode.quizChanged =>
        _Notice(
          message:
              '${error.message} Its questions were updated after you opened '
              'it, so these answers were not recorded.',
          actions: [
            AppButton(
              label: 'Reload quiz',
              icon: Icons.refresh,
              onPressed: onReload,
            ),
          ],
        ),
      SubmissionRefused(:final error)
          when error.code == AppErrorCode.idempotencyKeyReused =>
        _Notice(
          message: '${error.message} Nothing was recorded.',
          actions: [
            AppButton(label: 'Start a new attempt', onPressed: onStartOver),
          ],
        ),
      SubmissionRefused(:final error) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [_Note(error.message), submit],
      ),
      SubmissionSessionEnded() => _Notice(
        message:
            'Your session ended. Sign in again to send these answers; they '
            'are kept on this device for you.',
        actions: [
          AppButton(label: 'Sign in', icon: Icons.login, onPressed: onSignIn),
        ],
      ),
    };
  }
}

class _Note extends StatelessWidget {
  const _Note(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: AppSpacing.xs),
    child: Semantics(
      liveRegion: true,
      child: Text(
        text,
        style: Theme.of(context).textTheme.bodyMedium?.copyWith(
          color: AppColors.of(context).onSurfaceVariant,
        ),
      ),
    ),
  );
}

class _Notice extends StatelessWidget {
  const _Notice({required this.message, required this.actions});

  final String message;
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) => AppCard(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Semantics(
          liveRegion: true,
          child: Text(message, style: Theme.of(context).textTheme.bodyLarge),
        ),
        const SizedBox(height: AppSpacing.sm),
        Wrap(
          spacing: AppSpacing.xs,
          runSpacing: AppSpacing.xs,
          children: actions,
        ),
      ],
    ),
  );
}
