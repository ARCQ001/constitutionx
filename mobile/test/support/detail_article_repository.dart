// A scripted Articles repository for detail tests: no network and no timers.
//
// Every detail fetch is recorded with its id and cancel token and waits until
// the test answers it. Like the real repository, a cancelled fetch ends in
// `ArticleRequestCancelled` — unless `ignoreCancel` is set, which stands for
// an answer already on its way. The list answers with an empty page. Every
// value is a fixture (REQ-AGT-003).

import 'dart:async';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/articles/domain/article_detail.dart';
import 'package:constitutionx/features/articles/domain/article_page.dart';
import 'package:constitutionx/features/articles/domain/article_repository.dart';
import 'package:constitutionx/features/articles/domain/article_summary.dart';
import 'package:dio/dio.dart';

/// One detail fetch, waiting for the test's answer.
class DetailFetch {
  DetailFetch(this.id, this.cancelToken);

  final String id;
  final CancelToken? cancelToken;
  final _answer = Completer<ArticleDetail>();

  void succeed(ArticleDetail detail) => _answer.complete(detail);

  void fail(AppErrorCode code) => _answer.completeError(AppError(code));
}

class DetailArticleRepository implements ArticleRepository {
  DetailArticleRepository({this.ignoreCancel = false});

  final bool ignoreCancel;
  final fetches = <DetailFetch>[];

  @override
  Future<ArticlePage> fetchArticles({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) async => ArticlePage(
    items: const [],
    page: page,
    pageSize: pageSize,
    total: 0,
    hasNext: false,
  );

  @override
  Future<ArticleDetail> fetchArticle(String id, {CancelToken? cancelToken}) {
    final fetch = DetailFetch(id, cancelToken);
    fetches.add(fetch);
    if (ignoreCancel || cancelToken == null) return fetch._answer.future;
    return Future.any([
      fetch._answer.future,
      cancelToken.whenCancel.then<ArticleDetail>(
        (_) => throw const ArticleRequestCancelled(),
      ),
    ]);
  }
}

/// A fixture Article's detail. [officialText] defaults to a fixture in the
/// REQ-CNT-010 form, never constitutional wording.
ArticleDetail fixtureDetail({
  String id = 'fixture-id-1',
  String number = '12X',
  String title = 'Fixture heading',
  VerificationStatus status = VerificationStatus.verified,
  String? officialText =
      '12X. Fixture heading.—Fixture _text_ [^1].\n'
      '---\n'
      '[^1]: Fixture note.',
  String version = '2026-05-01',
  DateTime? effectiveDate,
  String? part = 'III',
}) => ArticleDetail(
  id: id,
  number: number,
  title: title,
  verificationStatus: status,
  createdAt: DateTime.utc(2026, 10, 4, 9),
  updatedAt: DateTime.utc(2026, 10, 4, 9, 54, 3),
  part: part,
  reviewedAt: DateTime.utc(2026, 10, 4, 9, 54, 3),
  officialText: officialText,
  source: ArticleSource(
    id: 'fixture-source-id',
    authority: 'Fixture authority',
    document: 'Fixture document',
    version: version,
    sourceType: 'constitution',
    effectiveDate: effectiveDate ?? DateTime.utc(2026, 5, 1),
  ),
);
