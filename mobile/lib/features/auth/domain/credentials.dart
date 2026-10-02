/// Sign-in credentials and their checks — REQ-SEC-002; ADR 0011 (K1 field
/// rules, B9); Stage 10 decisions S10-D9 and S10-D10.
///
/// Sign-in checks only what needs no server: an email containing `@`, and a
/// password of 1–128 characters. There are no composition rules; those belong
/// to registration (B9), and only the server knows whether the pair is right.
///
/// The email is trimmed, as the server trims it (K1). The password is sent
/// exactly as typed, spaces included, and neither is ever printed.
library;

/// What stops a field being sent, with the message shown under it.
enum CredentialProblem {
  emailMissing('Enter your email address.'),
  emailInvalid('Enter a valid email address.'),
  passwordMissing('Enter your password.'),
  passwordTooLong('Passwords can be up to 128 characters.');

  const CredentialProblem(this.message);

  final String message;
}

final class Credentials {
  Credentials({required String email, required this.password})
    : email = email.trim();

  /// The longest password the API accepts, in characters (K1).
  static const maxPasswordLength = 128;

  final String email;
  final String password;

  CredentialProblem? get emailProblem => switch (email) {
    '' => CredentialProblem.emailMissing,
    _ when !email.contains('@') => CredentialProblem.emailInvalid,
    _ => null,
  };

  /// Counted in characters (code points), as the server counts, not in UTF-16
  /// units: an emoji is one character.
  CredentialProblem? get passwordProblem => switch (password) {
    '' => CredentialProblem.passwordMissing,
    _ when password.runes.length > maxPasswordLength =>
      CredentialProblem.passwordTooLong,
    _ => null,
  };

  @override
  String toString() => 'Credentials()'; // never the email or the password
}
