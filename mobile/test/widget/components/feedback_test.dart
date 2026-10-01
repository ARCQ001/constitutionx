// Feedback, state and citation component tests — REQ-DS-003, REQ-CIT-004,
// REQ-UIX-002, REQ-UIX-009, REQ-UIX-010, REQ-A11Y-004, REQ-A11Y-006.
//
// Split from the component suite to stay inside the 400-line limit
// (REQ-ARCH-003).

import 'package:constitutionx/core/theme/app_spacing.dart';
import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/components/app_citation_list.dart';
import 'package:constitutionx/shared/components/app_empty_state.dart';
import 'package:constitutionx/shared/components/app_error_state.dart';
import 'package:constitutionx/shared/components/app_navigation.dart';
import 'package:constitutionx/shared/components/app_progress_indicator.dart';
import 'package:constitutionx/shared/models/citation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _host(Widget child, {Brightness brightness = Brightness.light}) {
  return MaterialApp(
    theme: brightness == Brightness.light ? AppTheme.light() : AppTheme.dark(),
    home: Scaffold(body: Center(child: child)),
  );
}

void main() {
  group('AppCitationList', () {
    const textCitation = Citation(
      citationId: 'cit-1',
      chunkId: 'chunk-1',
      sourceId: 'src-1',
      document: 'Fixture document',
      authority: 'Fixture authority',
      version: '1.0',
      article: '00',
    );

    const mediaCitation = Citation(
      citationId: 'cit-2',
      chunkId: 'chunk-2',
      sourceId: 'src-2',
      document: 'Fixture transcript',
      authority: 'Fixture authority',
      version: '2.1',
      mediaId: 'media-1',
      startSeconds: 92,
    );

    testWidgets('shows the Article and version', (tester) async {
      await tester.pumpWidget(
        _host(const AppCitationList(citations: [textCitation])),
      );

      expect(find.text('Article 00 · v1.0'), findsOneWidget);
      expect(find.text('Sources'), findsOneWidget);
    });

    testWidgets('never renders an identifier (REQ-UIX-002)', (tester) async {
      await tester.pumpWidget(
        _host(const AppCitationList(citations: [textCitation, mediaCitation])),
      );

      final rendered = tester
          .widgetList<Text>(find.byType(Text))
          .map((t) => t.data ?? '')
          .join(' | ');
      for (final id in ['cit-1', 'chunk-1', 'src-1', 'media-1']) {
        expect(rendered, isNot(contains(id)));
      }
    });

    testWidgets('a video citation shows its timestamp (REQ-VID-019)', (
      tester,
    ) async {
      await tester.pumpWidget(
        _host(const AppCitationList(citations: [mediaCitation])),
      );

      expect(find.text('Fixture transcript · v2.1 · 1:32'), findsOneWidget);
      expect(find.byIcon(Icons.play_circle_outline), findsOneWidget);
    });

    testWidgets('falls back to the document when there is no Article', (
      tester,
    ) async {
      const noArticle = Citation(
        citationId: 'c',
        chunkId: 'k',
        sourceId: 's',
        document: 'Fixture document',
        authority: 'Fixture authority',
        version: '3.0',
      );
      await tester.pumpWidget(
        _host(const AppCitationList(citations: [noArticle])),
      );

      expect(find.text('Fixture document · v3.0'), findsOneWidget);
    });

    testWidgets('renders nothing when there are no citations', (tester) async {
      await tester.pumpWidget(const _EmptyCitationHost());

      expect(find.text('Sources'), findsNothing);
    });

    testWidgets('reports whether a citation came from media', (tester) async {
      expect(textCitation.isFromMedia, isFalse);
      expect(mediaCitation.isFromMedia, isTrue);
    });
  });

  group('AppEmptyState and AppErrorState', () {
    testWidgets('the empty state has icon, message and action (REQ-UIX-009)', (
      tester,
    ) async {
      var acted = 0;
      await tester.pumpWidget(
        _host(
          AppEmptyState(
            title: 'Nothing here',
            message: 'It will appear once loaded.',
            actionLabel: 'Reload',
            onAction: () => acted++,
          ),
        ),
      );

      expect(find.text('Nothing here'), findsOneWidget);
      expect(find.text('It will appear once loaded.'), findsOneWidget);
      await tester.tap(find.text('Reload'));
      expect(acted, 1);
    });

    testWidgets(
      'the error state pairs its colour with an icon (REQ-A11Y-006)',
      (tester) async {
        await tester.pumpWidget(
          _host(AppErrorState(message: 'Please try again.', onRetry: () {})),
        );

        expect(find.byIcon(Icons.error_outline), findsOneWidget);
        expect(find.text('Please try again.'), findsOneWidget);
        expect(find.text('Try again'), findsOneWidget);
      },
    );

    testWidgets('empty and error actions span the content width', (
      tester,
    ) async {
      // These states opt in to a full-width action explicitly. Before
      // isFullWidth was honoured they got it only through an AppButton layout
      // bug; this keeps the appearance verified on device.
      const contentWidth =
          800 - 2 * AppSpacing.lg; // test surface minus padding

      await tester.pumpWidget(
        _host(
          AppEmptyState(
            title: 'Nothing here',
            message: 'It will appear once loaded.',
            actionLabel: 'Reload',
            onAction: () {},
          ),
        ),
      );
      expect(tester.getSize(find.byType(AppButton)).width, contentWidth);

      await tester.pumpWidget(
        _host(AppErrorState(message: 'Please try again.', onRetry: () {})),
      );
      expect(tester.getSize(find.byType(AppButton)).width, contentWidth);
    });

    testWidgets('the error state omits retry when none is offered', (
      tester,
    ) async {
      await tester.pumpWidget(
        _host(const AppErrorState(message: 'Signed out.')),
      );

      expect(find.text('Try again'), findsNothing);
    });

    testWidgets('the error action shows refresh unless the screen names its '
        'own next step (ADR 0007; S10-D8)', (tester) async {
      await tester.pumpWidget(
        _host(AppErrorState(message: 'Please try again.', onRetry: () {})),
      );
      expect(find.byIcon(Icons.refresh), findsOneWidget);

      var acted = 0;
      await tester.pumpWidget(
        _host(
          AppErrorState(
            message: 'Your session expired.',
            onRetry: () => acted++,
            retryLabel: 'Sign in',
            retryIcon: Icons.login,
          ),
        ),
      );
      expect(find.byIcon(Icons.login), findsOneWidget);
      expect(find.byIcon(Icons.refresh), findsNothing);
      await tester.tap(find.text('Sign in'));
      expect(acted, 1);
    });
  });

  group('progress indicators', () {
    testWidgets('the linear bar announces its value (REQ-A11Y-004)', (
      tester,
    ) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(
        _host(
          const AppLinearProgress(
            value: 0.62,
            semanticLabel: 'Lesson progress',
          ),
        ),
      );

      expect(tester.getSemantics(find.byType(AppLinearProgress)).value, '62%');
      handle.dispose();
    });

    testWidgets('a value outside 0..1 is clamped, not thrown', (tester) async {
      await tester.pumpWidget(
        _host(const AppLinearProgress(value: 5, semanticLabel: 'Progress')),
      );

      expect(tester.takeException(), isNull);
    });

    testWidgets('the XP ring shows its centre label', (tester) async {
      await tester.pumpWidget(
        _host(
          const AppXpRing(
            progress: 0.4,
            centerLabel: 'Lv 3',
            semanticLabel: 'Progress to level 4',
          ),
        ),
      );

      expect(find.text('Lv 3'), findsOneWidget);
    });
  });

  group('AppAvatar', () {
    testWidgets('falls back to initials without an image', (tester) async {
      await tester.pumpWidget(
        _host(const AppAvatar(displayName: 'Avinash Yadav')),
      );

      expect(find.text('AY'), findsOneWidget);
    });

    testWidgets('handles a single-word name', (tester) async {
      await tester.pumpWidget(_host(const AppAvatar(displayName: 'Avinash')));

      expect(find.text('A'), findsOneWidget);
    });

    testWidgets('handles an empty name without crashing', (tester) async {
      await tester.pumpWidget(_host(const AppAvatar(displayName: '   ')));

      expect(find.text('?'), findsOneWidget);
    });
  });
}

class _EmptyCitationHost extends StatelessWidget {
  const _EmptyCitationHost();

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      theme: AppTheme.light(),
      home: const Scaffold(body: AppCitationList(citations: [])),
    );
  }
}
