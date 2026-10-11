/// Load-Learn use cases — REQ-FE-001.
///
/// The `UseCase` layer between the Learn controllers and the repository. Thin
/// on purpose, like the Articles use cases: they forward to the repository,
/// and give the rules that will grow here (the offline cache, section 31; the
/// progress slice) a home that is not the Notifier and not the widget.
library;

import 'package:dio/dio.dart';

import '../domain/learn_module.dart';
import '../domain/learn_repository.dart';

/// One page of served modules.
class LoadLearnModules {
  const LoadLearnModules(this._repository);

  final LearnRepository _repository;

  /// Throws `AppError` on failure, and `LearnRequestCancelled` once
  /// [cancelToken] is cancelled (REQ-FE-010).
  Future<LearnModulePage> call({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) => _repository.fetchModules(
    page: page,
    pageSize: pageSize,
    cancelToken: cancelToken,
  );
}

/// One served module with its source and linked Articles.
class LoadLearnModule {
  const LoadLearnModule(this._repository);

  final LearnRepository _repository;

  /// Throws `AppError` on failure — `notFound` for a module the server does
  /// not serve — and `LearnRequestCancelled` once [cancelToken] is cancelled.
  Future<LearnModuleDetail> call(String id, {CancelToken? cancelToken}) =>
      _repository.fetchModule(id, cancelToken: cancelToken);
}
