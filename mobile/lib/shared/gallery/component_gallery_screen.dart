/// Component gallery — REQ-DS-006.
///
/// Every design-system component in every state, on one scrollable page, used
/// for the visual review at each phase gate (REQ-UIX-015).
///
/// Debug-only: the route is registered under `kDebugMode` and this screen is
/// unreachable in a release build (REQ-ENV-003).
///
/// It lives in `shared/` rather than `features/` deliberately — it is a tool
/// for the design system, not one of the twenty modules in section 4.
///
/// The sections live in `sections/` so no file exceeds the 400-line limit
/// (REQ-ARCH-003).
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_spacing.dart';
import 'sections/gallery_controls_section.dart';
import 'sections/gallery_feedback_section.dart';

class ComponentGalleryScreen extends StatelessWidget {
  const ComponentGalleryScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Component gallery')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.only(bottom: AppSpacing.xxl),
          children: const [
            GalleryButtonsSection(),
            GalleryInputsSection(),
            GalleryContainersSection(),
            GalleryIndicatorsSection(),
            GalleryStatesSection(),
            GallerySourcesSection(),
            GalleryOverlaysSection(),
          ],
        ),
      ),
    );
  }
}
