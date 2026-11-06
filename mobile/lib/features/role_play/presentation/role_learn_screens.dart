/// Learning a role before acting in it — section 19; REQ-FE-003, REQ-UIX-008.
///
/// The roles list and one role's constitutional basis, powers and limits, each
/// with the Articles it rests on, exactly as the server serves them
/// (`GET /role-play/roles`: verified roles only). The detail ends with the
/// role's practice scenarios. Nothing is computed or inferred here: a role
/// without listed powers or limits says so rather than guessing.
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
import '../../../shared/components/app_list_tile.dart';
import '../../../shared/components/app_section_header.dart';
import '../../../shared/models/view_state.dart';
import '../application/role_play_controllers.dart';
import '../domain/role_play.dart';
import 'role_play_list_screen.dart';

const _limitsNote =
    'Powers and limits are summaries of the cited Articles for learning, not '
    'legal advice. A power is exercised only within its limits.';

class RoleListScreen extends ConsumerStatefulWidget {
  const RoleListScreen({super.key});

  @override
  ConsumerState<RoleListScreen> createState() => _RoleListState();
}

class _RoleListState extends ConsumerState<RoleListScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _load();
    });
  }

  void _load() => ref.read(rolePlayRolesProvider.notifier).load();

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(rolePlayRolesProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Learn the roles')),
      body: SafeArea(
        child: switch (state) {
          ViewInitial() => const SizedBox.shrink(),
          ViewLoading() => const Center(
            child: CircularProgressIndicator(semanticsLabel: 'Loading roles'),
          ),
          ViewSuccess(:final data) => ListView(
            padding: const EdgeInsets.all(AppSpacing.md),
            children: [
              for (final role in data)
                Padding(
                  key: ValueKey<String>(role.id),
                  padding: const EdgeInsets.only(bottom: AppSpacing.xs),
                  child: AppCard(
                    padding: EdgeInsets.zero,
                    child: AppListTile(
                      leading: const Icon(Icons.account_balance_outlined),
                      title: role.name,
                      subtitle:
                          '${role.powers.length} powers · '
                          '${role.limitations.length} limits',
                      onTap: () =>
                          context.push(AppRoutes.rolePlayRole(role.id)),
                    ),
                  ),
                ),
            ],
          ),
          ViewEmpty() => AppEmptyState(
            icon: Icons.account_balance_outlined,
            title: 'No roles yet',
            message:
                'Roles appear here once their powers and limits have been '
                'reviewed and verified against their sources.',
            actionLabel: 'Check again',
            onAction: _load,
          ),
          ViewError(:final message) => AppErrorState(
            message: message,
            onRetry: _load,
          ),
        },
      ),
    );
  }
}

class RoleDetailScreen extends ConsumerStatefulWidget {
  const RoleDetailScreen({required this.roleId, super.key});

  final String roleId;

  @override
  ConsumerState<RoleDetailScreen> createState() => _RoleDetailState();
}

class _RoleDetailState extends ConsumerState<RoleDetailScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (ref.read(rolePlayRolesProvider) is! ViewSuccess) {
        ref.read(rolePlayRolesProvider.notifier).load();
      }
      ref.read(rolePlayScenariosProvider.notifier).load();
    });
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(rolePlayRolesProvider);
    final role = switch (state) {
      ViewSuccess(:final data) =>
        data.where((r) => r.id == widget.roleId).firstOrNull,
      _ => null,
    };
    return Scaffold(
      appBar: AppBar(title: Text(role?.name ?? 'Role')),
      body: SafeArea(
        child: switch (state) {
          ViewSuccess() when role != null => _RoleBody(role: role),
          ViewSuccess() || ViewEmpty() => const AppEmptyState(
            icon: Icons.account_balance_outlined,
            title: 'Role not available',
            message: 'This role is not among the reviewed roles.',
          ),
          ViewError(:final message) => AppErrorState(
            message: message,
            onRetry: () => ref.read(rolePlayRolesProvider.notifier).load(),
          ),
          _ => const Center(
            child: CircularProgressIndicator(semanticsLabel: 'Loading role'),
          ),
        },
      ),
    );
  }
}

class _RoleBody extends ConsumerWidget {
  const _RoleBody({required this.role});

  final RolePlayRole role;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final scenarios = switch (ref.watch(rolePlayScenariosProvider)) {
      ViewSuccess(:final data) =>
        data.where((s) => s.roleName == role.name).toList(),
      _ => const <RolePlayScenario>[],
    };
    return ListView(
      padding: const EdgeInsets.all(AppSpacing.md),
      children: [
        if (role.description case final description?)
          Text(description, style: AppTypography.bodyLarge),
        if (role.constitutionalBasis case final basis?) ...[
          const SizedBox(height: AppSpacing.sm),
          const AppSectionHeader(title: 'Constitutional basis'),
          Text(basis, style: AppTypography.bodyMedium),
        ],
        const SizedBox(height: AppSpacing.sm),
        ..._understand(role),
        const SizedBox(height: AppSpacing.xs),
        _Note(text: _limitsNote),
        if (scenarios.isNotEmpty) ...[
          const SizedBox(height: AppSpacing.md),
          const AppSectionHeader(title: 'Practise this role'),
          for (final s in scenarios)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.xs),
              child: RolePlayScenarioItem(
                scenario: s,
                onTap: () => context.push(AppRoutes.rolePlay(s.id)),
              ),
            ),
        ],
      ],
    );
  }
}

/// Four sections when the record says who holds each item and what needs
/// another authority (the proposed profile fields); otherwise powers and limits
/// exactly as stored. Nothing is sorted by guessing.
List<Widget> _understand(RolePlayRole role) {
  final all = [...role.powers, ...role.limitations];
  final profiled = all.any((i) => i.kind != null || i.holder != null);
  if (!profiled) {
    return [
      _Authorities(title: 'Powers', items: role.powers),
      const SizedBox(height: AppSpacing.sm),
      _Authorities(title: 'Limits', items: role.limitations),
    ];
  }
  return [
    const AppSectionHeader(title: 'Understand your role'),
    _Authorities(
      title: 'Powers and responsibilities',
      items: [
        for (final i in role.powers)
          if (i.kind != 'who_holds') i,
      ],
    ),
    const SizedBox(height: AppSpacing.sm),
    _Authorities(
      title: 'Limits and prohibited actions',
      items: [
        for (final i in role.limitations)
          if (i.requires == null) i,
      ],
    ),
    const SizedBox(height: AppSpacing.sm),
    _Authorities(
      title: 'Needs another authority, approval or procedure',
      items: [
        for (final i in role.limitations)
          if (i.requires != null) i,
      ],
    ),
    const SizedBox(height: AppSpacing.sm),
    _Authorities(
      title: 'The office or the institution?',
      items: [
        for (final i in role.powers)
          if (i.kind == 'who_holds') i,
      ],
    ),
  ];
}

String? _holderLabel(String? holder) => switch (holder) {
  'individual_office' => 'Individual office',
  'council_of_ministers' => 'Council of Ministers (collective)',
  'president' => 'President',
  'parliament' => 'Parliament',
  'constitution' => 'Set by the Constitution',
  _ => null,
};

class _Authorities extends StatelessWidget {
  const _Authorities({required this.title, required this.items});

  final String title;
  final List<RoleAuthority> items;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        AppSectionHeader(title: title),
        if (items.isEmpty)
          Text(
            'None listed in the reviewed record.',
            style: AppTypography.bodyMedium,
          ),
        for (final item in items)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpacing.xs),
            child: AppCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(item.title, style: AppTypography.titleMedium),
                  if (_holderLabel(item.holder) case final holder?) ...[
                    const SizedBox(height: AppSpacing.xxs),
                    AppChip(label: holder, tone: AppChipTone.info),
                  ],
                  const SizedBox(height: AppSpacing.xxs),
                  Text(item.description, style: AppTypography.bodyMedium),
                  if (item.requires case final requires?) ...[
                    const SizedBox(height: AppSpacing.xs),
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        ExcludeSemantics(
                          child: Icon(
                            Icons.how_to_reg_outlined,
                            size: AppIconSize.sm,
                            color: colors.warning,
                          ),
                        ),
                        const SizedBox(width: AppSpacing.xs),
                        Expanded(
                          child: Text(
                            'Requires: $requires',
                            style: AppTypography.bodyMedium,
                          ),
                        ),
                      ],
                    ),
                  ],
                  if (item.articleRefs.isNotEmpty) ...[
                    const SizedBox(height: AppSpacing.xs),
                    Wrap(
                      spacing: AppSpacing.xs,
                      runSpacing: AppSpacing.xs,
                      children: [
                        for (final ref in item.articleRefs)
                          AppChip(
                            label: 'Article $ref',
                            icon: Icons.menu_book_outlined,
                            tone: AppChipTone.primary,
                          ),
                      ],
                    ),
                  ],
                ],
              ),
            ),
          ),
      ],
    );
  }
}

/// A quiet note panel, set apart from the role's own record.
class _Note extends StatelessWidget {
  const _Note({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Container(
      padding: const EdgeInsets.all(AppSpacing.sm),
      decoration: BoxDecoration(
        color: colors.surfaceVariant,
        borderRadius: BorderRadius.circular(AppRadius.md),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          ExcludeSemantics(
            child: Icon(
              Icons.info_outline,
              size: AppIconSize.sm,
              color: colors.info,
            ),
          ),
          const SizedBox(width: AppSpacing.xs),
          Expanded(
            child: Text(
              text,
              style: AppTypography.bodySmall.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
