/// Learn repository contract — REQ-FE-001; ADR 0013 ("API contract").
///
/// The `Repository` layer of `Widget -> Notifier -> UseCase -> Repository ->
/// RemoteDataSource -> API`, in domain entities only: no `Response`, no map,
/// no envelope.
library;

import 'package:dio/dio.dart';

import 'learn_module.dart';

/// Reads served Learn modules. Implementations map their own failures to
/// `AppError` before returning, so callers never see a transport exception. A
/// request whose [CancelToken] was cancelled ends in [LearnRequestCancelled]
/// instead: nobody is waiting for it.
abstract interface class LearnRepository {
  /// One page of modules, in the server's order (`order_index`, then id).
  ///
  /// [page] is 1-based and [pageSize] defaults to the server's 20 (section
  /// 9.4). Throws `AppError` on failure.
  Future<LearnModulePage> fetchModules({
    int page,
    int pageSize,
    CancelToken? cancelToken,
  });

  /// One module with its source and linked Articles. A module the server does
  /// not serve is `AppError(AppErrorCode.notFound)`, which no retry can fix.
  Future<LearnModuleDetail> fetchModule(String id, {CancelToken? cancelToken});
}

/// A request cancelled because its screen went away (REQ-FE-010).
final class LearnRequestCancelled implements Exception {
  const LearnRequestCancelled();
}
