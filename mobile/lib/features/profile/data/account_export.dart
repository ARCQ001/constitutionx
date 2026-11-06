/// "Download my data" — REQ-ACC-008 (spec v3.5, C9; owner decision 2026-10-19).
///
/// Fetches `GET /auth/me/export` (the caller's own data, once per 24 hours) and saves it as a
/// JSON file in the phone's Downloads through the app's platform channel (MediaStore on
/// Android 10+, no storage permission). Nothing is cached in the app.
library;

import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../core/network/api_error_mapper.dart';
import '../../ai_teacher/data/document_picker.dart';

/// Saves bytes as a download; returns where it went. Replaced in widget tests.
typedef SaveDownload =
    Future<String> Function(String name, Uint8List bytes, String mime);

Future<String> _saveWithChannel(
  String name,
  Uint8List bytes,
  String mime,
) async {
  const channel = MethodChannel(DocumentPicker.channelName);
  try {
    final where = await channel.invokeMethod<String>('saveDownload', {
      'name': name,
      'bytes': bytes,
      'mime': mime,
    });
    return where ?? 'Download/$name';
  } on PlatformException {
    throw const AppError(AppErrorCode.internal);
  }
}

final saveDownloadProvider = Provider<SaveDownload>((ref) => _saveWithChannel);

final accountExporterProvider = Provider<AccountExporter>(
  (ref) => AccountExporter(
    ref.watch(apiClientProvider),
    ref.watch(saveDownloadProvider),
  ),
);

class AccountExporter {
  const AccountExporter(this._dio, this._save);

  final Dio _dio;
  final SaveDownload _save;

  /// Downloads the export and saves it; returns where it was saved.
  Future<String> export({DateTime? now}) async {
    final Object? body;
    try {
      body = (await _dio.get<Object?>('/auth/me/export')).data;
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const AppError(AppErrorCode.offline);
    }
    final data = switch (body) {
      {'data': final Map<String, Object?> data} => data,
      _ => throw const AppError(AppErrorCode.internal),
    };
    final day = (now ?? DateTime.now()).toIso8601String().substring(0, 10);
    final text = const JsonEncoder.withIndent('  ').convert(data);
    return _save(
      'constitutionx-my-data-$day.json',
      Uint8List.fromList(utf8.encode(text)),
      'application/json',
    );
  }
}
