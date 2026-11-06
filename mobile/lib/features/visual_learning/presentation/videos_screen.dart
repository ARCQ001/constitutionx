/// Videos — section 20.1 (REQ-VID-011, REQ-VID-038); REQ-FE-003.
///
/// Each video shows its poster, title, duration, captions availability, watch progress and
/// a completed badge. Only servable videos are listed (REQ-VID-004); a development synthetic
/// fixture carries its "not educational content" label.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_chip.dart';
import '../../../shared/components/app_empty_state.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_skeleton.dart';
import '../../../shared/models/view_state.dart';
import '../application/video_controllers.dart';
import '../domain/video.dart';

class VideosScreen extends ConsumerStatefulWidget {
  const VideosScreen({super.key});

  @override
  ConsumerState<VideosScreen> createState() => _VideosScreenState();
}

class _VideosScreenState extends ConsumerState<VideosScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) ref.read(videosProvider.notifier).load();
    });
  }

  Future<void> _open(VideoItem video) async {
    await context.push(AppRoutes.video(video.id));
    if (mounted) {
      await ref.read(videosProvider.notifier).load(); // fresh progress
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(videosProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Videos')),
      body: SafeArea(
        child: switch (state) {
          ViewInitial() => const SizedBox.shrink(),
          ViewLoading() => Semantics(
            label: 'Loading videos',
            child: ExcludeSemantics(
              child: ListView.builder(
                padding: const EdgeInsets.all(AppSpacing.md),
                itemCount: 3,
                itemBuilder: (context, index) => const Padding(
                  padding: EdgeInsets.only(bottom: AppSpacing.xs),
                  child: AppListItemSkeleton(),
                ),
              ),
            ),
          ),
          ViewEmpty() => const AppEmptyState(
            icon: Icons.ondemand_video_outlined,
            title: 'No videos yet',
            message: 'Videos appear here once they have been reviewed.',
          ),
          ViewError(:final message, :final retryable) => AppErrorState(
            message: message,
            onRetry: retryable ? ref.read(videosProvider.notifier).load : null,
          ),
          ViewSuccess(:final data) => ListView.separated(
            padding: const EdgeInsets.all(AppSpacing.md),
            itemCount: data.length,
            separatorBuilder: (_, _) => const SizedBox(height: AppSpacing.sm),
            itemBuilder: (context, index) =>
                _VideoCard(video: data[index], onTap: () => _open(data[index])),
          ),
        },
      ),
    );
  }
}

class _VideoCard extends StatelessWidget {
  const _VideoCard({required this.video, required this.onTap});

  final VideoItem video;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final completed = video.progress?.completed ?? false;
    return Semantics(
      button: true,
      label:
          '${video.title}, ${formatDuration(video.durationSeconds)}'
          '${completed ? ', completed' : ''}',
      child: AppCard(
        padding: EdgeInsets.zero,
        child: InkWell(
          onTap: onTap,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              AspectRatio(
                aspectRatio: 16 / 9,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    ColoredBox(color: colors.surfaceVariant),
                    if (video.thumbnailUrl case final url?)
                      Image.network(
                        url,
                        fit: BoxFit.cover,
                        cacheWidth: 720,
                        errorBuilder: (_, _, _) => const SizedBox.shrink(),
                      ),
                    const Center(
                      child: Icon(
                        Icons.play_circle_fill,
                        size: 56,
                        color: Colors.white,
                      ),
                    ),
                  ],
                ),
              ),
              LinearProgressIndicator(value: video.watchedShare, minHeight: 3),
              Padding(
                padding: const EdgeInsets.all(AppSpacing.sm),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      video.title,
                      style: AppTypography.titleMedium.copyWith(
                        color: colors.onSurface,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.xxs),
                    Wrap(
                      spacing: AppSpacing.xs,
                      runSpacing: AppSpacing.xs,
                      children: [
                        AppChip(
                          label: formatDuration(video.durationSeconds),
                          icon: Icons.schedule,
                        ),
                        AppChip(
                          label: video.hasCaptions
                              ? 'Captions'
                              : 'No captions yet',
                          icon: Icons.closed_caption_outlined,
                        ),
                        if (completed)
                          const AppChip(
                            label: 'Completed',
                            icon: Icons.check_circle_outline,
                            tone: AppChipTone.success,
                          ),
                        if (video.label case final label?)
                          AppChip(
                            label: label,
                            icon: Icons.science_outlined,
                            tone: AppChipTone.warning,
                          ),
                      ],
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
