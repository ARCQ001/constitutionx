// The AI Teacher — section 15, section 16.3 (spec v3.5), REQ-CIT-004, REQ-PLAY-018/020,
// REQ-API-005.
//
// The whole app over the real AI Teacher repository and network stack; only the transport
// is scripted. Every string is a visible fixture.

import 'dart:convert';

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/features/ai_teacher/data/ai_teacher_wire.dart';
import 'package:constitutionx/features/ai_teacher/presentation/ai_message_card.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';
import '../support/part_iii_api.dart';
import '../support/progress_fakes.dart';

const _notice = 'AI-generated from the sources shown. Fixture notice.';

Map<String, Object?> _citation() => {
  'citation_id': 'c-1',
  'chunk_id': 'chunk-21',
  'source_id': 'source-1',
  'document': 'Fixture constitution',
  'authority': 'Fixture authority',
  'version': 'fixture',
  'article': '21',
  'part': 'III',
  'clause': null,
  'page': 11,
  'media_id': null,
  'start_seconds': null,
  'effective_date': null,
};

Map<String, Object?> _message({
  required String id,
  required String role,
  required String content,
  String? outcome,
  Map<String, Object?>? answer,
}) => {
  'id': id,
  'role': role,
  'content': content,
  'outcome': outcome,
  'answer': answer,
  'created_at': '2026-10-17T10:00:00Z',
  'notice': role == 'assistant' ? _notice : null,
  'document_label': null,
};

Map<String, Object?> _answer({
  List<Object?>? citations,
  List<Object?> documents = const [],
  List<String> followUps = const [],
  String text = 'Fixture: Article 21 protects life and personal liberty.',
}) => {
  'answer': text,
  'claims': <Object?>[],
  'citations': citations ?? [_citation()],
  'document_citations': documents,
  'confidence': 'high',
  'follow_up_questions': followUps,
  'language': 'en',
};

ResponseBody _refused(String code, String threadId) => ResponseBody.fromString(
  jsonEncode(envelope(code)),
  code == 'AI_INSUFFICIENT_EVIDENCE' ? 422 : 502,
  headers: {
    Headers.contentTypeHeader: [Headers.jsonContentType],
    'location': ['/api/v1/ai-teacher/threads/$threadId'],
  },
);

Future<FakeAuthApp> _open(WidgetTester tester) async {
  final app = await FakeAuthApp.start(
    access: jwtFor('user-a'),
    overrides: noProgress,
  );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).push(AppRoutes.aiTeacher);
  await tester.pumpAndSettle();
  return app;
}

Future<void> _ask(WidgetTester tester, String text) async {
  await tester.enterText(find.byType(TextField), text);
  await tester.tap(find.byTooltip('Send'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'an answer shows its sources, the AI notice and a report control',
    (tester) async {
      final app = await _open(tester);
      app.api.on(
        'POST',
        '/ai-teacher/messages',
        (_) => json(201, {
          'data': {
            'thread_id': 't-1',
            'user_message': _message(
              id: 'm-1',
              role: 'user',
              content: 'What is Article 21?',
            ),
            'reply': _message(
              id: 'm-2',
              role: 'assistant',
              content: 'x',
              outcome: 'answered',
              answer: _answer(),
            ),
          },
          'meta': <String, Object?>{},
        }),
      );

      await _ask(tester, 'What is Article 21?');

      expect(find.text('What is Article 21?'), findsOneWidget);
      expect(
        find.text('Fixture: Article 21 protects life and personal liberty.'),
        findsOneWidget,
      );
      expect(find.text('Article 21 · vfixture'), findsOneWidget); // REQ-CIT-004
      expect(find.text(_notice), findsOneWidget); // REQ-PLAY-020
      expect(
        find.byTooltip('Report this answer'),
        findsOneWidget,
      ); // REQ-PLAY-018
    },
  );

  testWidgets('a saved conversation is listed and reopened with its sources', (
    tester,
  ) async {
    final app = await _open(tester);
    app.api
      ..on(
        'GET',
        '/ai-teacher/threads',
        (_) => json(200, {
          'data': [
            {
              'id': 't-9',
              'title': 'What is Article 21?',
              'updated_at': '2026-10-18T10:00:00Z',
            },
          ],
          'meta': <String, Object?>{},
        }),
      )
      ..on(
        'GET',
        '/ai-teacher/threads/t-9',
        (_) => json(200, {
          'data': {
            'id': 't-9',
            'title': 'What is Article 21?',
            'messages': [
              _message(id: 'm-1', role: 'user', content: 'What is Article 21?'),
              _message(
                id: 'm-2',
                role: 'assistant',
                content: 'x',
                outcome: 'answered',
                answer: _answer(),
              ),
            ],
          },
          'meta': <String, Object?>{},
        }),
      );

    await tester.tap(find.byTooltip('Conversations'));
    await tester.pumpAndSettle();
    expect(find.text('New conversation'), findsOneWidget);
    await tester.tap(find.text('What is Article 21?'));
    await tester.pumpAndSettle();

    expect(
      find.text('Fixture: Article 21 protects life and personal liberty.'),
      findsOneWidget,
    );
    expect(find.text('Article 21 · vfixture'), findsOneWidget);

    await tester.tap(find.byTooltip('Conversations'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('New conversation'));
    await tester.pumpAndSettle();
    expect(find.text('Ask about the Constitution'), findsOneWidget);
  });

  testWidgets('a refusal comes from the thread, with its safe suggestions', (
    tester,
  ) async {
    final app = await _open(tester);
    app.api
      ..on(
        'POST',
        '/ai-teacher/messages',
        (_) => _refused('AI_INSUFFICIENT_EVIDENCE', 't-9'),
      )
      ..on(
        'GET',
        '/ai-teacher/threads/t-9',
        (_) => json(200, {
          'data': {
            'id': 't-9',
            'title': 'x',
            'messages': [
              _message(id: 'm-1', role: 'user', content: 'Who won the cup?'),
              _message(
                id: 'm-2',
                role: 'assistant',
                content:
                    "I couldn't find enough source material to answer that reliably.",
                outcome: 'insufficient_evidence',
                answer: _answer(
                  citations: [],
                  text:
                      "I couldn't find enough source material to answer that reliably.",
                  followUps: ['What does Article 14 say?'],
                ),
              ),
            ],
          },
          'meta': <String, Object?>{},
        }),
      );

    await _ask(tester, 'Who won the cup?');

    expect(
      find.text(
        "I couldn't find enough source material to answer that reliably.",
      ),
      findsOneWidget,
    );
    expect(find.text('What does Article 14 say?'), findsOneWidget);
  });

  testWidgets('an answer that arrives without sources is never shown', (
    tester,
  ) async {
    final app = await _open(tester);
    app.api.on(
      'POST',
      '/ai-teacher/messages',
      (_) => json(201, {
        'data': {
          'thread_id': 't-1',
          'user_message': _message(id: 'm-1', role: 'user', content: 'Q'),
          'reply': _message(
            id: 'm-2',
            role: 'assistant',
            content: 'x',
            outcome: 'answered',
            answer: _answer(citations: [], text: 'Fixture unsourced claim'),
          ),
        },
        'meta': <String, Object?>{},
      }),
    );

    await _ask(tester, 'Q');

    expect(find.text('Fixture unsourced claim'), findsNothing);
    expect(
      find.text('Something went wrong on our side. Please try again.'),
      findsOneWidget,
    );
  });

  testWidgets('a document citation is labelled as the learner\'s own source', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light(),
        home: Scaffold(
          body: AiMessageCard(
            message: messageFromJson(
              _message(
                id: 'm-3',
                role: 'assistant',
                content: 'x',
                outcome: 'answered',
                answer: _answer(
                  citations: [],
                  text: 'Your document says so.',
                  documents: [
                    {
                      'citation_id': 'd-1',
                      'source_kind': 'user_document',
                      'document_id': 'doc-1',
                      'filename': 'notes.pdf',
                      'chunk_id': 'dc-1',
                      'page_from': 3,
                      'page_to': 4,
                    },
                  ],
                ),
              ),
            ),
            onFollowUp: (_) {},
            onReport: () {},
          ),
        ),
      ),
    );
    expect(find.text(documentSourceLabel), findsOneWidget);
    expect(find.text('notes.pdf · pp. 3–4'), findsOneWidget);
  });

  testWidgets('a deleted or expired document is shown as no longer available', (
    tester,
  ) async {
    const note =
        'A document this answer used has been deleted or has expired. '
        'Its citations are no longer available.';
    final json =
        _message(
          id: 'm-4',
          role: 'assistant',
          content: 'x',
          outcome: 'answered',
          answer: _answer(
            citations: [],
            text: 'Your document says so.',
            documents: [
              {
                'citation_id': 'd-1',
                'source_kind': 'user_document',
                'document_id': 'doc-1',
                'filename': 'notes.pdf',
                'chunk_id': 'dc-1',
                'page_from': 3,
                'page_to': 4,
              },
            ],
          ),
        )..addAll({
          'unavailable_document_ids': ['doc-1'],
          'unavailable_note': note,
        });
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light(),
        home: Scaffold(
          body: AiMessageCard(
            message: messageFromJson(json),
            onFollowUp: (_) {},
            onReport: () {},
          ),
        ),
      ),
    );
    expect(find.text('Your document says so.'), findsOneWidget); // answer kept
    expect(find.text('notes.pdf · no longer available'), findsOneWidget);
    expect(find.text('notes.pdf · pp. 3–4'), findsNothing);
    expect(find.text(note), findsOneWidget);
  });
}
