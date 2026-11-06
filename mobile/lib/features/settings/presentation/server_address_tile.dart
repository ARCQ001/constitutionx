/// "Server" row for local same-Wi-Fi use — development (local) builds only.
///
/// Shows the address this app is using and lets the user save the laptop's LAN address
/// (as the launcher prints it). The new address applies when the app is next opened.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/config/app_config.dart';
import '../../../core/config/server_address.dart';
import '../../../core/network/api_client.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';

class ServerAddressTile extends ConsumerWidget {
  const ServerAddressTile({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final config = ref.watch(appConfigProvider);
    if (config.environment != AppEnvironment.development) {
      return const SizedBox.shrink();
    }
    final colors = AppColors.of(context);
    return Semantics(
      container: true,
      child: Container(
        padding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.md,
          vertical: AppSpacing.xs,
        ),
        decoration: BoxDecoration(
          color: colors.surfaceVariant,
          borderRadius: BorderRadius.circular(AppRadius.md),
        ),
        child: Row(
          children: [
            Icon(Icons.wifi, size: 20, color: colors.onSurfaceVariant),
            const SizedBox(width: AppSpacing.xs),
            Expanded(
              child: Text(
                'Server: ${config.apiBaseUrl}',
                style: AppTypography.bodySmall.copyWith(
                  color: colors.onSurfaceVariant,
                ),
              ),
            ),
            TextButton(
              onPressed: () => showDialog<void>(
                context: context,
                builder: (_) => _ServerDialog(current: config.apiBaseUrl),
              ),
              child: const Text('Change'),
            ),
          ],
        ),
      ),
    );
  }
}

class _ServerDialog extends StatefulWidget {
  const _ServerDialog({required this.current});

  final String current;

  @override
  State<_ServerDialog> createState() => _ServerDialogState();
}

class _ServerDialogState extends State<_ServerDialog> {
  late final _text = TextEditingController(text: widget.current);
  String? _message;
  bool _busy = false;
  bool _saved = false;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _test({bool save = false}) async {
    final String address;
    try {
      address = validateServerAddress(_text.text);
    } on FormatException catch (error) {
      setState(() => _message = error.message);
      return;
    }
    setState(() {
      _busy = true;
      _message = 'Checking $address …';
    });
    final ok = await serverAnswers(address);
    if (ok && save) await const ServerAddressStore().write(address);
    if (!mounted) return;
    setState(() {
      _busy = false;
      _saved = ok && save;
      _message = !ok
          ? 'No answer from $address. Is the laptop on this Wi-Fi, the launcher '
                'running in Wi-Fi mode, and the address the one it shows?'
          : save
          ? 'Saved. Close the app completely and open it again to connect to '
                '$address.'
          : 'The server answers at $address.';
    });
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Server address'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Text(
            'Enter the Wi-Fi address the laptop launcher shows, for example '
            'http://192.168.1.5:8000. Phone and laptop must be on the same Wi-Fi.',
          ),
          const SizedBox(height: AppSpacing.sm),
          TextField(
            controller: _text,
            keyboardType: TextInputType.url,
            autocorrect: false,
            decoration: const InputDecoration(labelText: 'Server address'),
          ),
          if (_message != null) ...[
            const SizedBox(height: AppSpacing.sm),
            Semantics(liveRegion: true, child: Text(_message!)),
          ],
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: Text(_saved ? 'Close' : 'Cancel'),
        ),
        TextButton(
          onPressed: _busy ? null : _test,
          child: const Text('Test connection'),
        ),
        FilledButton(
          onPressed: _busy ? null : () => _test(save: true),
          child: const Text('Save'),
        ),
      ],
    );
  }
}
