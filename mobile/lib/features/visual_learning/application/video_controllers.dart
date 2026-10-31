/// Video list state and watch-progress accounting — section 20.1 (REQ-VID-013–015).
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../shared/models/view_state.dart';
import '../data/remote_video_repository.dart';
import '../domain/video.dart';

final videoRepositoryProvider = Provider<RemoteVideoRepository>(
  (ref) => RemoteVideoRepository(ref.watch(apiClientProvider)),
);

final videosProvider =
    NotifierProvider.autoDispose<VideosController, ViewState<List<VideoItem>>>(
      VideosController.new,
    );

class VideosController extends Notifier<ViewState<List<VideoItem>>> {
  @override
  ViewState<List<VideoItem>> build() => const ViewState.initial();

  Future<void> load() async {
    state = const ViewState.loading();
    try {
      final items = await ref.read(videoRepositoryProvider).videos();
      if (!ref.mounted) return;
      state = items.isEmpty
          ? const ViewState.empty()
          : ViewState.success(items);
    } on AppError catch (error) {
      if (!ref.mounted) return;
      state = ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }
}

/// Counts seconds actually played between reports (REQ-VID-013/015): position changes that
/// look like normal playback count; a jump (a seek) does not. Pure, so it is unit-tested.
class WatchMeter {
  WatchMeter({this.maxStep = const Duration(seconds: 2)});

  /// The largest position step still treated as playback, not a seek.
  final Duration maxStep;

  Duration? _last;
  Duration _pending = Duration.zero;
  Duration _sinceReport = Duration.zero;

  /// Feed the player's position while it plays; returns true when 10 s have accrued.
  bool tick(Duration position, {required bool playing}) {
    final last = _last;
    _last = position;
    if (!playing || last == null) return false;
    final step = position - last;
    if (step > Duration.zero && step <= maxStep) {
      _pending += step;
      _sinceReport += step;
    }
    return _sinceReport >= const Duration(seconds: 10);
  }

  /// A seek: the next step starts from [position] and is not counted.
  void jumpTo(Duration position) => _last = position;

  /// Whole seconds to report; the fraction is kept for the next report.
  int take() {
    final seconds = _pending.inSeconds;
    _pending -= Duration(seconds: seconds);
    _sinceReport = Duration.zero;
    return seconds;
  }

  /// Puts seconds back after a report that failed.
  void restore(int seconds) => _pending += Duration(seconds: seconds);
}
