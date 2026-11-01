/// Primary navigation and avatar — REQ-DS-003, REQ-UIX-005.
///
/// REQ-UIX-005 requires navigation to stay consistent and shallow, with primary
/// destinations always reachable. These are the surfaces that guarantee it.
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_motion.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';

/// One primary destination.
@immutable
class AppNavDestination {
  const AppNavDestination({
    required this.label,
    required this.icon,
    required this.selectedIcon,
  });

  final String label;
  final IconData icon;
  final IconData selectedIcon;
}

/// The bottom navigation bar.
///
/// REQ-A11Y-006: the selected destination is marked by a filled icon and the
/// semantic selected flag, not by colour alone.
class AppNavBar extends StatelessWidget {
  const AppNavBar({
    required this.destinations,
    required this.selectedIndex,
    required this.onDestinationSelected,
    super.key,
  });

  final List<AppNavDestination> destinations;
  final int selectedIndex;
  final ValueChanged<int> onDestinationSelected;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return DecoratedBox(
      decoration: BoxDecoration(
        border: Border(
          top: BorderSide(
            color: colors.outline.withValues(alpha: AppOpacity.divider),
          ),
        ),
      ),
      child: NavigationBar(
        selectedIndex: selectedIndex,
        onDestinationSelected: onDestinationSelected,
        backgroundColor: colors.surface,
        surfaceTintColor: Colors.transparent,
        elevation: AppElevation.none,
        // A thin gold underline beneath the selected icon instead of a filled
        // pill. It is a secondary cue: the filled icon, the bolder label and
        // the semantic selected flag carry the state (REQ-A11Y-006).
        indicatorColor: Colors.transparent,
        indicatorShape: UnderlineInputBorder(
          borderSide: BorderSide(color: colors.secondary, width: 2),
        ),
        // REQ-A11Y-004: labels always visible, never icon-only.
        labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
        labelTextStyle: WidgetStateProperty.resolveWith(
          (states) => states.contains(WidgetState.selected)
              ? AppTypography.labelMedium.copyWith(
                  color: colors.onSurface,
                  fontWeight: FontWeight.w700,
                )
              : AppTypography.labelMedium.copyWith(
                  color: colors.onSurfaceVariant,
                ),
        ),
        destinations: [
          for (final destination in destinations)
            NavigationDestination(
              icon: Icon(destination.icon, color: colors.onSurfaceVariant),
              selectedIcon: Icon(
                destination.selectedIcon,
                color: colors.primary,
              ),
              label: destination.label,
            ),
        ],
      ),
    );
  }
}

/// A tab bar for switching views within one destination.
class AppTabBar extends StatelessWidget implements PreferredSizeWidget {
  const AppTabBar({required this.tabs, this.controller, super.key});

  final List<String> tabs;
  final TabController? controller;

  @override
  Size get preferredSize => const Size.fromHeight(AppTouchTarget.minimum);

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return TabBar(
      controller: controller,
      labelColor: colors.primary,
      unselectedLabelColor: colors.onSurfaceVariant,
      indicatorColor: colors.secondary,
      indicatorWeight: 2,
      dividerColor: colors.outline.withValues(alpha: AppOpacity.divider),
      labelStyle: AppTypography.labelLarge,
      unselectedLabelStyle: AppTypography.labelLarge,
      tabs: [for (final tab in tabs) Tab(text: tab)],
    );
  }
}

/// Profile avatar — REQ-DS-003. Falls back to initials when there is no image.
class AppAvatar extends StatelessWidget {
  const AppAvatar({
    required this.displayName,
    this.imageUrl,
    this.diameter = 40,
    super.key,
  });

  final String displayName;
  final String? imageUrl;
  final double diameter;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Semantics(
      label: displayName,
      excludeSemantics: true,
      child: Container(
        height: diameter,
        width: diameter,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: colors.primaryContainer,
          shape: BoxShape.circle,
          image: imageUrl == null
              ? null
              : DecorationImage(
                  image: NetworkImage(imageUrl!),
                  fit: BoxFit.cover,
                ),
        ),
        child: imageUrl != null
            ? null
            : Text(
                _initials(displayName),
                style: AppTypography.labelLarge.copyWith(
                  color: colors.onPrimaryContainer,
                ),
              ),
      ),
    );
  }

  /// First letters of the first two words, so "Avinash Yadav" reads "AY".
  static String _initials(String name) {
    final words = name.trim().split(RegExp(r'\s+')).where((w) => w.isNotEmpty);
    if (words.isEmpty) return '?';
    return words.take(2).map((w) => w[0].toUpperCase()).join();
  }
}
