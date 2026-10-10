// The committed Part III texts, read where the backend keeps them.
//
// These are the owner-verified records (ADR 0012, G3), read straight from the
// repository's extraction file rather than copied into the app's tests, so
// the renderer is proven on exactly the text the server serves and no
// constitutional wording is retyped here (REQ-AGT-003). `flutter test` runs
// from mobile/, and CI checks out the whole repository.

import 'dart:convert';
import 'dart:io';

final _file = File('../backend/data/processed/part_iii_articles.jsonl');

/// Every committed record's `official_text`, by Article number, in file order.
final Map<String, String> partIIITexts = {
  for (final line in _file.readAsLinesSync(encoding: utf8))
    if (line.isNotEmpty)
      (jsonDecode(line) as Map<String, Object?>)['number']! as String:
          (jsonDecode(line) as Map<String, Object?>)['official_text']!
              as String,
};

/// Every committed record's `title`, by Article number, in file order.
final Map<String, String> partIIITitles = {
  for (final line in _file.readAsLinesSync(encoding: utf8))
    if (line.isNotEmpty)
      (jsonDecode(line) as Map<String, Object?>)['number']! as String:
          (jsonDecode(line) as Map<String, Object?>)['title']! as String,
};

/// The Articles the source prints as omitted.
final Set<String> omittedPartIII = {
  for (final line in _file.readAsLinesSync(encoding: utf8))
    if (line.isNotEmpty &&
        (jsonDecode(line) as Map<String, Object?>)['omitted'] == true)
      (jsonDecode(line) as Map<String, Object?>)['number']! as String,
};
