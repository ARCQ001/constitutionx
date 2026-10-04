// A scripted Articles repository for paging tests: no network and no timers.
//
// Every fetch is recorded with its page, size and cancel token, and waits
// until the test answers it, so a test decides exactly when each page lands
// and can see what is in flight. Like the real repository, a cancelled fetch
// ends in `ArticleRequestCancelled` — unless `ignoreCancel` is set, which
// stands for an answer that was already on its way. Every Article is a
// fixture, never constitutional wording (REQ-AGT-003).

import 'dart:async';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/articles/domain/article_detail.dart';
import 'package:constitutionx/features/articles/domain/article_page.dart';
import 'package:constitutionx/features/articles/domain/article_repository.dart';
import 'package:constitutionx/features/articles/domain/article_summary.dart';
import 'package:dio/dio.dart';

/// One fetch, waiting for the test's answer.
class PageFetch {
  PageFetch(this.page, this.pageSize, this.cancelToken);

  final int page;
  final int pageSize;
  final CancelToken? cancelToken;
  final _answer = Completer<ArticlePage>();

  bool get isAnswered => _answer.isCompleted;

  /// Answers with [count] fixture Articles for this page.
  void succeed(int count, {required bool hasNext}) =>
      _answer.complete(fixturePage(page, count, hasNext: hasNext));

  void fail(AppErrorCode code) => _answer.completeError(AppError(code));
}

class PagedArticleRepository implements ArticleRepository {
  PagedArticleRepository({this.ignoreCancel = false});

  final bool ignoreCancel;
  final fetches = <PageFetch>[];

  /// The pages asked for, in order.
  List<int> get pages => [for (final f in fetches) f.page];

  @override
  Future<ArticlePage> fetchArticles({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) {
    final fetch = PageFetch(page, pageSize, cancelToken);
    fetches.add(fetch);
    if (ignoreCancel || cancelToken == null) return fetch._answer.future;
    return Future.any([
      fetch._answer.future,
      cancelToken.whenCancel.then<ArticlePage>(
        (_) => throw const ArticleRequestCancelled(),
      ),
    ]);
  }

  @override
  Future<ArticleDetail> fetchArticle(String id, {CancelToken? cancelToken}) =>
      throw const AppError(AppErrorCode.notFound);
}

/// The id of fixture Article [index] (0-based) on [page].
String fixtureId(int page, int index) => 'fixture-p$page-$index';

/// [count] fixture Articles for [page], numbered so pages never collide.
ArticlePage fixturePage(int page, int count, {required bool hasNext}) =>
    ArticlePage(
      items: [
        for (var i = 0; i < count; i++)
          ArticleSummary(
            id: fixtureId(page, i),
            number: '${page * 100 + i}',
            title: 'Fixture article $page.$i',
            verificationStatus: VerificationStatus.verified,
            part: 'Part 0',
          ),
      ],
      page: page,
      pageSize: 20,
      total: 0,
      hasNext: hasNext,
    );
