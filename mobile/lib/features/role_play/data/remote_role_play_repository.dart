/// The Role Play repository over the API — REQ-FE-001; section 19.
///
/// Reads and the session start are plain requests. A decision carries the
/// caller's `Idempotency-Key`, so the same choice sent again after a lost
/// answer returns the original step (200, `meta.replayed`) and never a second
/// one. A success that does not decode is `internal`: sending the same key
/// again returns it.
library;

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../../../core/network/idempotency.dart';
import '../domain/role_play.dart';
import '../domain/role_play_repository.dart';
import 'role_play_wire.dart';

const rolePlayRolesPath = '/role-play/roles';
const rolePlayScenariosPath = '/role-play/scenarios';
const rolePlaySessionsPath = '/role-play/sessions';

String rolePlaySessionPath(String id) =>
    '$rolePlaySessionsPath/${Uri.encodeComponent(id)}';

String rolePlayDecisionsPath(String id) =>
    '${rolePlaySessionPath(id)}/decisions';

String rolePlayCustomDecisionsPath(String id) =>
    '${rolePlaySessionPath(id)}/custom-decisions';

class RemoteRolePlayRepository implements RolePlayRepository {
  const RemoteRolePlayRepository(this._dio);

  final Dio _dio;

  @override
  Future<List<RolePlayRole>> fetchRoles({CancelToken? cancelToken}) async {
    final body = await _call(
      () => _dio.get<Object?>(rolePlayRolesPath, cancelToken: cancelToken),
    );
    return _decode(() => rolesFromJson(body));
  }

  @override
  Future<List<RolePlayScenario>> fetchScenarios({
    CancelToken? cancelToken,
  }) async {
    final body = await _call(
      () => _dio.get<Object?>(rolePlayScenariosPath, cancelToken: cancelToken),
    );
    return _decode(() => scenariosFromJson(body));
  }

  @override
  Future<RolePlaySession> start(String scenarioId) async {
    final body = await _call(
      () => _dio.post<Object?>(
        rolePlaySessionsPath,
        data: {'scenario_id': scenarioId},
      ),
    );
    return _decode(() => sessionFromJson(body));
  }

  @override
  Future<RolePlaySession> fetchSession(String sessionId) async {
    final body = await _call(
      () => _dio.get<Object?>(rolePlaySessionPath(sessionId)),
    );
    return _decode(() => sessionFromJson(body));
  }

  @override
  Future<RolePlayDecision> decide({
    required String sessionId,
    required String optionId,
    required String key,
  }) async {
    final body = await _call(
      () => _dio.post<Object?>(
        rolePlayDecisionsPath(sessionId),
        data: {'option_id': optionId},
        options: Options(headers: {idempotencyHeader: key}),
      ),
    );
    return _decode(() => decisionFromJson(body));
  }

  @override
  Future<RolePlayAssessed> assessDecision({
    required String sessionId,
    required String text,
    required String key,
  }) async {
    final body = await _call(
      () => _dio.post<Object?>(
        rolePlayCustomDecisionsPath(sessionId),
        data: {'text': text},
        options: Options(headers: {idempotencyHeader: key}),
      ),
    );
    return _decode(() => assessedFromJson(body));
  }

  Future<Object?> _call(Future<Response<Object?>> Function() call) async {
    try {
      return (await call()).data;
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const RolePlayRequestCancelled();
    }
  }

  static T _decode<T>(T Function() parse) {
    try {
      return parse();
    } on FormatException {
      throw const AppError(AppErrorCode.internal);
    }
  }
}
