/// The AI Teacher over the API — section 9.7 (spec v3.5), REQ-API-005.
///
/// A refusal (`AI_INSUFFICIENT_EVIDENCE`) or an unverifiable answer
/// (`AI_CITATION_VALIDATION_FAILED`) is an error, never a fake success; the server still
/// records it in the thread and names the thread in `Location`, so the screen can show
/// the refusal and its safe suggestions from the thread itself.
library;

import 'dart:async';
import 'dart:typed_data';

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../domain/ai_teacher.dart';
import 'ai_teacher_wire.dart';

const aiTeacherPath = '/ai-teacher';
const askTimeout = Duration(seconds: 55);

sealed class AskOutcome {
  const AskOutcome();
}

final class AskReplied extends AskOutcome {
  const AskReplied(this.threadId, this.question, this.reply);

  final String threadId;
  final AiMessage question;
  final AiMessage reply;
}

/// Refused or failed; [threadId] names the thread that recorded it, when known.
final class AskRefused extends AskOutcome {
  const AskRefused(this.error, this.threadId);

  final AppError error;
  final String? threadId;
}

class RemoteAiTeacherRepository {
  const RemoteAiTeacherRepository(this._dio);

  final Dio _dio;

  Future<AskOutcome> ask({
    required String message,
    String? threadId,
    List<String> documentIds = const [],
  }) async {
    try {
      final response = await _dio.post<Object?>(
        '$aiTeacherPath/messages',
        data: {
          'message': message,
          'thread_id': ?threadId,
          if (documentIds.isNotEmpty) 'document_ids': documentIds,
        },
        // The server's whole-answer deadline is 45 s (ADR 0016); wait a little longer.
        options: Options(receiveTimeout: askTimeout),
      );
      try {
        final (thread, question, reply) = replyFromJson(response.data);
        return AskReplied(thread, question, reply);
      } on FormatException {
        // Malformed, e.g. an answer without sources (REQ-CIT-004): never shown.
        return AskRefused(const AppError(AppErrorCode.internal), threadId);
      } on TypeError {
        return AskRefused(const AppError(AppErrorCode.internal), threadId);
      }
    } on DioException catch (error) {
      final appError =
          appErrorFor(error) ?? const AppError(AppErrorCode.offline);
      final location = error.response?.headers.value('location');
      final named = location == null
          ? threadId
          : Uri.parse(location).pathSegments.last;
      return AskRefused(appError, named);
    }
  }

  Future<List<AiThreadItem>> threads() async {
    final body = await _call(() => _dio.get<Object?>('$aiTeacherPath/threads'));
    return _decode(() => threadsFromJson(body));
  }

  Future<AiThread> thread(String id) async {
    final body = await _call(
      () => _dio.get<Object?>(
        '$aiTeacherPath/threads/${Uri.encodeComponent(id)}',
      ),
    );
    return _decode(() => threadFromJson(body));
  }

  Future<void> report(String messageId, String reason) async {
    await _call(
      () => _dio.post<Object?>(
        '$aiTeacherPath/messages/$messageId/report',
        data: {'reason': reason},
      ),
    );
  }

  Future<List<UserDocument>> documents() async {
    final body = await _call(
      () => _dio.get<Object?>('$aiTeacherPath/documents'),
    );
    return _decode(() => documentsFromJson(body));
  }

  Future<UserDocument> upload(String filename, Uint8List bytes) async {
    final body = await _call(
      () => _dio.post<Object?>(
        '$aiTeacherPath/documents',
        queryParameters: {'filename': filename},
        data: Stream<List<int>>.value(bytes),
        options: Options(
          contentType: 'application/pdf',
          headers: {Headers.contentLengthHeader: bytes.length},
          sendTimeout: const Duration(seconds: 60),
        ),
      ),
    );
    return _decode(
      () => documentFromJson((body as Map<String, Object?>?)?['data']),
    );
  }

  Future<void> deleteDocument(String id) async {
    await _call(() => _dio.delete<Object?>('$aiTeacherPath/documents/$id'));
  }

  Future<Object?> _call(Future<Response<Object?>> Function() call) async {
    try {
      return (await call()).data;
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const AppError(AppErrorCode.offline);
    }
  }

  static T _decode<T>(T Function() parse) {
    try {
      return parse();
    } on FormatException {
      throw const AppError(AppErrorCode.internal);
    } on TypeError {
      throw const AppError(AppErrorCode.internal);
    }
  }
}
