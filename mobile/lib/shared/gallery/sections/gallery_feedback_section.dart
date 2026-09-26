/// Gallery sections for feedback, state and overlay components — REQ-DS-006.
///
/// Split from the gallery screen to stay inside the 400-line limit
/// (REQ-ARCH-003).
library;

import 'package:flutter/material.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../components/app_button.dart';
import '../../components/app_citation_list.dart';
import '../../components/app_empty_state.dart';
import '../../components/app_error_state.dart';
import '../../components/app_navigation.dart';
import '../../components/app_overlays.dart';
import '../../components/app_progress_indicator.dart';
import '../../components/app_section_header.dart';
import '../../components/app_skeleton.dart';
import '../../models/citation.dart';

class GalleryIndicatorsSection extends StatelessWidget {
  const GalleryIndicatorsSection({super.key});

  @override
  Widget build(BuildContext context) {
    return const Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        AppSectionHeader(title: 'Progress and skeletons'),
        Padding(
          padding: EdgeInsets.symmetric(horizontal: AppSpacing.md),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              AppLinearProgress(value: 0.62, semanticLabel: 'Lesson progress'),
              SizedBox(height: AppSpacing.md),
              Row(
                children: [
                  AppCircularProgress(),
                  SizedBox(width: AppSpacing.lg),
                  AppXpRing(
                    progress: 0.4,
                    centerLabel: 'Lv 3',
                    semanticLabel: 'Progress to level 4',
                  ),
                ],
              ),
            ],
          ),
        ),
        SizedBox(height: AppSpacing.md),
        AppListItemSkeleton(),
      ],
    );
  }
}

class GalleryStatesSection extends StatelessWidget {
  const GalleryStatesSection({super.key});

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const AppSectionHeader(title: 'Empty and error states'),
        SizedBox(
          height: 280,
          child: AppEmptyState(
            icon: Icons.menu_book_outlined,
            title: 'No Articles yet',
            message: 'Articles appear here once the text has been verified.',
            actionLabel: 'Check again',
            onAction: () {},
          ),
        ),
        Divider(color: colors.outline),
        SizedBox(
          height: 280,
          child: AppErrorState(
            message:
                'The learning service is temporarily unavailable. '
                'Please try again shortly.',
            onRetry: () {},
          ),
        ),
      ],
    );
  }
}

class GallerySourcesSection extends StatelessWidget {
  const GallerySourcesSection({super.key});

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const AppSectionHeader(
          title: 'Citations',
          subtitle: 'Shown with every AI answer (REQ-CIT-004)',
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
          child: AppCitationList(
            citations: _sampleCitations,
            onCitationTap: (_) {},
          ),
        ),
      ],
    );
  }

  /// Shape-only fixtures for visual review. They carry no constitutional claim:
  /// the document and version are placeholders for layout, and the Article is
  /// the letter "N" rather than a number, so the chip still shows its Article
  /// form without inventing one (REQ-AGT-003). This screen is debug-only.
  static final List<Citation> _sampleCitations = [
    const Citation(
      citationId: 'c1',
      chunkId: 'k1',
      sourceId: 's1',
      document: 'Sample document',
      authority: 'Sample authority',
      version: '1.0',
      article: 'N',
    ),
    const Citation(
      citationId: 'c2',
      chunkId: 'k2',
      sourceId: 's2',
      document: 'Sample transcript',
      authority: 'Sample authority',
      version: '1.0',
      mediaId: 'm1',
      startSeconds: 92,
    ),
  ];
}

class GalleryOverlaysSection extends StatelessWidget {
  const GalleryOverlaysSection({super.key});

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const AppSectionHeader(title: 'Overlays'),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
          child: Wrap(
            spacing: AppSpacing.xs,
            runSpacing: AppSpacing.xs,
            children: [
              AppButton(
                label: 'Dialog',
                variant: AppButtonVariant.secondary,
                onPressed: () => AppDialog.show(
                  context,
                  title: 'Delete your account?',
                  message: 'This removes your progress after 30 days.',
                  confirmLabel: 'Delete',
                  cancelLabel: 'Keep',
                  isDestructive: true,
                ),
              ),
              AppButton(
                label: 'Bottom sheet',
                variant: AppButtonVariant.secondary,
                onPressed: () => AppBottomSheet.show(
                  context,
                  semanticLabel: 'Filters',
                  builder: (_) => const Padding(
                    padding: EdgeInsets.all(AppSpacing.md),
                    child: Text('Sheet content'),
                  ),
                ),
              ),
              AppButton(
                label: 'Success',
                variant: AppButtonVariant.secondary,
                onPressed: () => AppSnackbar.show(
                  context,
                  message: 'Bookmark saved',
                  tone: AppSnackbarTone.success,
                ),
              ),
              AppButton(
                label: 'Error',
                variant: AppButtonVariant.secondary,
                onPressed: () => AppSnackbar.show(
                  context,
                  message:
                      'Something went wrong on our side. Please try again.',
                  tone: AppSnackbarTone.error,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.lg),
        AppNavBar(
          selectedIndex: 0,
          onDestinationSelected: (_) {},
          destinations: const [
            AppNavDestination(
              label: 'Learn',
              icon: Icons.school_outlined,
              selectedIcon: Icons.school,
            ),
            AppNavDestination(
              label: 'Articles',
              icon: Icons.menu_book_outlined,
              selectedIcon: Icons.menu_book,
            ),
            AppNavDestination(
              label: 'Profile',
              icon: Icons.person_outline,
              selectedIcon: Icons.person,
            ),
          ],
        ),
      ],
    );
  }
}
