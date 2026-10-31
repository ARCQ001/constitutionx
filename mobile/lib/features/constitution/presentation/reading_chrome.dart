/// The Constitution screens' shared look — Learn, ADR 0019.
///
/// A warm paper background with white rounded cards and soft borders in the
/// light theme (the app's own colours in the dark theme), a circular back
/// control, and one card shape for every list and reader, so the hub, the
/// section lists, a Part's contents and the readers read as one library.
library;

import 'package:flutter/material.dart';

import '../../../core/theme/app_colors.dart';

/// The paper, card and border colours of the reading screens.
class ReadingPalette {
  const ReadingPalette._(this.paper, this.card, this.border, this.ink);

  factory ReadingPalette.of(BuildContext context) {
    final colors = AppColors.of(context);
    return Theme.of(context).brightness == Brightness.dark
        ? ReadingPalette._(
            colors.background,
            colors.surface,
            colors.outline.withValues(alpha: 0.5),
            colors.onSurface,
          )
        : const ReadingPalette._(
            Color(0xFFFBF6EE),
            Color(0xFFFFFFFF),
            Color(0xFFEADFC8),
            Color(0xFF1E2430),
          );
  }

  final Color paper;
  final Color card;
  final Color border;
  final Color ink;
}

/// Gives a reading screen its paper background and app bar.
class ReadingTheme extends StatelessWidget {
  const ReadingTheme({required this.child, super.key});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final palette = ReadingPalette.of(context);
    final base = Theme.of(context);
    return Theme(
      data: base.copyWith(
        scaffoldBackgroundColor: palette.paper,
        appBarTheme: base.appBarTheme.copyWith(
          backgroundColor: palette.paper,
          surfaceTintColor: Colors.transparent,
          elevation: 0,
          scrolledUnderElevation: 0,
          foregroundColor: palette.ink,
          titleTextStyle: base.textTheme.titleLarge?.copyWith(
            color: palette.ink,
            fontWeight: FontWeight.w600,
            letterSpacing: 0.4,
          ),
        ),
      ),
      child: child,
    );
  }
}

/// The circular back control; nothing when there is nowhere to go back to.
class ReadingBackButton extends StatelessWidget {
  const ReadingBackButton({super.key});

  @override
  Widget build(BuildContext context) {
    if (!(ModalRoute.of(context)?.canPop ?? false)) {
      return const SizedBox.shrink();
    }
    final palette = ReadingPalette.of(context);
    return Padding(
      padding: const EdgeInsets.all(6),
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: palette.card,
          shape: BoxShape.circle,
          border: Border.all(color: palette.border),
        ),
        child: const BackButton(),
      ),
    );
  }
}

/// The rounded, bordered card every reading list and reader section uses.
class ReadingCard extends StatelessWidget {
  const ReadingCard({
    required this.child,
    this.onTap,
    this.padding = const EdgeInsets.all(16),
    super.key,
  });

  final Widget child;
  final VoidCallback? onTap;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    final palette = ReadingPalette.of(context);
    return Material(
      color: palette.card,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(20),
        side: BorderSide(color: palette.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(padding: padding, child: child),
      ),
    );
  }
}
