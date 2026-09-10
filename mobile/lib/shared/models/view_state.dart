/// The async screen state union — REQ-FE-003, REQ-FE-004.
///
/// REQ-FE-003 fixes the shape exactly:
/// `Initial | Loading | Success(data) | Empty | Error(message, retryable)`,
/// and forbids modelling it as a bag of booleans (`isLoading` + `hasError` +
/// `isEmpty`), which permits nonsense combinations the UI then has to guess at.
/// A sealed union makes the illegal states unrepresentable and the `switch`
/// exhaustive, so a new state cannot be silently unhandled.
///
/// [ViewInitial] is deliberately distinct from [ViewLoading]: "nothing has been
/// asked for yet" is not "a request is in flight". Only the latter shows a
/// skeleton (REQ-UIX-008).
///
/// Generic because REQ-FE-003 applies to *every* async screen, not just this
/// phase's one.
library;

import 'package:freezed_annotation/freezed_annotation.dart';

part 'view_state.freezed.dart';

@freezed
sealed class ViewState<T> with _$ViewState<T> {
  /// Nothing requested yet. Renders no skeleton and no content.
  const factory ViewState.initial() = ViewInitial<T>;

  /// A request is in flight. The UI shows a skeleton matching the final layout.
  const factory ViewState.loading() = ViewLoading<T>;

  /// Loaded, with at least one item.
  const factory ViewState.success(T data) = ViewSuccess<T>;

  /// Loaded successfully, but there is nothing to show. Distinct from an
  /// error: REQ-UIX-009 requires a real empty state with its own action.
  const factory ViewState.empty() = ViewEmpty<T>;

  /// Failed. [message] is already user-safe (section 34); [retryable] decides
  /// whether the UI offers "Try again" or another next step (REQ-ERR-003).
  const factory ViewState.error({
    required String message,
    required bool retryable,
  }) = ViewError<T>;
}
