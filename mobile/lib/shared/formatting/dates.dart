/// Dates as words — REQ-UIX-002.
///
/// A reader never sees an ISO string: a calendar date reads "1 May 2026". The
/// date is shown as given, with no time-zone conversion, so a source's
/// effective date or a UTC deadline reads as the server wrote it.
library;

const _months = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

/// [date]'s calendar date as words, e.g. "1 May 2026".
String humanDate(DateTime date) =>
    '${date.day} ${_months[date.month - 1]} ${date.year}';

final _isoDate = RegExp(r'^(\d{4})-(\d{2})-(\d{2})$');

/// A source's version: a dated version reads as a date; any other version is
/// shown as served.
String humanVersion(String version) {
  final match = _isoDate.firstMatch(version);
  if (match == null) return version;
  final [year, month, day] = [
    for (final group in [1, 2, 3]) int.parse(match[group]!),
  ];
  if (month < 1 || month > 12 || day < 1 || day > 31) return version;
  return humanDate(DateTime.utc(year, month, day));
}
