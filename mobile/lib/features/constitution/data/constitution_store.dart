/// The device copy of the Constitution and each reader's place in it —
/// section 31 (offline reading), ADR 0019.
///
/// - Served documents are kept exactly as the server sent them, keyed and
///   labelled with their edition, so an offline read always says which edition
///   it is. They are official text, not user data.
/// - Reading positions belong to the signed-in user (`owner`) and go with the
///   rest of their data on sign-out or deletion (`AppDatabase.purgeOwner`).
/// - The reader's text size is a device preference.
library;

import 'dart:convert';

import 'package:drift/drift.dart';

import '../../../core/cache/app_database.dart';
import '../domain/constitution.dart';

class CachedDocument {
  const CachedDocument({
    required this.json,
    required this.edition,
    required this.savedAt,
  });

  final Json json;
  final String edition;
  final DateTime savedAt;
}

class ReadingPosition {
  const ReadingPosition({
    required this.itemKey,
    required this.label,
    required this.offset,
  });

  /// `article:<id>` or `unit:<id>`.
  final String itemKey;
  final String label;
  final double offset;
}

class ConstitutionStore {
  ConstitutionStore(this._db, {DateTime Function()? clock})
    : _clock = clock ?? DateTime.now;

  final AppDatabase _db;
  final DateTime Function() _clock;

  static const textScaleKey = 'reader.text_scale';
  static const summaryLanguageKey = 'reader.summary_language';

  Future<void> save(String key, Json json, {required String edition}) => _db
      .into(_db.cachedContent)
      .insertOnConflictUpdate(
        CachedContentCompanion.insert(
          key: key,
          edition: edition,
          json: jsonEncode(json),
          savedAtMs: _clock().millisecondsSinceEpoch,
        ),
      );

  Future<void> saveAll(
    Map<String, Json> documents, {
    required String edition,
  }) => _db.batch((batch) {
    final now = _clock().millisecondsSinceEpoch;
    batch.insertAllOnConflictUpdate(_db.cachedContent, [
      for (final entry in documents.entries)
        CachedContentCompanion.insert(
          key: entry.key,
          edition: edition,
          json: jsonEncode(entry.value),
          savedAtMs: now,
        ),
    ]);
  });

  Future<CachedDocument?> read(String key) async {
    final row = await (_db.select(
      _db.cachedContent,
    )..where((r) => r.key.equals(key))).getSingleOrNull();
    if (row == null) return null;
    final decoded = jsonDecode(row.json);
    if (decoded is! Json) return null;
    return CachedDocument(
      json: decoded,
      edition: row.edition,
      savedAt: DateTime.fromMillisecondsSinceEpoch(row.savedAtMs),
    );
  }

  /// How many Articles the device holds for reading offline.
  Future<int> countArticles() async {
    final count = _db.cachedContent.key.count();
    final query = _db.selectOnly(_db.cachedContent)
      ..addColumns([count])
      ..where(_db.cachedContent.key.like('article:%'));
    return (await query.getSingle()).read(count) ?? 0;
  }

  Future<void> savePosition(String owner, ReadingPosition position) => _db
      .into(_db.readingPositions)
      .insert(
        ReadingPositionsCompanion.insert(
          ownerId: owner,
          itemKey: position.itemKey,
          label: position.label,
          offset: Value(position.offset),
          updatedAtMs: _clock().millisecondsSinceEpoch,
        ),
        onConflict: DoUpdate(
          (old) => ReadingPositionsCompanion(
            label: Value(position.label),
            offset: Value(position.offset),
            updatedAtMs: Value(_clock().millisecondsSinceEpoch),
          ),
          target: [_db.readingPositions.ownerId, _db.readingPositions.itemKey],
        ),
      );

  Future<ReadingPosition?> position(String owner, String itemKey) async {
    final row =
        await (_db.select(_db.readingPositions)..where(
              (r) => r.ownerId.equals(owner) & r.itemKey.equals(itemKey),
            ))
            .getSingleOrNull();
    return row == null
        ? null
        : ReadingPosition(
            itemKey: row.itemKey,
            label: row.label,
            offset: row.offset,
          );
  }

  /// The user's most recent place: "Continue reading".
  Future<ReadingPosition?> latest(String owner) async {
    final row =
        await (_db.select(_db.readingPositions)
              ..where((r) => r.ownerId.equals(owner))
              ..orderBy([(r) => OrderingTerm.desc(r.updatedAtMs)])
              ..limit(1))
            .getSingleOrNull();
    return row == null
        ? null
        : ReadingPosition(
            itemKey: row.itemKey,
            label: row.label,
            offset: row.offset,
          );
  }

  Future<double> textScale() async {
    final row = await (_db.select(
      _db.localSettings,
    )..where((r) => r.key.equals(textScaleKey))).getSingleOrNull();
    return double.tryParse(row?.value ?? '') ?? 1.0;
  }

  Future<void> setTextScale(double scale) => _db
      .into(_db.localSettings)
      .insertOnConflictUpdate(
        LocalSettingsCompanion.insert(
          key: textScaleKey,
          value: scale.toStringAsFixed(2),
        ),
      );

  Future<String?> summaryLanguage() async {
    final row = await (_db.select(
      _db.localSettings,
    )..where((r) => r.key.equals(summaryLanguageKey))).getSingleOrNull();
    return row?.value;
  }

  Future<void> setSummaryLanguage(String language) => _db
      .into(_db.localSettings)
      .insertOnConflictUpdate(
        LocalSettingsCompanion.insert(key: summaryLanguageKey, value: language),
      );
}
