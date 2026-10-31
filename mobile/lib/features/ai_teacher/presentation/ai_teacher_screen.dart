/// The AI Teacher — section 4 (module 9), section 15 (spec v3.5), REQ-PLAY-018/020.
///
/// A conversation grounded in the app's verified Articles and, when the learner chooses,
/// their own ready documents. Every reply carries its sources, the AI notice and a report
/// control. Errors are the catalog's words; a refusal shows the server's suggestions.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_empty_state.dart';
import '../../../core/errors/app_error.dart';
import '../application/ai_teacher_controllers.dart';
import '../domain/ai_teacher.dart';
import 'ai_message_card.dart';

class AiTeacherScreen extends ConsumerStatefulWidget {
  const AiTeacherScreen({super.key});

  @override
  ConsumerState<AiTeacherScreen> createState() => _AiTeacherScreenState();
}

class _AiTeacherScreenState extends ConsumerState<AiTeacherScreen> {
  final _input = TextEditingController();
  final _scroll = ScrollController();

  @override
  void dispose() {
    _input.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _send([String? text]) async {
    final value = text ?? _input.text;
    if (value.trim().isEmpty) return;
    _input.clear();
    await ref.read(aiChatProvider.notifier).send(value);
    if (!mounted || !_scroll.hasClients) return;
    await _scroll.animateTo(
      _scroll.position.maxScrollExtent + 400,
      duration: const Duration(milliseconds: 250),
      curve: Curves.easeOut,
    );
  }

  Future<void> _report(String messageId) async {
    final reason = TextEditingController();
    final send = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Report this answer'),
        content: TextField(
          controller: reason,
          maxLength: 500,
          decoration: const InputDecoration(hintText: 'What is wrong with it?'),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Send report'),
          ),
        ],
      ),
    );
    final text = reason.text.trim();
    reason.dispose();
    if (send != true || text.isEmpty || !mounted) return;
    final problem = await ref
        .read(aiChatProvider.notifier)
        .report(messageId, text);
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(problem ?? 'Thank you. The report was sent.')),
    );
  }

  Future<void> _conversations() async {
    final chosen = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (context) => _ConversationsSheet(
        load: ref.read(aiTeacherRepositoryProvider).threads,
      ),
    );
    if (chosen == null || !mounted) return;
    final chat = ref.read(aiChatProvider.notifier);
    chosen.isEmpty ? chat.startNew() : await chat.open(chosen);
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(aiChatProvider);
    final colors = AppColors.of(context);
    return Scaffold(
      appBar: AppBar(
        title: const Text('AI Teacher'),
        actions: [
          IconButton(
            tooltip: 'Conversations',
            icon: const Icon(Icons.history),
            onPressed: state.sending ? null : _conversations,
          ),
          IconButton(
            tooltip: 'My documents',
            icon: Badge(
              isLabelVisible: state.documentIds.isNotEmpty,
              label: Text('${state.documentIds.length}'),
              child: const Icon(Icons.folder_outlined),
            ),
            onPressed: () => context.push(AppRoutes.aiDocuments),
          ),
        ],
      ),
      body: SafeArea(
        child: Column(
          children: [
            Expanded(
              child: state.messages.isEmpty
                  ? const AppEmptyState(
                      icon: Icons.school_outlined,
                      title: 'Ask about the Constitution',
                      message:
                          'Ask in English, Hindi or Hinglish. Answers come only from '
                          'verified Articles, and from your own documents when you choose them.',
                    )
                  : ListView.separated(
                      controller: _scroll,
                      padding: const EdgeInsets.all(AppSpacing.md),
                      itemCount:
                          state.messages.length + (state.sending ? 1 : 0),
                      separatorBuilder: (_, _) =>
                          const SizedBox(height: AppSpacing.sm),
                      itemBuilder: (context, index) {
                        if (index >= state.messages.length) {
                          return Semantics(
                            label: 'The AI Teacher is answering',
                            child: const Align(
                              alignment: Alignment.centerLeft,
                              child: Padding(
                                padding: EdgeInsets.all(AppSpacing.sm),
                                child: SizedBox.square(
                                  dimension: 24,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                  ),
                                ),
                              ),
                            ),
                          );
                        }
                        final message = state.messages[index];
                        return AiMessageCard(
                          key: ValueKey('${message.id}-$index'),
                          message: message,
                          onFollowUp: _send,
                          onReport: () => _report(message.id),
                        );
                      },
                    ),
            ),
            if (state.error case final error?)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
                child: Text(
                  error.message,
                  style: AppTypography.bodySmall.copyWith(color: colors.error),
                ),
              ),
            Padding(
              padding: const EdgeInsets.all(AppSpacing.sm),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _input,
                      minLines: 1,
                      maxLines: 4,
                      maxLength: 2000,
                      textInputAction: TextInputAction.send,
                      onSubmitted: state.sending ? null : (_) => _send(),
                      decoration: const InputDecoration(
                        hintText: 'Ask a question',
                        counterText: '',
                      ),
                    ),
                  ),
                  const SizedBox(width: AppSpacing.xs),
                  IconButton.filled(
                    tooltip: 'Send',
                    icon: const Icon(Icons.send),
                    onPressed: state.sending ? null : _send,
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// The saved conversations, newest first; pops the chosen id, or '' for a new one.
class _ConversationsSheet extends StatelessWidget {
  const _ConversationsSheet({required this.load});

  final Future<List<AiThreadItem>> Function() load;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return SafeArea(
      child: FutureBuilder<List<AiThreadItem>>(
        future: load(),
        builder: (context, snapshot) {
          final items = snapshot.data;
          return ListView(
            shrinkWrap: true,
            children: [
              ListTile(
                leading: const Icon(Icons.add_comment_outlined),
                title: const Text('New conversation'),
                onTap: () => Navigator.pop(context, ''),
              ),
              if (snapshot.hasError)
                ListTile(
                  title: Text(
                    snapshot.error is AppError
                        ? (snapshot.error! as AppError).message
                        : 'Something went wrong on our side. Please try again.',
                    style: AppTypography.bodySmall.copyWith(
                      color: colors.error,
                    ),
                  ),
                )
              else if (items == null)
                const Padding(
                  padding: EdgeInsets.all(AppSpacing.md),
                  child: Center(child: CircularProgressIndicator()),
                )
              else if (items.isEmpty)
                const ListTile(title: Text('No saved conversations yet'))
              else
                for (final t in items)
                  ListTile(
                    leading: const Icon(Icons.chat_bubble_outline),
                    title: Text(
                      t.title ?? 'Conversation',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    subtitle: Text(
                      MaterialLocalizations.of(
                        context,
                      ).formatMediumDate(t.updatedAt.toLocal()),
                    ),
                    onTap: () => Navigator.pop(context, t.id),
                  ),
            ],
          );
        },
      ),
    );
  }
}
