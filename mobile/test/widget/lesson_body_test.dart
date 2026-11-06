// A reviewed lesson body laid out for reading (headings, paragraphs, lists,
// sources, amendment notes apart). Every string is a visible fixture.

import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/features/learn/presentation/lesson_body.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

const _body =
    '## Fixture heading\n\n'
    'Fixture paragraph.\n\n'
    '• Fixture item one\n• Fixture item two\n\n'
    'Sources: Art. 19(1), PDF pp. 40–41.\n\n'
    'Amendment note: Fixture amendment note.\n\n'
    'Note: Fixture edition note.';

Future<void> _show(WidgetTester tester, String body) => tester.pumpWidget(
  MaterialApp(
    theme: AppTheme.light(),
    home: Scaffold(
      body: SingleChildScrollView(child: LessonBody(body: body)),
    ),
  ),
);

void main() {
  testWidgets('blocks become headings, paragraphs, a list, sources and notes', (
    tester,
  ) async {
    final semantics = tester.ensureSemantics();
    await _show(tester, _body);

    expect(find.text('Fixture heading'), findsOneWidget);
    expect(
      tester.getSemantics(find.text('Fixture heading')),
      matchesSemantics(isHeader: true, label: 'Fixture heading'),
    );
    expect(find.text('Fixture item one'), findsOneWidget);
    expect(find.text('Fixture item two'), findsOneWidget);
    expect(find.text('Sources: Art. 19(1), PDF pp. 40–41.'), findsOneWidget);
    expect(
      find.text('Amendment note: Fixture amendment note.'),
      findsOneWidget,
    );
    expect(find.text('Note: Fixture edition note.'), findsOneWidget);
    semantics.dispose();
  });

  testWidgets('text without markers is shown as plain paragraphs', (
    tester,
  ) async {
    await _show(tester, 'First paragraph.\n\nSecond paragraph.');
    expect(find.text('First paragraph.'), findsOneWidget);
    expect(find.text('Second paragraph.'), findsOneWidget);
  });
}
