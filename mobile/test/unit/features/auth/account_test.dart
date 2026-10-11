// Account checks and request bodies — ADR 0011 (K1 "Fields", B9, D6); Stage 8
// decision S8-D3; REQ-FE-007.
//
// The form checks mirror `backend/app/schemas/auth.py`, so what the server
// would refuse is refused locally first. A profile update carries only what
// changed, with an explicit null to clear a name. Nothing prints a password or
// an email.

import 'package:constitutionx/features/auth/data/account_dtos.dart';
import 'package:constitutionx/features/auth/domain/account.dart';
import 'package:constitutionx/features/profile/application/edit_profile_controller.dart';
import 'package:flutter_test/flutter_test.dart';

Registration _registration({
  String email = 'reader@example.test',
  String password = 'fixture-pass-12',
  String? confirmation,
  String? displayName,
}) => Registration(
  email: email,
  password: password,
  confirmation: confirmation ?? password,
  displayName: displayName,
);

final _profile = UserProfile(
  id: 'fixture-user',
  email: 'reader@example.test',
  displayName: 'Fixture Reader',
  timezoneOffsetMinutes: 330,
  createdAt: DateTime.utc(2026, 10),
);

void main() {
  group('email', () {
    final cases = <String, AccountProblem?>{
      '': AccountProblem.emailMissing,
      '   ': AccountProblem.emailMissing, // trimmed first
      'reader@example.test': null,
      '  reader@example.test  ': null,
      'a@b.c': null,
      'no-at-sign': AccountProblem.emailInvalid,
      'two@@example.test': AccountProblem.emailInvalid,
      '@example.test': AccountProblem.emailInvalid,
      'reader@': AccountProblem.emailInvalid,
      'reader@nodot': AccountProblem.emailInvalid,
      'reader@.example': AccountProblem.emailInvalid, // dot only first
      'reader@example.': AccountProblem.emailInvalid, // dot only last
      'read er@example.test': AccountProblem.emailInvalid,
      'reader@exa\u0007mple.test': AccountProblem.emailInvalid,
      '${'a' * 65}@example.test': AccountProblem.emailInvalid,
      'a@${'b' * 250}.test': AccountProblem.emailInvalid,
    };
    for (final MapEntry(key: email, value: problem) in cases.entries) {
      test('${email.length > 20 ? '${email.substring(0, 20)}…' : email} → '
          '${problem?.name ?? 'fine'}', () {
        expect(_registration(email: email).emailProblem, problem);
      });
    }

    test('surrounding spaces are trimmed, inner case kept as typed', () {
      expect(
        _registration(email: '  Reader@Example.test ').email,
        'Reader@Example.test',
      );
    });
  });

  group('registration password (B9)', () {
    test('12–128 characters, counted in code points, never trimmed', () {
      expect(
        _registration(password: '').passwordProblem,
        AccountProblem.passwordMissing,
      );
      expect(
        _registration(password: 'a' * 11).passwordProblem,
        AccountProblem.passwordTooShort,
      );
      expect(_registration(password: 'a' * 12).passwordProblem, isNull);
      expect(_registration(password: '😀' * 12).passwordProblem, isNull);
      expect(_registration(password: 'a' * 128).passwordProblem, isNull);
      expect(
        _registration(password: 'a' * 129).passwordProblem,
        AccountProblem.passwordTooLong,
      );
      expect(
        _registration(password: '  spaced pass  ').password,
        '  spaced pass  ',
      );
    });

    test('the confirmation must match, and is only judged once the password '
        'itself is acceptable', () {
      expect(
        _registration(confirmation: 'fixture-pass-13').confirmationProblem,
        AccountProblem.confirmationDiffers,
      );
      expect(
        _registration(password: 'short', confirmation: 'x').confirmationProblem,
        isNull,
      );
      expect(_registration().isValid, isTrue);
    });
  });

  group('display name', () {
    test('optional: blank is none, and a name is trimmed', () {
      expect(_registration(displayName: '   ').displayName, isNull);
      expect(_registration(displayName: ' Fixture ').displayName, 'Fixture');
    });

    test('up to 64 characters, with no control characters', () {
      expect(_registration(displayName: 'a' * 64).displayNameProblem, isNull);
      expect(
        _registration(displayName: 'a' * 65).displayNameProblem,
        AccountProblem.displayNameTooLong,
      );
      expect(
        _registration(displayName: 'line\nbreak').displayNameProblem,
        AccountProblem.displayNameInvalid,
      );
    });
  });

  group('request bodies', () {
    test('registration sends a display name only when one is given', () {
      expect(registerBody(_registration()), {
        'email': 'reader@example.test',
        'password': 'fixture-pass-12',
      });
      expect(registerBody(_registration(displayName: 'Fixture')), {
        'email': 'reader@example.test',
        'password': 'fixture-pass-12',
        'display_name': 'Fixture',
      });
    });

    test('a profile update sends only what changed; an emptied name is an '
        'explicit null (S8-D3)', () {
      ProfileUpdate update(String name, int offset) => profileUpdateFor(
        _profile,
        displayName: name,
        timezoneOffsetMinutes: offset,
      );

      expect(update('Fixture Reader', 330).isEmpty, isTrue);
      expect(update('  Fixture Reader ', 330).isEmpty, isTrue); // trimmed
      expect(updateProfileBody(update('New Name', 330)), {
        'display_name': 'New Name',
      });
      expect(updateProfileBody(update('', 330)), {'display_name': null});
      expect(updateProfileBody(update('Fixture Reader', -180)), {
        'timezone_offset_minutes': -180,
      });
      expect(updateProfileBody(update('', 0)), {
        'display_name': null,
        'timezone_offset_minutes': 0,
      });
    });

    test('an emptied name with no stored name changes nothing', () {
      final nameless = UserProfile(
        id: 'u',
        email: 'e@example.test',
        timezoneOffsetMinutes: 0,
        createdAt: DateTime.utc(2026),
      );
      expect(
        profileUpdateFor(
          nameless,
          displayName: '  ',
          timezoneOffsetMinutes: 0,
        ).isEmpty,
        isTrue,
      );
    });

    test('deletion sends the password exactly as typed (D6)', () {
      expect(deleteAccountBody(' pw '), {'password': ' pw '});
    });
  });

  group('time zones', () {
    test('offsets read as a reader writes them, with a true minus sign', () {
      expect(utcOffsetLabel(330), 'UTC+05:30');
      expect(utcOffsetLabel(0), 'UTC+00:00');
      expect(utcOffsetLabel(-210), 'UTC−03:30');
      expect(utcOffsetLabel(840), 'UTC+14:00');
      expect(utcOffsetLabel(-720), 'UTC−12:00');
    });

    test('every offered offset is one the API accepts, west to east', () {
      expect(
        commonTimezoneOffsets,
        orderedEquals([...commonTimezoneOffsets]..sort()),
      );
      expect(
        commonTimezoneOffsets.every(
          (o) => o >= minTimezoneOffset && o <= maxTimezoneOffset,
        ),
        isTrue,
      );
      expect(clampTimezoneOffset(900), maxTimezoneOffset);
      expect(clampTimezoneOffset(-900), minTimezoneOffset);
    });
  });

  test('nothing prints a password or an email (REQ-FE-007)', () {
    final registration = _registration();
    expect(registration.toString(), 'Registration()');
    expect(_profile.toString(), 'UserProfile()');
  });
}
