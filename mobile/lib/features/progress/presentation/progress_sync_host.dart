/// When the queue drains — section 31 (REQ-CACHE-007).
///
/// Around the signed-in shell, so it exists only with a session. It drains:
///
/// - when the shell first appears (app start or sign-in);
/// - each time the app returns to the foreground;
/// - and, from the controller, after an event is queued and when a postponed
///   event falls due while the app is open.
///
/// There is no background execution: nothing is sent while the app is not
/// running, and no connectivity plugin is used (none is in section 8.1). A
/// drain that finds the network down postpones and tries again on these
/// triggers.
library;

import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../application/progress_controller.dart';

class ProgressSyncHost extends ConsumerStatefulWidget {
  const ProgressSyncHost({required this.child, super.key});

  final Widget child;

  @override
  ConsumerState<ProgressSyncHost> createState() => _ProgressSyncHostState();
}

class _ProgressSyncHostState extends ConsumerState<ProgressSyncHost> {
  late final AppLifecycleListener _lifecycle;

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onResume: _drain);
    WidgetsBinding.instance.addPostFrameCallback((_) => _drain());
  }

  void _drain() {
    if (!mounted) return;
    unawaited(ref.read(progressControllerProvider.notifier).sync());
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
