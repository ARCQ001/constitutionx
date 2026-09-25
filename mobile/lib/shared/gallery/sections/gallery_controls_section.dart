/// Gallery sections for input and container components — REQ-DS-006.
///
/// Split from the gallery screen to stay inside the 400-line limit
/// (REQ-ARCH-003).
library;

import 'package:flutter/material.dart';
import '../../../core/theme/app_spacing.dart';
import '../../components/app_badge.dart';
import '../../components/app_button.dart';
import '../../components/app_card.dart';
import '../../components/app_chip.dart';
import '../../components/app_list_tile.dart';
import '../../components/app_navigation.dart';
import '../../components/app_section_header.dart';
import '../../components/app_text_field.dart';

class GalleryButtonsSection extends StatelessWidget {
  const GalleryButtonsSection({super.key});

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const AppSectionHeader(
          title: 'Buttons',
          subtitle: 'Variants, loading, disabled and full width',
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
          child: Wrap(
            spacing: AppSpacing.xs,
            runSpacing: AppSpacing.xs,
            children: [
              AppButton(label: 'Primary', onPressed: () {}),
              AppButton(
                label: 'Secondary',
                variant: AppButtonVariant.secondary,
                onPressed: () {},
              ),
              AppButton(
                label: 'Tertiary',
                variant: AppButtonVariant.tertiary,
                onPressed: () {},
              ),
              AppButton(
                label: 'Destructive',
                variant: AppButtonVariant.destructive,
                onPressed: () {},
              ),
              AppButton(
                label: 'With icon',
                icon: Icons.search,
                onPressed: () {},
              ),
              const AppButton(
                label: 'Loading',
                isLoading: true,
                onPressed: null,
              ),
              const AppButton(label: 'Disabled', onPressed: null),
              AppIconButton(
                icon: Icons.bookmark_outline,
                semanticLabel: 'Bookmark',
                onPressed: () {},
              ),
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.xs),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
          child: AppButton(
            label: 'Full width',
            isFullWidth: true,
            onPressed: () {},
          ),
        ),
      ],
    );
  }
}

class GalleryInputsSection extends StatelessWidget {
  const GalleryInputsSection({super.key});

  @override
  Widget build(BuildContext context) {
    return const Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        AppSectionHeader(title: 'Text fields', subtitle: 'Helper and error'),
        Padding(
          padding: EdgeInsets.symmetric(horizontal: AppSpacing.md),
          child: Column(
            children: [
              AppTextField(
                label: 'Search',
                hint: 'Try a keyword',
                prefixIcon: Icons.search,
                helper: 'Searches verified Articles only',
              ),
              SizedBox(height: AppSpacing.md),
              AppTextField(
                label: 'Email',
                hint: 'you@example.com',
                errorText: 'Enter a valid email address',
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class GalleryContainersSection extends StatelessWidget {
  const GalleryContainersSection({super.key});

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const AppSectionHeader(title: 'Cards, tiles, chips and badges'),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
          child: AppCard(
            padding: EdgeInsets.zero,
            child: AppListTile(
              // Generic sample labels only. Constitutional text belongs in
              // verified content, never in lib/ (REQ-AGT-003, REQ-CNT-003);
              // test/widget/gallery_content_test.dart enforces this.
              title: 'Sample list item',
              subtitle: 'Secondary line · Category',
              trailing: const AppBadge(kind: AppBadgeKind.verifiedSource),
              onTap: () {},
            ),
          ),
        ),
        const SizedBox(height: AppSpacing.md),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
          child: Wrap(
            spacing: AppSpacing.xs,
            runSpacing: AppSpacing.xs,
            children: [
              const AppChip(label: 'Neutral'),
              const AppChip(label: 'Topic', tone: AppChipTone.primary),
              const AppChip(
                label: 'Verified',
                tone: AppChipTone.success,
                icon: Icons.check,
              ),
              const AppChip(
                label: 'In review',
                tone: AppChipTone.warning,
                icon: Icons.schedule,
              ),
              AppChip(label: 'Selected', selected: true, onTap: () {}),
              const AppBadge(kind: AppBadgeKind.completed),
              const AppBadge(kind: AppBadgeKind.isNew),
              const AppBadge(kind: AppBadgeKind.streak, label: '7 days'),
              const AppAvatar(displayName: 'Avinash Yadav'),
            ],
          ),
        ),
      ],
    );
  }
}
