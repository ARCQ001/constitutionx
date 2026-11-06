/// Picking a PDF with the system document picker — ADR 0016.
///
/// One platform channel to `MainActivity`, which uses Android's Storage Access Framework:
/// no storage permission and no picker package. The file is size-checked on the platform
/// side before its bytes cross into Dart.
library;

import 'package:flutter/services.dart';

class PickedPdf {
  const PickedPdf(this.name, this.bytes);

  final String name;
  final Uint8List bytes;
}

sealed class PickResult {
  const PickResult();
}

final class Picked extends PickResult {
  const Picked(this.file);

  final PickedPdf file;
}

final class PickCancelled extends PickResult {
  const PickCancelled();
}

final class PickFailed extends PickResult {
  const PickFailed(this.message);

  final String message;
}

class DocumentPicker {
  const DocumentPicker([this._channel = const MethodChannel(channelName)]);

  static const channelName = 'constitutionx/documents';

  final MethodChannel _channel;

  Future<PickResult> pickPdf() async {
    try {
      final result = await _channel.invokeMapMethod<String, Object?>('pickPdf');
      if (result == null) return const PickCancelled();
      final name = result['name'];
      final bytes = result['bytes'];
      if (name is! String || bytes is! Uint8List) {
        return const PickFailed('The file could not be read.');
      }
      final safe = name.toLowerCase().endsWith('.pdf') ? name : '$name.pdf';
      return Picked(PickedPdf(safe, bytes));
    } on PlatformException catch (error) {
      return PickFailed(
        error.code == 'too_large'
            ? 'This PDF is larger than the 10 MB limit.'
            : 'The file could not be read.',
      );
    } on MissingPluginException {
      return const PickFailed('Picking files is not available on this device.');
    }
  }
}
