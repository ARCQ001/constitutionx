/// Citations that open the cited Article in Learn — ADR 0019.
///
/// Scenario Engine, Role Play and the AI Teacher cite Articles by number. A tap opens that
/// Article in the Constitution reader when the outline serves it; when it is not served (not
/// reviewed yet, or not an Article), the reader is told so instead of being sent nowhere.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../shared/components/app_citation_list.dart';
import '../../../shared/models/citation.dart';
import '../../../shared/models/view_state.dart';
import '../application/constitution_controllers.dart';
import '../domain/constitution.dart';

class LearnCitationList extends ConsumerWidget {
  const LearnCitationList({
    required this.citations,
    this.title = 'Sources',
    super.key,
  });

  final List<Citation> citations;
  final String title;

  @override
  Widget build(BuildContext context, WidgetRef ref) => AppCitationList(
    citations: citations,
    title: title,
    onCitationTap: (citation) =>
        unawaited(openCitation(context, ref, citation)),
  );
}

/// Opens [citation]'s Article in the reader, loading the outline first if needed.
Future<void> openCitation(
  BuildContext context,
  WidgetRef ref,
  Citation citation,
) async {
  final number = citation.article;
  final messenger = ScaffoldMessenger.of(context);
  final router = GoRouter.of(context);
  if (number == null || number.isEmpty) {
    messenger.showSnackBar(
      const SnackBar(content: Text('This source is not an Article in Learn.')),
    );
    return;
  }
  if (ref.read(outlineControllerProvider) is! ViewSuccess) {
    await ref.read(outlineControllerProvider.notifier).load();
  }
  final items = switch (ref.read(outlineControllerProvider)) {
    ViewSuccess(:final data) => data.value.items,
    _ => const <OutlineItem>[],
  };
  final key = 'article:${number.toUpperCase()}';
  for (final item in items) {
    final id = item.crumb.id;
    if (item.crumb.key == key && id != null) {
      unawaited(router.push<void>(AppRoutes.constitutionArticle(id)));
      return;
    }
  }
  messenger.showSnackBar(
    SnackBar(
      content: Text('Article $number is not available to read in Learn yet.'),
    ),
  );
}
