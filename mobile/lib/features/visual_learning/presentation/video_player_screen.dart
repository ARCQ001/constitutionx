/// The video player — section 20.1 (REQ-VID-012, -013, -017, -020), section 21 (REQ-VID-033,
/// REQ-VID-038, REQ-VID-039).
///
/// Playback starts from a fresh signed URL; past 30 s it asks "Resume / Start over". Watch
/// progress is reported at most every 10 s of playback, and on pause, seek end, background
/// and leaving the screen — never per frame. An expired link is re-requested once and
/// playback continues from the same position. One controller only, disposed with the screen;
/// no autoplay of anything next. Controls are 48 dp: play/pause, a seek bar, captions on/off,
/// speed and full screen. A transcript below the video can be read with a screen reader and
/// tapped to seek (REQ-VID-018). Caption files come from the media host with a plain HTTP
/// client, so the app's bearer token is never sent there.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:video_player/video_player.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_chip.dart';
import '../../../shared/components/app_error_state.dart';
import '../application/video_controllers.dart';
import '../data/remote_video_repository.dart';
import '../domain/video.dart';

/// Builds the platform controller; replaced in widget tests.
typedef PlayerFactory = VideoPlayerController Function(Uri url);

final playerFactoryProvider = Provider<PlayerFactory>(
  (ref) => VideoPlayerController.networkUrl,
);

/// Downloads a caption file from its signed URL; replaced in widget tests.
typedef CaptionLoader = Future<String> Function(Uri url);

final captionLoaderProvider = Provider<CaptionLoader>((ref) => _download);

Future<String> _download(Uri url) async {
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 10);
  try {
    final request = await client.getUrl(url);
    final response = await request.close().timeout(const Duration(seconds: 15));
    if (response.statusCode != 200) {
      throw HttpException('caption file ${response.statusCode}');
    }
    return await response.transform(utf8.decoder).join();
  } finally {
    client.close();
  }
}

const speeds = [0.75, 1.0, 1.25, 1.5, 2.0];

class VideoPlayerScreen extends ConsumerStatefulWidget {
  const VideoPlayerScreen({required this.videoId, super.key});

  final String videoId;

  @override
  ConsumerState<VideoPlayerScreen> createState() => _VideoPlayerScreenState();
}

class _VideoPlayerScreenState extends ConsumerState<VideoPlayerScreen>
    with WidgetsBindingObserver {
  VideoPlayerController? _controller;
  late final RemoteVideoRepository _repo;
  final _meter = WatchMeter();
  VideoItem? _video;
  String? _error;
  bool _fullScreen = false;
  bool _renewed = false;
  bool _wasPlaying = false;
  double? _dragSeconds;
  String? _captionText;
  bool _captionsOn = true;
  List<TranscriptSegment> _transcript = const [];

  @override
  void initState() {
    super.initState();
    _repo = ref.read(videoRepositoryProvider);
    WidgetsBinding.instance.addObserver(this);
    unawaited(_start());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    unawaited(_report()); // leaving the screen (REQ-VID-013)
    _controller?.removeListener(_onTick);
    unawaited(_controller?.dispose());
    if (_fullScreen) _restoreSystemUi();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused ||
        state == AppLifecycleState.inactive) {
      unawaited(_controller?.pause());
      unawaited(_report());
    }
  }

  Future<void> _start() async {
    try {
      final video = await _repo.video(widget.videoId);
      final playback = await _repo.playback(widget.videoId);
      if (!mounted) return;
      setState(() => _video = video);
      var from = Duration(seconds: playback.resumePositionSeconds);
      if (playback.offerResume) {
        final resume = await _askResume(playback.resumePositionSeconds);
        if (!mounted) return;
        if (!resume) from = Duration.zero;
      }
      await _open(playback.manifestUrl, from, play: true);
      unawaited(_loadTracks());
    } on AppError catch (error) {
      if (mounted) setState(() => _error = error.message);
    }
  }

  /// Captions and transcript are extras: a failure leaves the video playing without them.
  Future<void> _loadTracks() async {
    try {
      final transcript = await _repo.transcript(widget.videoId);
      if (mounted) setState(() => _transcript = transcript);
      final tracks = await _repo.captions(widget.videoId);
      if (tracks.isEmpty) return;
      final text = await ref.read(captionLoaderProvider)(
        Uri.parse(tracks.first.url),
      );
      if (!mounted) return;
      _captionText = text;
      await _controller?.setClosedCaptionFile(
        Future.value(WebVTTCaptionFile(text)),
      );
      if (mounted) setState(() {});
    } on Object {
      // Captions or transcript unavailable: playback continues without them.
    }
  }

  Future<void> _open(String url, Duration from, {required bool play}) async {
    final controller = ref.read(playerFactoryProvider)(Uri.parse(url));
    final old = _controller;
    old?.removeListener(_onTick);
    _controller = controller;
    try {
      await controller.initialize();
    } on Object {
      if (mounted) setState(() => _error = 'This video could not be played.');
      return;
    }
    if (from > Duration.zero) await controller.seekTo(from);
    if (_captionText case final text?) {
      await controller.setClosedCaptionFile(
        Future.value(WebVTTCaptionFile(text)),
      );
    }
    _meter.jumpTo(from);
    controller.addListener(_onTick);
    if (play) await controller.play();
    await old?.dispose();
    if (mounted) setState(() {});
  }

  void _onTick() {
    final controller = _controller;
    if (controller == null) return;
    final value = controller.value;
    if (value.hasError) {
      unawaited(_renew());
      return;
    }
    if (_wasPlaying && !value.isPlaying) {
      unawaited(_report()); // paused (REQ-VID-013)
    }
    _wasPlaying = value.isPlaying;
    if (_meter.tick(value.position, playing: value.isPlaying)) {
      unawaited(_report());
    }
    if (mounted) setState(() {});
  }

  /// REQ-VID-033: a failed load may be an expired link; ask once for a new one.
  Future<void> _renew() async {
    if (_renewed) {
      if (mounted) setState(() => _error = 'This video could not be played.');
      return;
    }
    _renewed = true;
    final at = _controller?.value.position ?? Duration.zero;
    try {
      final playback = await _repo.playback(widget.videoId);
      await _open(playback.manifestUrl, at, play: true);
    } on AppError catch (error) {
      if (mounted) setState(() => _error = error.message);
    }
  }

  Future<void> _report() async {
    final controller = _controller;
    if (controller == null || !controller.value.isInitialized) return;
    final delta = _meter.take();
    final position = controller.value.position.inSeconds;
    try {
      await _repo.reportProgress(
        widget.videoId,
        positionSeconds: position,
        watchedDeltaSeconds: delta,
      );
    } on AppError {
      _meter.restore(delta); // sent with the next report
    }
  }

  Future<bool> _askResume(int seconds) async {
    final choice = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (context) => AlertDialog(
        title: const Text('Continue watching?'),
        content: Text('You stopped at ${formatDuration(seconds)}.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Start over'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Resume'),
          ),
        ],
      ),
    );
    return choice ?? true;
  }

  bool _isCurrent(TranscriptSegment seg) {
    final at = _controller?.value.position;
    return at != null && at >= seg.start && at < seg.end;
  }

  Future<void> _seekTo(double seconds) async {
    final controller = _controller;
    if (controller == null) return;
    final target = Duration(seconds: seconds.round());
    await controller.seekTo(target);
    _meter.jumpTo(target);
    unawaited(_report()); // seek end (REQ-VID-013)
  }

  Future<void> _toggleFullScreen() async {
    setState(() => _fullScreen = !_fullScreen);
    if (_fullScreen) {
      await SystemChrome.setEnabledSystemUIMode(SystemUiMode.immersiveSticky);
      await SystemChrome.setPreferredOrientations([
        DeviceOrientation.landscapeLeft,
        DeviceOrientation.landscapeRight,
      ]);
    } else {
      await _restoreSystemUi();
    }
  }

  Future<void> _restoreSystemUi() async {
    await SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
    await SystemChrome.setPreferredOrientations(const []);
  }

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final video = _video;
    final player = _player(context);
    if (_fullScreen) {
      return Scaffold(
        backgroundColor: Colors.black,
        body: SafeArea(child: player),
      );
    }
    return Scaffold(
      appBar: AppBar(title: Text(video?.title ?? 'Video')),
      body: SafeArea(
        child: _error != null
            ? AppErrorState(message: _error!)
            : ListView(
                children: [
                  player,
                  if (video != null)
                    Padding(
                      padding: const EdgeInsets.all(AppSpacing.md),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          if (video.label case final label?) ...[
                            AppChip(
                              label: label,
                              icon: Icons.science_outlined,
                              tone: AppChipTone.warning,
                            ),
                            const SizedBox(height: AppSpacing.sm),
                          ],
                          Text(
                            video.title,
                            style: AppTypography.titleMedium.copyWith(
                              color: colors.onSurface,
                            ),
                          ),
                          if (video.description case final text?) ...[
                            const SizedBox(height: AppSpacing.xs),
                            Text(
                              text,
                              style: AppTypography.bodyMedium.copyWith(
                                color: colors.onSurfaceVariant,
                              ),
                            ),
                          ],
                          if (_transcript.isNotEmpty) ...[
                            const SizedBox(height: AppSpacing.md),
                            Text(
                              'Transcript',
                              style: AppTypography.labelLarge.copyWith(
                                color: colors.onSurface,
                              ),
                            ),
                            for (final seg in _transcript)
                              _TranscriptLine(
                                segment: seg,
                                current: _isCurrent(seg),
                                onTap: () =>
                                    _seekTo(seg.start.inMilliseconds / 1000),
                              ),
                          ],
                        ],
                      ),
                    ),
                ],
              ),
      ),
    );
  }

  Widget _player(BuildContext context) {
    final controller = _controller;
    final ready = controller != null && controller.value.isInitialized;
    final value = controller?.value;
    final total = ready ? value!.duration.inSeconds.toDouble() : 1.0;
    final now =
        _dragSeconds ?? (ready ? value!.position.inSeconds.toDouble() : 0.0);
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        _Framed(
          aspectRatio: ready ? value!.aspectRatio : 16 / 9,
          child: ColoredBox(
            color: Colors.black,
            child: ready
                ? Stack(
                    fit: StackFit.expand,
                    children: [
                      VideoPlayer(controller),
                      if (_captionsOn && _captionText != null)
                        ClosedCaption(text: value!.caption.text),
                    ],
                  )
                : Stack(
                    fit: StackFit.expand,
                    children: [
                      if (_video?.thumbnailUrl case final url?)
                        Image.network(
                          url,
                          fit: BoxFit.cover,
                          errorBuilder: (_, _, _) => const SizedBox.shrink(),
                        ),
                      Center(
                        child: Semantics(
                          label: 'Loading video',
                          child: const CircularProgressIndicator(),
                        ),
                      ),
                    ],
                  ),
          ),
        ),
        Material(
          color: Colors.black,
          child: Row(
            children: [
              IconButton(
                tooltip: ready && value!.isPlaying ? 'Pause' : 'Play',
                color: Colors.white,
                iconSize: 28,
                constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
                icon: Icon(
                  ready && value!.isPlaying ? Icons.pause : Icons.play_arrow,
                ),
                onPressed: !ready
                    ? null
                    : () => value!.isPlaying
                          ? controller.pause()
                          : controller.play(),
              ),
              Text(
                '${formatDuration(now.round())} / ${formatDuration(total.round())}',
                style: AppTypography.labelSmall.copyWith(color: Colors.white),
              ),
              Expanded(
                child: Slider(
                  value: now.clamp(0, total),
                  max: total <= 0 ? 1 : total,
                  label: formatDuration(now.round()),
                  semanticFormatterCallback: (v) => formatDuration(v.round()),
                  onChanged: ready
                      ? (v) => setState(() => _dragSeconds = v)
                      : null,
                  onChangeEnd: ready
                      ? (v) {
                          setState(() => _dragSeconds = null);
                          unawaited(_seekTo(v));
                        }
                      : null,
                ),
              ),
              IconButton(
                tooltip: _captionsOn ? 'Turn captions off' : 'Turn captions on',
                color: Colors.white,
                constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
                icon: Icon(
                  _captionsOn ? Icons.closed_caption : Icons.closed_caption_off,
                ),
                onPressed: _captionText == null
                    ? null
                    : () => setState(() => _captionsOn = !_captionsOn),
              ),
              PopupMenuButton<double>(
                tooltip: 'Playback speed',
                enabled: ready,
                initialValue: ready ? value!.playbackSpeed : 1,
                onSelected: (speed) => controller?.setPlaybackSpeed(speed),
                itemBuilder: (context) => [
                  for (final s in speeds)
                    PopupMenuItem(value: s, child: Text('${s}x')),
                ],
                child: const SizedBox(
                  width: 48,
                  height: 48,
                  child: Icon(Icons.speed, color: Colors.white),
                ),
              ),
              IconButton(
                tooltip: _fullScreen ? 'Exit full screen' : 'Full screen',
                color: Colors.white,
                constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
                icon: Icon(
                  _fullScreen ? Icons.fullscreen_exit : Icons.fullscreen,
                ),
                onPressed: _toggleFullScreen,
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _TranscriptLine extends StatelessWidget {
  const _TranscriptLine({
    required this.segment,
    required this.current,
    required this.onTap,
  });

  final TranscriptSegment segment;
  final bool current;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final at = formatDuration(segment.start.inSeconds);
    return Semantics(
      button: true,
      selected: current,
      label: 'At $at: ${segment.text}. Double tap to play from here.',
      excludeSemantics: true,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 48),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: 52,
                  child: Text(
                    at,
                    style: AppTypography.labelMedium.copyWith(
                      color: colors.primary,
                    ),
                  ),
                ),
                Expanded(
                  child: Text(
                    segment.text,
                    style: AppTypography.bodyMedium.copyWith(
                      color: current
                          ? colors.onSurface
                          : colors.onSurfaceVariant,
                      fontWeight: current ? FontWeight.w600 : FontWeight.w400,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The video at its own shape, never taller than 55% of the screen: a portrait
/// (9:16) short is letterboxed in black so the controls below stay visible.
class _Framed extends StatelessWidget {
  const _Framed({required this.aspectRatio, required this.child});

  final double aspectRatio;
  final Widget child;

  @override
  Widget build(BuildContext context) => ConstrainedBox(
    constraints: BoxConstraints(
      maxHeight: MediaQuery.sizeOf(context).height * 0.55,
    ),
    child: ColoredBox(
      color: Colors.black,
      child: Center(
        child: AspectRatio(aspectRatio: aspectRatio, child: child),
      ),
    ),
  );
}
