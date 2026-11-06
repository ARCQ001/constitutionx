/// The quizzes list — REQ-FE-003, REQ-FE-004, REQ-UIX-008, REQ-UIX-009,
/// REQ-PERF-003; section 22.
///
/// Exhaustive over [ViewState]: Initial renders nothing and starts the load;
/// Loading is a skeleton in the list's geometry; Empty says no quiz is served
/// yet — the true state until quizzes are authored and reviewed; a retryable
/// failure offers "Try again", any other "Sign in". The next page is asked for
/// at about 70% scroll depth, with an inline retry that keeps every row.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_empty_state.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_list_tile.dart';
import '../../../shared/components/app_skeleton.dart';
import '../../../shared/models/view_state.dart';
import '../../auth/application/auth_controller.dart';
import '../application/quiz_list_controller.dart';
import '../domain/quiz.dart';

class QuizListScreen extends ConsumerStatefulWidget {
  const QuizListScreen({super.key});

  @override
  ConsumerState<QuizListScreen> createState() => _QuizListScreenState();
}

class _QuizListScreenState extends ConsumerState<QuizListScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (ref.read(quizListControllerProvider) is ViewInitial<QuizList>) {
        ref.read(quizListControllerProvider.notifier).load();
      }
    });
  }

  void _load() => ref.read(quizListControllerProvider.notifier).load();

  void _signIn() => ref.read(authControllerProvider.notifier).endSession();

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(quizListControllerProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Quizzes')),
      body: SafeArea(
        child: switch (state) {
          ViewInitial<QuizList>() => const SizedBox.shrink(),
          ViewLoading<QuizList>() => Semantics(
            label: 'Loading quizzes',
            child: ExcludeSemantics(
              child: ListView.builder(
                itemCount: 5,
                itemBuilder: (context, index) => const Padding(
                  padding: EdgeInsets.only(bottom: AppSpacing.xs),
                  child: AppListItemSkeleton(),
                ),
              ),
            ),
          ),
          ViewSuccess<QuizList>(:final data) => _QuizzesList(
            list: data,
            onLoadMore: () =>
                ref.read(quizListControllerProvider.notifier).loadNextPage(),
            onSignIn: _signIn,
          ),
          ViewEmpty<QuizList>() => AppEmptyState(
            icon: Icons.quiz_outlined,
            title: 'No quizzes yet',
            message:
                'Quizzes will appear here once their questions have been '
                'reviewed and verified.',
            actionLabel: 'Check again',
            onAction: _load,
          ),
          ViewError<QuizList>(:final message, retryable: true) => AppErrorState(
            message: message,
            onRetry: _load,
          ),
          ViewError<QuizList>(:final message) => AppErrorState(
            message: message,
            onRetry: _signIn,
            retryLabel: 'Sign in',
            retryIcon: Icons.login,
          ),
        },
      ),
    );
  }
}

/// How far down the list the next page is asked for (REQ-PERF-003).
@visibleForTesting
const quizzesNextPageDepth = 0.7;

class _QuizzesList extends StatefulWidget {
  const _QuizzesList({
    required this.list,
    required this.onLoadMore,
    required this.onSignIn,
  });

  final QuizList list;
  final VoidCallback onLoadMore;
  final VoidCallback onSignIn;

  @override
  State<_QuizzesList> createState() => _QuizzesListState();
}

class _QuizzesListState extends State<_QuizzesList> {
  final _scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    _scroll.addListener(_maybeLoadMore);
    WidgetsBinding.instance.addPostFrameCallback((_) => _maybeLoadMore());
  }

  @override
  void didUpdateWidget(_QuizzesList old) {
    super.didUpdateWidget(old);
    WidgetsBinding.instance.addPostFrameCallback((_) => _maybeLoadMore());
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  void _maybeLoadMore() {
    final list = widget.list;
    if (!mounted || !_scroll.hasClients) return;
    if (!list.hasNext || list.next is! QuizNextPageIdle) return;
    final position = _scroll.position;
    if (position.pixels >= position.maxScrollExtent * quizzesNextPageDepth) {
      widget.onLoadMore();
    }
  }

  @override
  Widget build(BuildContext context) {
    final QuizList(:items, :next) = widget.list;
    final colors = AppColors.of(context);
    final footer = switch (next) {
      QuizNextPageIdle() => null,
      QuizNextPageLoading() => Semantics(
        label: 'Loading more quizzes',
        child: const ExcludeSemantics(child: AppListItemSkeleton()),
      ),
      QuizNextPageFailed(:final message, :final retryable) => Padding(
        padding: const EdgeInsets.all(AppSpacing.md),
        child: Column(
          children: [
            Text(
              message,
              textAlign: TextAlign.center,
              style: TextStyle(color: colors.onSurfaceVariant),
            ),
            const SizedBox(height: AppSpacing.sm),
            AppButton(
              label: retryable ? 'Try again' : 'Sign in',
              icon: retryable ? Icons.refresh : Icons.login,
              variant: AppButtonVariant.secondary,
              onPressed: retryable ? widget.onLoadMore : widget.onSignIn,
            ),
          ],
        ),
      ),
    };
    return ListView.builder(
      controller: _scroll,
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
      itemCount: items.length + (footer == null ? 0 : 1),
      itemBuilder: (context, index) {
        if (index >= items.length) return footer!;
        final quiz = items[index];
        return Padding(
          key: ValueKey<String>(quiz.id),
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.md,
            0,
            AppSpacing.md,
            AppSpacing.xs,
          ),
          child: QuizListItem(
            quiz: quiz,
            onTap: () => context.push(AppRoutes.quiz(quiz.id)),
          ),
        );
      },
    );
  }
}

/// One quiz row, read as one sentence (REQ-A11Y-008).
@visibleForTesting
class QuizListItem extends StatelessWidget {
  const QuizListItem({required this.quiz, this.onTap, super.key});

  final QuizSummary quiz;
  final VoidCallback? onTap;

  static String questionCount(int count) =>
      count == 1 ? '1 question' : '$count questions';

  @override
  Widget build(BuildContext context) {
    final subtitle = [
      ?quiz.topic,
      questionCount(quiz.questionCount),
      ?quiz.difficulty,
    ].join(' · ');
    return AppCard(
      padding: EdgeInsets.zero,
      child: AppListTile(
        title: quiz.title,
        subtitle: subtitle,
        onTap: onTap,
        semanticLabel: '${quiz.title}, $subtitle',
      ),
    );
  }
}
