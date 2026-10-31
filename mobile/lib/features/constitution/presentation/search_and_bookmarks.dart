/// Search and bookmarks for the Constitution — ADR 0019.
///
/// Search asks the server (no AI): an Article number finds that Article first
/// — "21" opens Article 21, and Articles 21A … are listed after it, marked as
/// other Articles numbered 21-something — then titles, then text, with a
/// snippet. Offline, search says it needs a connection rather than showing
/// stale results; the saved copy stays readable from the outline.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_empty_state.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/models/view_state.dart';
import '../application/constitution_controllers.dart';
import '../domain/constitution.dart';
import 'constitution_widgets.dart';
import 'reading_chrome.dart';

class ConstitutionSearchScreen extends ConsumerStatefulWidget {
  const ConstitutionSearchScreen({super.key});

  @override
  ConsumerState<ConstitutionSearchScreen> createState() => _SearchState();
}

class _SearchState extends ConsumerState<ConstitutionSearchScreen> {
  final _field = TextEditingController();

  @override
  void dispose() {
    _field.dispose();
    super.dispose();
  }

  static String _matchLabel(HitMatch match) => switch (match) {
    HitMatch.number => 'Article number',
    HitMatch.numberVariant => 'Another Article with this number',
    HitMatch.title => 'Title',
    HitMatch.text => 'In the text',
  };

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(searchControllerProvider);
    final colors = AppColors.of(context);
    return Scaffold(
      appBar: AppBar(
        leading: const ReadingBackButton(),
        title: TextField(
          controller: _field,
          autofocus: true,
          textInputAction: TextInputAction.search,
          maxLength: 100,
          decoration: const InputDecoration(
            hintText: 'Article number, title or words',
            counterText: '',
            border: InputBorder.none,
          ),
          onChanged: ref.read(searchControllerProvider.notifier).update,
          onSubmitted: (_) =>
              unawaited(ref.read(searchControllerProvider.notifier).run()),
        ),
      ),
      body: SafeArea(
        child: switch (state) {
          ViewInitial() => const AppEmptyState(
            icon: Icons.search,
            title: 'Search the Constitution',
            message:
                'Try "21A", "Article 368", "Untouchability" or "Tenth Schedule".',
          ),
          ViewLoading() => const LinearProgressIndicator(),
          ViewEmpty() => const AppEmptyState(
            icon: Icons.search_off,
            title: 'No matches',
            message:
                'Nothing served matches that. Check the number or try other words.',
          ),
          ViewSuccess(:final data) => ListView.builder(
            itemCount: data.length,
            itemBuilder: (context, i) {
              final hit = data[i];
              return CrumbTile(
                crumb: hit.target,
                subtitle: [
                  _matchLabel(hit.match),
                  if (hit.snippet != null) hit.snippet!,
                ].join(' · '),
              );
            },
          ),
          ViewError(:final message, :final retryable) => AppErrorState(
            message: message,
            onRetry: retryable
                ? () => unawaited(
                    ref.read(searchControllerProvider.notifier).run(),
                  )
                : null,
          ),
        },
      ),
      bottomNavigationBar: state is ViewSuccess
          ? Padding(
              padding: const EdgeInsets.all(AppSpacing.xs),
              child: Text(
                'Results are from the official text; explanations are not searched.',
                textAlign: TextAlign.center,
                style: Theme.of(
                  context,
                ).textTheme.bodySmall?.copyWith(color: colors.onSurfaceVariant),
              ),
            )
          : null,
    );
  }
}

class ConstitutionBookmarksScreen extends ConsumerStatefulWidget {
  const ConstitutionBookmarksScreen({super.key});

  @override
  ConsumerState<ConstitutionBookmarksScreen> createState() => _BookmarksState();
}

class _BookmarksState extends ConsumerState<ConstitutionBookmarksScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        unawaited(ref.read(bookmarksControllerProvider.notifier).load());
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(bookmarksControllerProvider);
    void load() =>
        unawaited(ref.read(bookmarksControllerProvider.notifier).load());
    return Scaffold(
      appBar: AppBar(
        leading: const ReadingBackButton(),
        title: const Text('Bookmarks'),
      ),
      body: SafeArea(
        child: switch (state) {
          ViewInitial() => const SizedBox.shrink(),
          ViewLoading() => const Center(child: CircularProgressIndicator()),
          ViewEmpty() => AppEmptyState(
            icon: Icons.bookmark_border,
            title: 'No bookmarks yet',
            message:
                'Tap the bookmark on an Article or a Schedule to keep it here.',
            actionLabel: 'Refresh',
            onAction: load,
          ),
          ViewSuccess(:final data) => ListView.builder(
            itemCount: data.length,
            itemBuilder: (context, i) => CrumbTile(crumb: data[i].target),
          ),
          ViewError(:final message, :final retryable) => AppErrorState(
            message: message,
            onRetry: retryable ? load : null,
          ),
        },
      ),
    );
  }
}
