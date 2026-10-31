/// AI Teacher state — REQ-FE-001, REQ-FE-003; section 15, section 16.3 (spec v3.5).
///
/// Saved conversations can be listed and reopened. The chat keeps one thread: the learner's message shows at once (pending), then the
/// server's reply replaces it. A refusal or an unverifiable answer is an error from the
/// server; the thread that recorded it is reloaded, so the refusal and its safe
/// suggestions come from the server, not from the app. Documents are listed with their
/// processing state and polled while any is still being processed.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../shared/models/view_state.dart';
import '../data/document_picker.dart';
import '../data/remote_ai_teacher_repository.dart';
import '../domain/ai_teacher.dart';

final aiTeacherRepositoryProvider = Provider<RemoteAiTeacherRepository>(
  (ref) => RemoteAiTeacherRepository(ref.watch(apiClientProvider)),
);

final documentPickerProvider = Provider<DocumentPicker>(
  (ref) => const DocumentPicker(),
);

// ------------------------------------------------------------------ chat

@immutable
class ChatState {
  const ChatState({
    this.threadId,
    this.messages = const [],
    this.sending = false,
    this.error,
    this.documentIds = const [],
  });

  final String? threadId;
  final List<AiMessage> messages;
  final bool sending;
  final AppError? error;

  /// The learner's ready documents this conversation asks about.
  final List<String> documentIds;

  ChatState copyWith({
    String? threadId,
    List<AiMessage>? messages,
    bool? sending,
    AppError? error,
    bool clearError = false,
    List<String>? documentIds,
  }) => ChatState(
    threadId: threadId ?? this.threadId,
    messages: messages ?? this.messages,
    sending: sending ?? this.sending,
    error: clearError ? null : error ?? this.error,
    documentIds: documentIds ?? this.documentIds,
  );
}

final aiChatProvider =
    NotifierProvider.autoDispose<AiChatController, ChatState>(
      AiChatController.new,
    );

class AiChatController extends Notifier<ChatState> {
  @override
  ChatState build() => const ChatState();

  /// Reopens a saved conversation; its saved answers keep their sources (C13).
  Future<void> open(String threadId) async {
    if (state.sending) return;
    try {
      final thread = await ref
          .read(aiTeacherRepositoryProvider)
          .thread(threadId);
      if (!ref.mounted) return;
      state = ChatState(
        threadId: thread.id,
        messages: thread.messages,
        documentIds: state.documentIds,
      );
    } on AppError catch (error) {
      if (!ref.mounted) return;
      state = state.copyWith(error: error);
    }
  }

  void startNew() {
    if (state.sending) return;
    state = ChatState(documentIds: state.documentIds);
  }

  void chooseDocuments(List<String> ids) =>
      state = state.copyWith(documentIds: List.unmodifiable(ids));

  Future<void> send(String text) async {
    final message = text.trim();
    if (message.isEmpty || state.sending) return;
    final pending = AiMessage(
      id: 'pending',
      fromLearner: true,
      content: message,
      outcome: null,
      answer: null,
      notice: null,
      pending: true,
    );
    final before = state.messages;
    state = state.copyWith(
      messages: [...before, pending],
      sending: true,
      clearError: true,
    );
    final outcome = await ref
        .read(aiTeacherRepositoryProvider)
        .ask(
          message: message,
          threadId: state.threadId,
          documentIds: state.documentIds,
        );
    if (!ref.mounted) return;
    switch (outcome) {
      case AskReplied(:final threadId, :final question, :final reply):
        state = state.copyWith(
          threadId: threadId,
          messages: [...before, question, reply],
          sending: false,
        );
      case AskRefused(:final error, :final threadId):
        await _afterRefusal(error, threadId, before);
    }
  }

  Future<void> _afterRefusal(
    AppError error,
    String? threadId,
    List<AiMessage> before,
  ) async {
    if (threadId != null &&
        (error.code == AppErrorCode.aiInsufficientEvidence ||
            error.code == AppErrorCode.aiCitationValidationFailed ||
            error.code == AppErrorCode.aiUpstreamTimeout)) {
      try {
        final thread = await ref
            .read(aiTeacherRepositoryProvider)
            .thread(threadId);
        if (!ref.mounted) return;
        state = state.copyWith(
          threadId: thread.id,
          messages: thread.messages,
          sending: false,
          error: error.code == AppErrorCode.aiInsufficientEvidence
              ? null
              : error,
        );
        return;
      } on AppError {
        // Fall through: show the original error.
      }
    }
    if (!ref.mounted) return;
    state = state.copyWith(messages: before, sending: false, error: error);
  }

  Future<String?> report(String messageId, String reason) async {
    try {
      await ref.read(aiTeacherRepositoryProvider).report(messageId, reason);
      return null;
    } on AppError catch (error) {
      return error.message;
    }
  }
}

// ------------------------------------------------------------------ documents

final aiDocumentsProvider =
    NotifierProvider.autoDispose<
      AiDocumentsController,
      ViewState<List<UserDocument>>
    >(AiDocumentsController.new);

class AiDocumentsController extends Notifier<ViewState<List<UserDocument>>> {
  static const pollEvery = Duration(seconds: 3);

  Timer? _poll;

  @override
  ViewState<List<UserDocument>> build() {
    ref.onDispose(() => _poll?.cancel());
    return const ViewState.initial();
  }

  Future<void> load({bool quiet = false}) async {
    if (!quiet) state = const ViewState.loading();
    try {
      final items = await ref.read(aiTeacherRepositoryProvider).documents();
      if (!ref.mounted) return;
      state = items.isEmpty
          ? const ViewState.empty()
          : ViewState.success(items);
      _schedule(items);
    } on AppError catch (error) {
      if (!ref.mounted || quiet) return;
      state = ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }

  void _schedule(List<UserDocument> items) {
    _poll?.cancel();
    if (items.any((d) => d.status.inProgress)) {
      _poll = Timer(pollEvery, () => load(quiet: true));
    }
  }

  /// Picks a PDF, asks [confirm] before anything leaves the phone, then uploads it; returns
  /// a message to show, or null when it was sent or the learner cancelled.
  Future<String?> pickAndUpload({
    required Future<bool> Function(PickedPdf file) confirm,
  }) async {
    final picked = await ref.read(documentPickerProvider).pickPdf();
    switch (picked) {
      case PickCancelled():
        return null;
      case PickFailed(:final message):
        return message;
      case Picked(:final file):
        if (!await confirm(file)) return null; // nothing uploaded
        try {
          await ref
              .read(aiTeacherRepositoryProvider)
              .upload(file.name, file.bytes);
          await load(quiet: true);
          return null;
        } on AppError catch (error) {
          return error.message;
        }
    }
  }

  Future<String?> delete(String id) async {
    try {
      await ref.read(aiTeacherRepositoryProvider).deleteDocument(id);
      await load(quiet: true);
      return null;
    } on AppError catch (error) {
      return error.message;
    }
  }
}
