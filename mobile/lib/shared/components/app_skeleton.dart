/// Skeleton loaders — REQ-DS-003, REQ-UIX-008.
///
/// REQ-UIX-008 requires skeletons that match the final layout, so content
/// arriving causes no layout shift. A bare spinner is allowed only for a
/// blocking action under a second, which a content list is not.
///
/// REQ-A11Y-007: the shimmer is decorative and stops under reduced motion. A
/// skeleton is also hidden from the screen reader — announcing placeholder
/// boxes is noise; the screen announces the loading state once instead.
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_motion.dart';
import '../../core/theme/app_spacing.dart';

/// A single shimmering block.
class AppSkeleton extends StatefulWidget {
  const AppSkeleton({
    required this.height,
    this.width,
    this.radius = AppRadius.sm,
    super.key,
  });

  final double height;
  final double? width;
  final double radius;

  @override
  State<AppSkeleton> createState() => _AppSkeletonState();
}

class _AppSkeletonState extends State<AppSkeleton>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller = AnimationController(
    vsync: this,
    duration: AppDuration.shimmer,
  );

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // Started here rather than initState because the reduced-motion setting
    // lives in MediaQuery, which is not available during initState.
    if (MediaQuery.disableAnimationsOf(context)) {
      _controller.stop();
    } else if (!_controller.isAnimating) {
      _controller.repeat(reverse: true);
    }
  }

  @override
  void dispose() {
    // REQ-PERF-002: controllers are disposed, never leaked.
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return ExcludeSemantics(
      child: RepaintBoundary(
        child: AnimatedBuilder(
          animation: _controller,
          builder: (context, _) {
            return Container(
              height: widget.height,
              width: widget.width,
              decoration: BoxDecoration(
                color: Color.lerp(
                  colors.surfaceVariant,
                  colors.outline.withValues(alpha: AppOpacity.border),
                  _controller.value,
                ),
                borderRadius: BorderRadius.circular(widget.radius),
              ),
            );
          },
        ),
      ),
    );
  }
}

/// The skeleton for one Articles row, mirroring the real row geometry so
/// nothing moves when content replaces it (REQ-UIX-008).
class AppListItemSkeleton extends StatelessWidget {
  const AppListItemSkeleton({super.key});

  @override
  Widget build(BuildContext context) {
    return const Padding(
      padding: EdgeInsets.symmetric(
        horizontal: AppSpacing.md,
        vertical: AppSpacing.sm,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          AppSkeleton(height: 14, width: 96),
          SizedBox(height: AppSpacing.xs),
          AppSkeleton(height: 18, width: double.infinity),
          SizedBox(height: AppSpacing.xs),
          AppSkeleton(height: 14, width: 140),
        ],
      ),
    );
  }
}
