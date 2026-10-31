/// Constitution Amendment Acts in Learn: the list (with search) and one Act's
/// reader — migration 0014 (proposed).
///
/// The Acts are their own collection, not part of the 2026 consolidated text,
/// and the screens say so. The reader keeps the enacted sections and the
/// Statement of Objects and Reasons apart (the statement explains the Bill; it
/// is not law), shows dates only where the Act prints them, names the official
/// file it was read from with its fingerprint, and says when the text was read
/// from page images (OCR). Text is selectable. Nothing here calls an AI model.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../core/routing/app_router.dart';
import '../../../shared/components/app_empty_state.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/models/view_state.dart';
import '../../constitution/application/constitution_controllers.dart';
import '../../constitution/data/constitution_repository.dart';
import '../../constitution/domain/constitution.dart' show OutlineItem;
import '../../constitution/presentation/constitution_sections.dart';
import '../../constitution/presentation/constitution_widgets.dart';
import '../../constitution/presentation/reading_chrome.dart';
import '../data/amendment_repository.dart';
import '../domain/amendment.dart';

final amendmentRepositoryProvider = Provider<AmendmentRepository>(
  (ref) => AmendmentRepository(
    AmendmentApi(ref.watch(apiClientProvider)),
    ref.watch(constitutionStoreProvider),
  ),
);

final actsProvider = FutureProvider.autoDispose<Loaded<List<ActSummary>>>(
  (ref) => ref.read(amendmentRepositoryProvider).acts(),
);

final actProvider = FutureProvider.autoDispose
    .family<Loaded<ActDetail>, String>(
      (ref, id) => ref.read(amendmentRepositoryProvider).act(id),
    );

final actSearchProvider = FutureProvider.autoDispose
    .family<List<ActHit>, String>(
      (ref, query) => ref.read(amendmentRepositoryProvider).search(query),
    );

final actBookmarksProvider = FutureProvider.autoDispose<Set<String>>(
  (ref) => ref.read(amendmentRepositoryProvider).bookmarkedIds(),
);

String _message(Object error) => switch (error) {
  final AppError e => e.message,
  _ => 'Something went wrong. Please try again.',
};

/// The Acts in number order, with a search that puts an exact Act number
/// first ("44" or "44th" finds the Forty-fourth Amendment).
class AmendmentListBody extends ConsumerStatefulWidget {
  const AmendmentListBody({super.key});

  @override
  ConsumerState<AmendmentListBody> createState() => _AmendmentListBodyState();
}

class _AmendmentListBodyState extends ConsumerState<AmendmentListBody> {
  var _query = '';
  Timer? _debounce;

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  void _onQuery(String value) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 300), () {
      if (mounted) setState(() => _query = value.trim());
    });
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(actsProvider);
    return state.when(
      loading: () => const Center(child: CircularProgressIndicator()),
      error: (error, _) => switch (error) {
        ActsUnavailable() => const AppEmptyState(
          icon: Icons.edit_note_outlined,
          title: 'Amendment Acts are not in the app yet',
          message:
              'The Constitution (Amendment) Acts have not been reviewed and '
              'published yet. Amendment notes printed with each Article are '
              'shown in its source notes.',
        ),
        _ => AppErrorState(
          message: _message(error),
          onRetry: () => ref.invalidate(actsProvider),
        ),
      },
      data: (loaded) {
        if (loaded.value.isEmpty) {
          return const AppEmptyState(
            icon: Icons.edit_note_outlined,
            title: 'No Amendment Acts published yet',
            message:
                'Acts appear here once their text has been reviewed against '
                'the official file.',
          );
        }
        final rows = <Widget>[
          if (loaded.fromDevice) const _OfflineNote(),
          const _CollectionNote(),
          SectionSearchField(
            hint: 'Search Acts by number or words…',
            onChanged: _onQuery,
          ),
          if (_query.isEmpty)
            for (final act in loaded.value) _ActCard(act: act)
          else
            _SearchResults(query: _query),
          const _SaveOfflineCard(),
          const SizedBox(height: 24),
        ];
        return ListView.builder(
          itemCount: rows.length,
          itemBuilder: (context, i) => rows[i],
        );
      },
    );
  }
}

class _CollectionNote extends StatelessWidget {
  const _CollectionNote();

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
    child: Text(
      'The Acts as Parliament passed them, from the Legislative Department. '
      'They are a separate collection: the Constitution text in this app is '
      'the consolidated edition of 1 May 2026.',
      style: Theme.of(context).textTheme.bodySmall,
    ),
  );
}

class _OfflineNote extends StatelessWidget {
  const _OfflineNote();

  @override
  Widget build(BuildContext context) => const Padding(
    padding: EdgeInsets.fromLTRB(16, 12, 16, 0),
    child: Text('You are offline. Showing the copy saved on this device.'),
  );
}

class _ActCard extends StatelessWidget {
  const _ActCard({required this.act, this.detail});

  final ActSummary act;
  final String? detail;

  @override
  Widget build(BuildContext context) {
    final (tint, ink) = badgeColors(context, act.number);
    final palette = ReadingPalette.of(context);
    final text = Theme.of(context).textTheme;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 0),
      child: ReadingCard(
        onTap: () =>
            unawaited(context.push<void>(AppRoutes.amendmentAct(act.id))),
        child: Row(
          children: [
            Container(
              width: 52,
              height: 52,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: tint,
                borderRadius: BorderRadius.circular(12),
              ),
              child: Text(
                act.ordinal,
                style: text.titleSmall?.copyWith(color: ink),
              ),
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '${act.year}',
                    style: text.labelSmall?.copyWith(color: palette.ink),
                  ),
                  Text(
                    act.title,
                    style: text.titleSmall?.copyWith(color: palette.ink),
                  ),
                  Text(
                    detail ??
                        (act.sections == 1
                            ? '1 section'
                            : '${act.sections} sections'),
                    style: text.bodySmall,
                    maxLines: 3,
                    overflow: TextOverflow.ellipsis,
                  ),
                ],
              ),
            ),
            const Icon(Icons.chevron_right),
          ],
        ),
      ),
    );
  }
}

class _SearchResults extends ConsumerWidget {
  const _SearchResults({required this.query});

  final String query;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final hits = ref.watch(actSearchProvider(query));
    return hits.when(
      loading: () => const Padding(
        padding: EdgeInsets.all(24),
        child: Center(child: CircularProgressIndicator()),
      ),
      error: (error, _) => Padding(
        padding: const EdgeInsets.all(16),
        child: Text(
          error is AppError && error.code == AppErrorCode.offline
              ? 'Search needs a connection. The saved Acts are listed above '
                    'when you clear the search.'
              : _message(error),
        ),
      ),
      data: (found) => found.isEmpty
          ? Padding(
              padding: const EdgeInsets.all(16),
              child: Text('No Act matches “$query”.'),
            )
          : Column(
              children: [
                for (final hit in found)
                  _ActCard(
                    act: hit.act,
                    detail: switch (hit.match) {
                      'number' => 'Act number ${hit.act.number}',
                      'section' =>
                        'Section ${hit.sectionNumber}: ${hit.snippet ?? ''}',
                      _ => 'Title matches',
                    },
                  ),
              ],
            ),
    );
  }
}

class _SaveOfflineCard extends ConsumerStatefulWidget {
  const _SaveOfflineCard();

  @override
  ConsumerState<_SaveOfflineCard> createState() => _SaveOfflineCardState();
}

class _SaveOfflineCardState extends ConsumerState<_SaveOfflineCard> {
  String? _status;
  var _busy = false;

  Future<void> _save() async {
    setState(() => _busy = true);
    try {
      final n = await ref.read(amendmentRepositoryProvider).saveAllOffline();
      _status = 'Saved $n Acts on this device.';
    } on Object catch (error) {
      _status = _message(error);
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
    child: ReadingCard(
      child: Row(
        children: [
          const Icon(Icons.download_for_offline_outlined),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
              _status ?? 'Save every Act on this device to read offline.',
            ),
          ),
          TextButton(
            onPressed: _busy ? null : _save,
            child: Text(_busy ? 'Saving…' : 'Save'),
          ),
        ],
      ),
    ),
  );
}

/// One Act: title, long title, assent (where printed), the enacted sections
/// with the provisions each affects, the Statement of Objects and Reasons kept
/// apart, and the official file it was read from.
class AmendmentActScreen extends ConsumerWidget {
  const AmendmentActScreen({required this.actId, super.key});

  final String actId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(actProvider(actId));
    return Scaffold(
      appBar: AppBar(
        leading: const ReadingBackButton(),
        title: Text(
          state.value?.value.summary.title ?? 'Amendment Act',
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
        ),
        actions: [if (state.value != null) _BookmarkButton(actId: actId)],
      ),
      body: SafeArea(
        child: state.when(
          loading: () => const Center(child: CircularProgressIndicator()),
          error: (error, _) => AppErrorState(
            message: _message(error),
            onRetry: () => ref.invalidate(actProvider(actId)),
          ),
          data: (loaded) => _ActBody(loaded: loaded),
        ),
      ),
    );
  }
}

class _BookmarkButton extends ConsumerWidget {
  const _BookmarkButton({required this.actId});

  final String actId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final marked = ref.watch(actBookmarksProvider).value?.contains(actId);
    return IconButton(
      tooltip: marked == true ? 'Remove bookmark' : 'Bookmark this Act',
      icon: Icon(
        marked == true ? Icons.bookmark : Icons.bookmark_border_outlined,
      ),
      onPressed: marked == null
          ? null
          : () async {
              try {
                await ref
                    .read(amendmentRepositoryProvider)
                    .setBookmark(actId, on: !marked);
                ref.invalidate(actBookmarksProvider);
              } on Object catch (error) {
                if (context.mounted) {
                  ScaffoldMessenger.of(
                    context,
                  ).showSnackBar(SnackBar(content: Text(_message(error))));
                }
              }
            },
    );
  }
}

class _ActBody extends StatelessWidget {
  const _ActBody({required this.loaded});

  final Loaded<ActDetail> loaded;

  @override
  Widget build(BuildContext context) {
    final act = loaded.value;
    final text = Theme.of(context).textTheme;
    final palette = ReadingPalette.of(context);
    final rows = <Widget>[
      if (loaded.fromDevice) const _OfflineNote(),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
        child: SelectableText(
          act.summary.title,
          style: text.titleLarge?.copyWith(color: palette.ink),
        ),
      ),
      if (act.longTitle != null)
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: SelectableText(act.longTitle!, style: text.bodyMedium),
        ),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
        child: Text(
          [
            if (act.assentDate != null) 'Assent as printed: ${act.assentDate}',
            if (act.commencement != null) 'Commencement: ${act.commencement}',
            if (act.assentDate == null && act.commencement == null)
              'No date is printed in this file.',
          ].join('\n'),
          style: text.bodySmall,
        ),
      ),
      const _Heading('ENACTED SECTIONS'),
      for (final section in act.sections) _SectionCard(section: section),
      const _Heading('STATEMENT OF OBJECTS AND REASONS'),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 0),
        child: ReadingCard(
          child: act.objectsAndReasons == null
              ? const Text(
                  'This file prints no Statement of Objects and Reasons for '
                  'this Act.',
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Explains the Bill when it was introduced. It is not '
                      'part of the Act and has no force of law.',
                      style: text.bodySmall,
                    ),
                    const SizedBox(height: 8),
                    SelectableText(act.objectsAndReasons!),
                  ],
                ),
        ),
      ),
      const _Heading('SOURCE'),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 0),
        child: ReadingCard(child: _SourceDetails(act: act)),
      ),
      _Neighbours(act: act),
      const SizedBox(height: 24),
    ];
    return ListView.builder(
      itemCount: rows.length,
      itemBuilder: (context, i) => rows[i],
    );
  }
}

class _Heading extends StatelessWidget {
  const _Heading(this.label);

  final String label;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(16, 20, 16, 8),
    child: Text(
      label,
      style: Theme.of(
        context,
      ).textTheme.labelMedium?.copyWith(letterSpacing: 1.1),
    ),
  );
}

class _SectionCard extends ConsumerWidget {
  const _SectionCard({required this.section});

  final ActSection section;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final text = Theme.of(context).textTheme;
    final pages = section.pdfPages.first == section.pdfPages.last
        ? 'p. ${section.pdfPages.first}'
        : 'pp. ${section.pdfPages.first}–${section.pdfPages.last}';
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
      child: ReadingCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Section ${section.number}'
              '${section.heading == null ? '' : ' · ${section.heading}'} · $pages',
              style: text.labelMedium,
            ),
            const SizedBox(height: 6),
            SelectableText(section.text),
            if (section.provisions.isNotEmpty) ...[
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 4,
                children: [
                  for (final link in section.provisions)
                    ActionChip(
                      label: Text('${link.label} · ${link.effect}'),
                      tooltip: link.asPrinted,
                      onPressed: () => _open(context, ref, link),
                    ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  /// Opens the provision in the Constitution reader when the outline serves
  /// it; otherwise says it is not available yet.
  void _open(BuildContext context, WidgetRef ref, ProvisionLink link) {
    final items = switch (ref.read(outlineControllerProvider)) {
      ViewSuccess(:final data) => data.value.items,
      _ => const <OutlineItem>[],
    };
    for (final item in items) {
      final id = item.crumb.id;
      if (item.crumb.key == link.targetKey && id != null) {
        unawaited(
          context.push<void>(
            link.targetKey.startsWith('article:')
                ? articleRoute(context, id)
                : unitRoute(context, id),
          ),
        );
        return;
      }
    }
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text('${link.label} is not available to read yet.')),
    );
  }
}

class _SourceDetails extends StatelessWidget {
  const _SourceDetails({required this.act});

  final ActDetail act;

  @override
  Widget build(BuildContext context) {
    final s = act.source;
    final small = Theme.of(context).textTheme.bodySmall;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(s.authority),
        const SizedBox(height: 4),
        SelectableText(s.url, style: small),
        const SizedBox(height: 4),
        Text(
          '${s.filePages} pages · SHA-256 ${s.fileSha256.substring(0, 16)}…',
          style: small,
        ),
        const SizedBox(height: 4),
        Text(
          s.textMethod == 'ocr'
              ? 'This file is a scan: the text was read from its page images '
                    '(OCR) and checked against them.'
              : 'Text taken from the file’s text layer.',
          style: small,
        ),
        Align(
          alignment: Alignment.centerRight,
          child: TextButton.icon(
            onPressed: () =>
                unawaited(Clipboard.setData(ClipboardData(text: s.url))),
            icon: const Icon(Icons.copy, size: 16),
            label: const Text('Copy link'),
          ),
        ),
      ],
    );
  }
}

class _Neighbours extends StatelessWidget {
  const _Neighbours({required this.act});

  final ActDetail act;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
    child: Row(
      children: [
        if (act.previous != null)
          Expanded(
            child: OutlinedButton(
              onPressed: () => context.pushReplacement(
                AppRoutes.amendmentAct(act.previous!.id),
              ),
              child: Text(
                'Previous: ${act.previous!.number}',
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ),
        if (act.previous != null && act.next != null) const SizedBox(width: 12),
        if (act.next != null)
          Expanded(
            child: OutlinedButton(
              onPressed: () =>
                  context.pushReplacement(AppRoutes.amendmentAct(act.next!.id)),
              child: Text(
                'Next: ${act.next!.number}',
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ),
      ],
    ),
  );
}
