/// Video learning models — section 20.1, section 21 (REQ-VID-011, REQ-VID-012).
///
/// Metadata and short-lived signed URLs only; the app never holds a storage key.
library;

import 'package:flutter/foundation.dart';

@immutable
class VideoProgress {
  const VideoProgress({
    required this.positionSeconds,
    required this.watchedSeconds,
    required this.maxPositionSeconds,
    required this.completed,
  });

  final int positionSeconds;
  final int watchedSeconds;
  final int maxPositionSeconds;
  final bool completed;
}

@immutable
class VideoItem {
  const VideoItem({
    required this.id,
    required this.title,
    required this.description,
    required this.durationSeconds,
    required this.hasCaptions,
    required this.renditions,
    required this.thumbnailUrl,
    required this.progress,
    required this.label,
  });

  final String id;
  final String title;
  final String? description;
  final int durationSeconds;
  final bool hasCaptions;
  final List<String> renditions;

  /// A signed poster URL (REQ-VID-038), shown before playback; may be null.
  final String? thumbnailUrl;
  final VideoProgress? progress;

  /// Set on a development synthetic fixture: test media, not educational content.
  final String? label;

  double get watchedShare => progress == null || durationSeconds == 0
      ? 0
      : (progress!.watchedSeconds / durationSeconds).clamp(0, 1).toDouble();
}

@immutable
class Playback {
  const Playback({
    required this.manifestUrl,
    required this.expiresAt,
    required this.resumePositionSeconds,
    required this.offerResume,
  });

  final String manifestUrl;
  final DateTime expiresAt;
  final int resumePositionSeconds;

  /// REQ-VID-012: ask "Resume / Start over" when the saved position is past 30 s.
  final bool offerResume;
}

/// `m:ss` or `h:mm:ss`.
String formatDuration(int seconds) {
  final h = seconds ~/ 3600;
  final m = (seconds % 3600) ~/ 60;
  final s = (seconds % 60).toString().padLeft(2, '0');
  return h > 0 ? '$h:${m.toString().padLeft(2, '0')}:$s' : '$m:$s';
}

@immutable
class CaptionTrack {
  const CaptionTrack({required this.language, required this.url});

  final String language;

  /// Signed and short-lived; fetched when playback starts, never cached.
  final String url;
}

@immutable
class TranscriptSegment {
  const TranscriptSegment({
    required this.index,
    required this.start,
    required this.end,
    required this.text,
  });

  final int index;
  final Duration start;
  final Duration end;
  final String text;
}
