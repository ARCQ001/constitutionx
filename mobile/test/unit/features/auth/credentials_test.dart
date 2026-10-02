// Sign-in checks — REQ-SEC-002; ADR 0011 (K1 field rules, B9); Stage 10
// decisions S10-D9 and S10-D10.

import 'package:constitutionx/features/auth/domain/credentials.dart';
import 'package:flutter_test/flutter_test.dart';

Credentials _with({String email = 'a@example.test', String password = 'pw'}) =>
    Credentials(email: email, password: password);

void main() {
  test('the email is trimmed; the password is kept exactly as typed', () {
    final credentials = Credentials(
      email: '  a@example.test \t',
      password: ' pass word ',
    );

    expect(credentials.email, 'a@example.test');
    expect(credentials.password, ' pass word ');
    expect(credentials.emailProblem, isNull);
    expect(credentials.passwordProblem, isNull);
  });

  test('an email must be present and contain "@"', () {
    expect(_with(email: '').emailProblem, CredentialProblem.emailMissing);
    expect(_with(email: '   ').emailProblem, CredentialProblem.emailMissing);
    expect(
      _with(email: 'example.test').emailProblem,
      CredentialProblem.emailInvalid,
    );
    expect(_with(email: 'a@b').emailProblem, isNull);
  });

  test('a password is 1–128 characters, counted as the server counts, with '
      'no composition rules (B9)', () {
    expect(
      _with(password: '').passwordProblem,
      CredentialProblem.passwordMissing,
    );
    expect(_with(password: ' ').passwordProblem, isNull); // never trimmed
    expect(_with(password: 'a').passwordProblem, isNull);
    expect(_with(password: 'a' * 128).passwordProblem, isNull);
    expect(
      _with(password: 'a' * 129).passwordProblem,
      CredentialProblem.passwordTooLong,
    );
    // 128 emoji are 256 UTF-16 units but 128 characters: accepted.
    expect(_with(password: '😀' * 128).passwordProblem, isNull);
    expect(
      _with(password: '😀' * 129).passwordProblem,
      CredentialProblem.passwordTooLong,
    );
  });

  test('each problem has its approved message (S10-D9)', () {
    expect(
      {for (final p in CredentialProblem.values) p: p.message},
      {
        CredentialProblem.emailMissing: 'Enter your email address.',
        CredentialProblem.emailInvalid: 'Enter a valid email address.',
        CredentialProblem.passwordMissing: 'Enter your password.',
        CredentialProblem.passwordTooLong:
            'Passwords can be up to 128 characters.',
      },
    );
  });

  test('credentials never print the email or the password', () {
    final text = '${_with(password: 'fixture-secret')}';

    expect(text, 'Credentials()');
    expect(text, isNot(contains('example')));
    expect(text, isNot(contains('fixture-secret')));
  });
}
