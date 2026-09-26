// The component gallery carries no constitutional content — REQ-AGT-003,
// REQ-CNT-003, REQ-DS-006.
//
// The gallery is debug-only and never ships, but it lives in lib/, and
// constitutional text in lib/ is text nobody verified: REQ-CNT-003 serves only
// verified content as authoritative, and REQ-AGT-003 forbids inventing Article
// numbers. Sample data here must be obviously generic.
//
// Two layers: the source is scanned, so a string that is never rendered is
// still caught, and the rendered gallery is scanned end to end, so text built
// by a component (the citation chip writes "Article <n>") is caught too.

import 'dart:io';

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

/// Shapes that constitutional references take. Deliberately structural rather
/// than a list of topics, so new content is caught without naming it here.
final _constitutionalPatterns = <String, RegExp>{
  'an Article number': RegExp(r'\bArticles?\s+\d+'),
  'a Part in roman numerals': RegExp(r'\bPart\s+[IVXL]+\b'),
  'a Schedule or Amendment number': RegExp(
    r'\b(Schedule|Amendment)\s+[\dIVXL]+\b',
  ),
  'a named right': RegExp(r'\bRight (to|of) [A-Z]'),
  'a named freedom': RegExp(
    r'freedom of (speech|expression|religion|movement|assembly|association)',
    caseSensitive: false,
  ),
  'a numeric Article in a Citation': RegExp(r"\barticle:\s*'[^']*\d"),
};

List<String> _violations(String text) => [
  for (final MapEntry(key: what, value: pattern)
      in _constitutionalPatterns.entries)
    if (pattern.hasMatch(text)) what,
];

void main() {
  test('the patterns catch the content they are meant to catch', () {
    // Each of these was in the gallery before; the check must flag all four.
    expect(_violations('Article 14 · Part III'), isNotEmpty);
    expect(_violations('Right to Equality'), isNotEmpty);
    expect(_violations('Try "freedom of speech"'), isNotEmpty);
    expect(_violations("article: '00',"), isNotEmpty);
    expect(_violations('Article 00 · v1.0'), isNotEmpty);
    // And leave generic sample labels alone.
    expect(_violations('Sample list item'), isEmpty);
    expect(_violations('Article N · v1.0'), isEmpty);
  });

  test('gallery source hard-codes no constitutional content', () {
    final files = Directory('lib/shared/gallery')
        .listSync(recursive: true)
        .whereType<File>()
        .where((f) => f.path.endsWith('.dart'));
    expect(files, isNotEmpty);

    final found = <String>[];
    for (final file in files) {
      final lines = file.readAsLinesSync();
      for (var i = 0; i < lines.length; i++) {
        for (final what in _violations(lines[i])) {
          found.add('${file.path}:${i + 1} — $what: ${lines[i].trim()}');
        }
      }
    }
    expect(found, isEmpty, reason: found.join('\n'));
  });

  testWidgets('the rendered gallery shows no constitutional content', (
    tester,
  ) async {
    final router = buildRouter();
    addTearDown(router.dispose);
    router.go(AppRoutes.gallery);
    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp.router(
          theme: AppTheme.light(),
          routerConfig: router,
          // The skeleton shimmer never settles; reduced motion stops it.
          builder: (context, child) => MediaQuery(
            data: const MediaQueryData(disableAnimations: true),
            child: child!,
          ),
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 400));

    final seen = <String>{};
    final list = find.byType(ListView).first;
    for (var step = 0; step < 20; step++) {
      for (final text in tester.widgetList<Text>(find.byType(Text))) {
        final value = text.data ?? text.textSpan?.toPlainText();
        if (value != null) seen.add(value);
      }
      await tester.drag(list, const Offset(0, -300));
      await tester.pump(const Duration(milliseconds: 100));
    }

    // Sanity: the scan actually reached the sections under test.
    expect(seen, contains('Cards, tiles, chips and badges'));
    expect(seen, contains('Citations'));

    final found = [
      for (final value in seen)
        for (final what in _violations(value)) '$what: "$value"',
    ];
    expect(found, isEmpty, reason: found.join('\n'));
  });
}
