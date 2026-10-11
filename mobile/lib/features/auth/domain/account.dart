/// Account entities and the checks made before anything is sent — ADR 0011
/// (K1 "Fields", B9, D6, D7, K3); section 47.1; REQ-SEC-002.
///
/// The checks mirror the server's own (`backend/app/schemas/auth.py`), so a
/// form refuses locally what the server would refuse, and says why in words:
///
/// - email: trimmed; 3–254 characters with exactly one `@`, a local part of
///   1–64 and a domain of 1–253 characters holding a dot that is neither first
///   nor last; no spaces or control characters;
/// - registration password: 12–128 characters, counted in code points, sent
///   exactly as typed — never trimmed — and never printed (B9);
/// - display name: optional; trimmed; 1–64 characters, no control characters;
///   an empty name means none;
/// - time-zone offset: whole minutes from UTC−12:00 to UTC+14:00.
///
/// Only the server can say whether an email is already registered (K3), and
/// whether a password is the account's.
library;

/// What stops a registration or profile field being sent, with the message
/// shown under it.
enum AccountProblem {
  emailMissing('Enter your email address.'),
  emailInvalid('Enter a valid email address.'),
  passwordMissing('Enter a password.'),
  passwordTooShort('Use at least 12 characters.'),
  passwordTooLong('Passwords can be up to 128 characters.'),
  confirmationDiffers("The passwords don't match."),
  displayNameTooLong('Display names can be up to 64 characters.'),
  displayNameInvalid('Remove line breaks and other control characters.'),
  currentPasswordMissing('Enter your password to confirm.'),
  currentPasswordWrong('That password is incorrect.');

  const AccountProblem(this.message);

  final String message;
}

/// The public profile (K1): never a hash, status or token.
final class UserProfile {
  const UserProfile({
    required this.id,
    required this.email,
    required this.timezoneOffsetMinutes,
    required this.createdAt,
    this.displayName,
  });

  /// Internal identifier. Never rendered (REQ-UIX-002).
  final String id;
  final String email;
  final String? displayName;
  final int timezoneOffsetMinutes;
  final DateTime createdAt;

  @override
  bool operator ==(Object other) =>
      other is UserProfile &&
      other.id == id &&
      other.email == email &&
      other.displayName == displayName &&
      other.timezoneOffsetMinutes == timezoneOffsetMinutes &&
      other.createdAt == createdAt;

  @override
  int get hashCode =>
      Object.hash(id, email, displayName, timezoneOffsetMinutes, createdAt);

  @override
  String toString() => 'UserProfile()'; // never the email (REQ-FE-007)
}

/// The receipt of a deletion request (D7): the account is unusable from now,
/// and is purged after [purgeAfter].
final class DeletionReceipt {
  const DeletionReceipt({required this.requestedAt, required this.purgeAfter});

  final DateTime requestedAt;
  final DateTime purgeAfter;
}

/// What a new account is created with.
final class Registration {
  Registration({
    required String email,
    required this.password,
    required this.confirmation,
    String? displayName,
  }) : email = email.trim(),
       displayName = _blankAsNull(displayName);

  static const minPasswordLength = 12;
  static const maxPasswordLength = 128;

  final String email;
  final String password;

  /// The password typed a second time. Checked here, never sent.
  final String confirmation;

  /// Trimmed; null when left blank.
  final String? displayName;

  AccountProblem? get emailProblem => emailProblemOf(email);

  AccountProblem? get passwordProblem {
    final length = password.runes.length;
    if (length == 0) return AccountProblem.passwordMissing;
    if (length < minPasswordLength) return AccountProblem.passwordTooShort;
    if (length > maxPasswordLength) return AccountProblem.passwordTooLong;
    return null;
  }

  AccountProblem? get confirmationProblem =>
      passwordProblem == null && confirmation != password
      ? AccountProblem.confirmationDiffers
      : null;

  AccountProblem? get displayNameProblem => displayNameProblemOf(displayName);

  bool get isValid =>
      emailProblem == null &&
      passwordProblem == null &&
      confirmationProblem == null &&
      displayNameProblem == null;

  @override
  String toString() => 'Registration()'; // never the email or the password
}

/// The fields a profile update changes; a field left null is not sent and
/// keeps its stored value (S8-D3).
final class ProfileUpdate {
  const ProfileUpdate({this.displayName, this.timezoneOffsetMinutes});

  /// The display name to store; [DisplayNameChange.clear] removes it.
  final DisplayNameChange? displayName;
  final int? timezoneOffsetMinutes;

  bool get isEmpty => displayName == null && timezoneOffsetMinutes == null;
}

/// A display-name change: a new name, or none at all.
final class DisplayNameChange {
  const DisplayNameChange.set(String this.value);

  const DisplayNameChange.clear() : value = null;

  /// The new name, or null to clear it.
  final String? value;
}

/// The time-zone offsets the API accepts, in minutes (K1).
const minTimezoneOffset = -720;
const maxTimezoneOffset = 840;

/// The offsets in use around the world, west to east, for choosing one.
const commonTimezoneOffsets = <int>[
  -720, -660, -600, -570, -540, -480, -420, -360, -300, -240, -210, -180, //
  -120, -60, 0, 60, 120, 180, 210, 240, 270, 300, 330, 345, 360, 390, 420, //
  480, 525, 540, 570, 600, 630, 660, 720, 765, 780, 840,
];

/// [minutes] from UTC as a reader writes it: "UTC+05:30", "UTC−03:00",
/// "UTC+00:00". The minus is the typographic sign, not a hyphen.
String utcOffsetLabel(int minutes) {
  final sign = minutes < 0 ? '−' : '+';
  final magnitude = minutes.abs();
  final hours = (magnitude ~/ 60).toString().padLeft(2, '0');
  final rest = (magnitude % 60).toString().padLeft(2, '0');
  return 'UTC$sign$hours:$rest';
}

/// [offset] if the API accepts it, else the nearest bound.
int clampTimezoneOffset(int offset) =>
    offset.clamp(minTimezoneOffset, maxTimezoneOffset);

AccountProblem? emailProblemOf(String email) {
  if (email.isEmpty) return AccountProblem.emailMissing;
  final length = email.runes.length;
  final parts = email.split('@');
  if (length < 3 || length > 254 || parts.length != 2) {
    return AccountProblem.emailInvalid;
  }
  final [local, domain] = parts;
  final localLength = local.runes.length;
  final domainLength = domain.runes.length;
  if (localLength < 1 || localLength > 64) return AccountProblem.emailInvalid;
  if (domainLength < 1 || domainLength > 253) {
    return AccountProblem.emailInvalid;
  }
  if (domain.length < 3 ||
      !domain.substring(1, domain.length - 1).contains('.')) {
    return AccountProblem.emailInvalid;
  }
  if (email.runes.any(_isSpaceOrControl)) return AccountProblem.emailInvalid;
  return null;
}

AccountProblem? displayNameProblemOf(String? name) {
  if (name == null) return null;
  if (name.runes.length > 64) return AccountProblem.displayNameTooLong;
  if (name.runes.any(_isControl)) return AccountProblem.displayNameInvalid;
  return null;
}

String? _blankAsNull(String? value) {
  final trimmed = value?.trim();
  return trimmed == null || trimmed.isEmpty ? null : trimmed;
}

bool _isControl(int rune) => rune < 0x20 || (rune >= 0x7F && rune < 0xA0);

bool _isSpaceOrControl(int rune) =>
    _isControl(rune) ||
    rune == 0x20 ||
    rune == 0xA0 ||
    rune == 0x1680 ||
    (rune >= 0x2000 && rune <= 0x200A) ||
    rune == 0x2028 ||
    rune == 0x2029 ||
    rune == 0x202F ||
    rune == 0x205F ||
    rune == 0x3000;
