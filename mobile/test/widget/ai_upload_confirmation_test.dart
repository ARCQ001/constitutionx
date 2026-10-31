// Wrong-file protection (owner instruction 2026-10-19): after a PDF is chosen, nothing is
// uploaded until the learner confirms a dialog showing the file name, size, where it came from
// and that its text goes to Gemini. Cancel sends nothing. Transport scripted.

import 'dart:typed_data';

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/ai_teacher/application/ai_teacher_controllers.dart';
import 'package:constitutionx/features/ai_teacher/data/document_picker.dart';
import 'package:constitutionx/features/ai_teacher/presentation/ai_documents_screen.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';
import '../support/part_iii_api.dart';
import '../support/progress_fakes.dart';

class _FixedPicker extends DocumentPicker {
  _FixedPicker(this.file);

  final PickedPdf file;

  @override
  Future<PickResult> pickPdf() async => Picked(file);
}

Future<FakeAuthApp> _open(WidgetTester tester) async {
  final file = PickedPdf('fixture-notes.pdf', Uint8List(1536 * 1024));
  final app = await FakeAuthApp.start(
    access: jwtFor('user-a'),
    overrides: [
      ...noProgress,
      documentPickerProvider.overrideWithValue(_FixedPicker(file)),
    ],
  );
  app.api
    ..on(
      'GET',
      '/ai-teacher/documents',
      (_) => json(200, {'data': <Object?>[], 'meta': <String, Object?>{}}),
    )
    ..on(
      'POST',
      '/ai-teacher/documents',
      (_) => json(202, {
        'data': {
          'id': 'd-1',
          'filename': 'fixture-notes.pdf',
          'byte_size': 1572864,
          'status': 'uploaded',
          'failure_reason': null,
          'page_count': null,
          'text_pages': null,
          'scanned_pages': null,
          'ocr_pages': null,
          'retain_until': '2026-11-18T00:00:00Z',
          'created_at': '2026-10-19T00:00:00Z',
          'label': 'Your document — not verified law',
        },
        'meta': {'duplicate': false},
      }),
    );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).push(AppRoutes.aiDocuments);
  await tester.pumpAndSettle();
  return app;
}

Future<void> _pump(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

void main() {
  testWidgets('the dialog names the file and cancel uploads nothing', (
    tester,
  ) async {
    final app = await _open(tester);
    await tester.tap(find.text('Upload PDF'));
    await _pump(tester); // the button shows a spinner while the dialog is open
    expect(find.text('Send this PDF for processing?'), findsOneWidget);
    expect(find.text('fixture-notes.pdf'), findsOneWidget);
    expect(find.text('1.5 MB · chosen from your phone'), findsOneWidget);
    expect(find.text(uploadExplanation), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await _pump(tester);
    expect(app.api.count('POST', '/ai-teacher/documents'), 0);
  });

  testWidgets('send uploads the chosen file', (tester) async {
    final app = await _open(tester);
    await tester.tap(find.text('Upload PDF'));
    await _pump(tester); // the button shows a spinner while the dialog is open
    await tester.tap(find.text('Send'));
    await _pump(tester);
    expect(app.api.count('POST', '/ai-teacher/documents'), 1);
  });
}
