/// Role Play scenarios — section 19; REQ-FE-003, REQ-UIX-008, REQ-UIX-009.
///
/// Exhaustive over [ViewState]. Empty is the true state until a scenario and
/// its role have been reviewed and verified (ADR 0015): nothing unreviewed is
/// served, so nothing unreviewed can be listed.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_empty_state.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_library_filter.dart';
import '../../../shared/components/app_list_tile.dart';
import '../../../shared/components/app_skeleton.dart';
import '../../../shared/models/view_state.dart';
import '../../auth/application/auth_controller.dart';
import '../application/role_play_controllers.dart';
import '../domain/role_play.dart';

class RolePlayListScreen extends ConsumerStatefulWidget {
  const RolePlayListScreen({super.key});

  @override
  ConsumerState<RolePlayListScreen> createState() => _RolePlayListState();
}

class _RolePlayListState extends ConsumerState<RolePlayListScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _load();
    });
  }

  void _load() => ref.read(rolePlayScenariosProvider.notifier).load();

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(rolePlayScenariosProvider);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Role Play'),
        actions: [
          TextButton.icon(
            onPressed: () => context.push(AppRoutes.rolePlayRoles),
            icon: const Icon(Icons.school_outlined),
            label: const Text('Learn the roles'),
          ),
        ],
      ),
      body: SafeArea(
        child: switch (state) {
          ViewInitial() => const SizedBox.shrink(),
          ViewLoading() => Semantics(
            label: 'Loading scenarios',
            child: ExcludeSemantics(
              child: ListView.builder(
                itemCount: 4,
                itemBuilder: (context, index) => const Padding(
                  padding: EdgeInsets.only(bottom: AppSpacing.xs),
                  child: AppListItemSkeleton(),
                ),
              ),
            ),
          ),
          ViewSuccess(:final data) => _RolePlayLibrary(scenarios: data),
          ViewEmpty() => AppEmptyState(
            icon: Icons.theater_comedy_outlined,
            title: 'No scenarios yet',
            message:
                'Role-play scenarios will appear here once they have been '
                'reviewed and verified against their sources.',
            actionLabel: 'Check again',
            onAction: _load,
          ),
          ViewError(:final message, retryable: true) => AppErrorState(
            message: message,
            onRetry: _load,
          ),
          ViewError(:final message) => AppErrorState(
            message: message,
            onRetry: () =>
                ref.read(authControllerProvider.notifier).endSession(),
            retryLabel: 'Sign in',
            retryIcon: Icons.login,
          ),
        },
      ),
    );
  }
}

/// The served scenarios with search and a role filter: the library holds dozens of
/// scenarios across several roles.
class _RolePlayLibrary extends StatefulWidget {
  const _RolePlayLibrary({required this.scenarios});

  final List<RolePlayScenario> scenarios;

  @override
  State<_RolePlayLibrary> createState() => _RolePlayLibraryState();
}

class _RolePlayLibraryState extends State<_RolePlayLibrary> {
  String _query = '';
  String? _role;

  @override
  Widget build(BuildContext context) {
    final roles = {for (final s in widget.scenarios) s.roleName}.toList()
      ..sort();
    final shown = [
      for (final s in widget.scenarios)
        if ((_role == null || s.roleName == _role) &&
            matchesQuery(_query, [s.title, s.roleName, s.description]))
          s,
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        AppLibraryFilter(
          facets: roles,
          selected: _role,
          onFacet: (role) => setState(() => _role = role),
          onQuery: (query) => setState(() => _query = query),
          hint: 'Search scenarios, roles or topics',
          shown: shown.length,
          total: widget.scenarios.length,
        ),
        Expanded(
          child: shown.isEmpty
              ? const AppEmptyState(
                  icon: Icons.search_off,
                  title: 'No matching scenarios',
                  message: 'Try another word or choose All roles.',
                )
              : ListView.builder(
                  padding: const EdgeInsets.fromLTRB(
                    AppSpacing.md,
                    0,
                    AppSpacing.md,
                    AppSpacing.md,
                  ),
                  itemCount: shown.length,
                  itemBuilder: (context, index) => Padding(
                    key: ValueKey<String>(shown[index].id),
                    padding: const EdgeInsets.only(bottom: AppSpacing.xs),
                    child: RolePlayScenarioItem(
                      scenario: shown[index],
                      onTap: () =>
                          context.push(AppRoutes.rolePlay(shown[index].id)),
                    ),
                  ),
                ),
        ),
      ],
    );
  }
}

/// One scenario row, read as one sentence (REQ-A11Y-008).
class RolePlayScenarioItem extends StatelessWidget {
  const RolePlayScenarioItem({required this.scenario, this.onTap, super.key});

  final RolePlayScenario scenario;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final subtitle = [
      'As ${scenario.roleName}',
      ?scenario.description,
    ].join(' · ');
    return AppCard(
      padding: EdgeInsets.zero,
      child: AppListTile(
        leading: CircleAvatar(
          backgroundColor: facetTint(context, scenario.roleName),
          foregroundColor: Theme.of(context).colorScheme.onSurface,
          child: const Icon(Icons.theater_comedy_outlined, size: 20),
        ),
        title: scenario.displayTitle,
        subtitleMaxLines: 3,
        subtitle: subtitle,
        onTap: onTap,
        semanticLabel: '${scenario.displayTitle}, $subtitle',
      ),
    );
  }
}
