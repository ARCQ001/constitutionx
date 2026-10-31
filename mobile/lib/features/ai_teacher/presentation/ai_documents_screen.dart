/// The learner's documents for the AI Teacher — REQ-AIT-001–003, section 16.3 (spec v3.5).
///
/// Upload a PDF, watch it move from uploaded to ready (or failed, with the server's honest
/// reason), choose ready documents to ask about, and delete them. Every document is
/// labelled as the learner's own source, not verified law.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_chip.dart';
import '../../../shared/components/app_empty_state.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/models/view_state.dart';
import '../application/ai_teacher_controllers.dart';
import '../data/document_picker.dart';
import '../domain/ai_teacher.dart';

/// Plain-language notice before upload (owner instruction 2026-10-19).
const uploadExplanation =
    'The text of this PDF will be read on our server (scanned pages by OCR) and sent to '
    "Google's Gemini service so the AI Teacher can answer questions about it. The file name "
    'is not sent to Gemini. On the free service Google may use the text to improve its '
    'products. Upload only public or sample documents — not private or personal ones.';

/// `512 KB`, `1.4 MB`.
String formatBytes(int bytes) => bytes < 1024 * 1024
    ? '${(bytes / 1024).ceil()} KB'
    : '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';

class AiDocumentsScreen extends ConsumerStatefulWidget {
  const AiDocumentsScreen({super.key});

  @override
  ConsumerState<AiDocumentsScreen> createState() => _AiDocumentsScreenState();
}

class _AiDocumentsScreenState extends ConsumerState<AiDocumentsScreen> {
  bool _uploading = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) ref.read(aiDocumentsProvider.notifier).load();
    });
  }

  void _say(String? message) {
    if (message == null || !mounted) return;
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> _upload() async {
    setState(() => _uploading = true);
    final problem = await ref
        .read(aiDocumentsProvider.notifier)
        .pickAndUpload(confirm: _confirmUpload);
    if (!mounted) return;
    setState(() => _uploading = false);
    _say(problem);
  }

  /// Shown before any upload: what was chosen and what will happen to its text.
  Future<bool> _confirmUpload(PickedPdf file) async {
    if (!mounted) return false;
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Send this PDF for processing?'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                file.name,
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
              const SizedBox(height: AppSpacing.xxs),
              Text(
                '${formatBytes(file.bytes.length)} · chosen from your phone',
              ),
              const SizedBox(height: AppSpacing.sm),
              Text(uploadExplanation),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Send'),
          ),
        ],
      ),
    );
    return ok ?? false;
  }

  Future<void> _delete(UserDocument document) async {
    final sure = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete this document?'),
        content: Text(
          '"${document.filename}", its extracted text and its search index will be '
          'deleted. This cannot be undone.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (sure != true || !mounted) return;
    final chat = ref.read(aiChatProvider.notifier);
    final chosen = ref.read(aiChatProvider).documentIds;
    chat.chooseDocuments([
      for (final id in chosen)
        if (id != document.id) id,
    ]);
    _say(await ref.read(aiDocumentsProvider.notifier).delete(document.id));
  }

  void _toggle(String id, bool on) {
    final chosen = [...ref.read(aiChatProvider).documentIds];
    on ? chosen.add(id) : chosen.remove(id);
    ref.read(aiChatProvider.notifier).chooseDocuments(chosen.take(5).toList());
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(aiDocumentsProvider);
    final chosen = ref.watch(aiChatProvider.select((s) => s.documentIds));
    return Scaffold(
      appBar: AppBar(title: const Text('My documents')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _uploading ? null : _upload,
        icon: _uploading
            ? const SizedBox.square(
                dimension: 18,
                child: CircularProgressIndicator(strokeWidth: 2),
              )
            : const Icon(Icons.upload_file),
        label: const Text('Upload PDF'),
      ),
      body: SafeArea(
        child: Column(
          children: [
            const _TestingNotice(),
            Expanded(child: _body(state, chosen)),
          ],
        ),
      ),
    );
  }

  Widget _body(ViewState<List<UserDocument>> state, List<String> chosen) {
    return switch (state) {
      ViewInitial() ||
      ViewLoading() => const Center(child: CircularProgressIndicator()),
      ViewEmpty() => const AppEmptyState(
        icon: Icons.description_outlined,
        title: 'No documents yet',
        message:
            'Upload a PDF (up to 10 MB, 100 pages) to ask questions about it. '
            'Your documents are never treated as verified law, and are deleted after 30 days.',
      ),
      ViewError(:final message) => AppErrorState(
        message: message,
        onRetry: () => ref.read(aiDocumentsProvider.notifier).load(),
      ),
      ViewSuccess(:final data) => RefreshIndicator(
        onRefresh: () =>
            ref.read(aiDocumentsProvider.notifier).load(quiet: true),
        child: ListView(
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.md,
            AppSpacing.md,
            AppSpacing.md,
            96,
          ),
          children: [
            for (final d in data)
              Padding(
                key: ValueKey(d.id),
                padding: const EdgeInsets.only(bottom: AppSpacing.xs),
                child: _DocumentTile(
                  document: d,
                  chosen: chosen.contains(d.id),
                  onChosen: (on) => _toggle(d.id, on),
                  onDelete: () => _delete(d),
                ),
              ),
          ],
        ),
      ),
    };
  }
}

/// During free-tier testing, document text reaches the AI service, which may use it to
/// improve its products (ADR 0016, owner instruction of 2026-10-18).
class _TestingNotice extends StatelessWidget {
  const _TestingNotice();

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        AppSpacing.md,
        AppSpacing.sm,
        AppSpacing.md,
        0,
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.privacy_tip_outlined, size: 18, color: colors.warning),
          const SizedBox(width: AppSpacing.xs),
          Expanded(
            child: Text(
              'Testing version: upload only public or sample PDFs. The text of a '
              'document is sent to the AI service to answer questions, and on the free '
              'service it may be used to improve that service. Scanned pages are read by OCR on '
              'the server when it is available; pages it cannot read are listed.',
              style: TextStyle(color: colors.onSurfaceVariant, fontSize: 13),
            ),
          ),
        ],
      ),
    );
  }
}

class _DocumentTile extends StatelessWidget {
  const _DocumentTile({
    required this.document,
    required this.chosen,
    required this.onChosen,
    required this.onDelete,
  });

  final UserDocument document;
  final bool chosen;
  final ValueChanged<bool> onChosen;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final scanned = document.scannedPages ?? 0;
    // A mixed PDF is never shown as simply "Ready": its scanned pages were not read.
    final (label, tone) = switch (document.status) {
      DocumentStatus.uploaded => ('Waiting', AppChipTone.info),
      DocumentStatus.processing => ('Processing', AppChipTone.info),
      DocumentStatus.ready when scanned > 0 => (
        'Partly read',
        AppChipTone.warning,
      ),
      DocumentStatus.ready => ('Ready', AppChipTone.success),
      DocumentStatus.failed => ('Failed', AppChipTone.danger),
    };
    final detail = [
      if (document.pageCount case final pages?) '$pages pages',
      if ((document.ocrPages ?? 0) > 0)
        '${document.ocrPages} image page(s) read by OCR',
      if (scanned > 0) '$scanned scanned page(s) could not be read',
      ?document.failureReason,
    ].join(' · ');
    return AppCard(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Checkbox(
            value: chosen,
            onChanged: document.status == DocumentStatus.ready
                ? (v) => onChosen(v ?? false)
                : null,
          ),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  document.filename,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
                const SizedBox(height: AppSpacing.xxs),
                Wrap(
                  spacing: AppSpacing.xs,
                  children: [
                    AppChip(label: label, tone: tone),
                    AppChip(label: document.label, tone: AppChipTone.warning),
                  ],
                ),
                if (detail.isNotEmpty) ...[
                  const SizedBox(height: AppSpacing.xxs),
                  Text(
                    detail,
                    style: TextStyle(
                      color: colors.onSurfaceVariant,
                      fontSize: 13,
                    ),
                  ),
                ],
              ],
            ),
          ),
          IconButton(
            tooltip: 'Delete ${document.filename}',
            icon: const Icon(Icons.delete_outline),
            onPressed: onDelete,
          ),
        ],
      ),
    );
  }
}
