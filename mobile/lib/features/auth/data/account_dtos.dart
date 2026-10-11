/// The account wire contract — ADR 0011 (K1, C9, D6, D7); Stage 8 decision
/// S8-D3.
///
/// Requests carry exactly what the contract defines. A profile update sends
/// only the fields being changed, so `"display_name": null` clears the name
/// and a field left out keeps its stored value. These classes have no
/// `toString` of their own, so printing one never shows a password or an
/// email (REQ-FE-007).
///
/// Responses are decoded strictly: every key the contract defines must be
/// present with its type, timestamps must be UTC ISO-8601 with `Z` at second
/// precision, and a deletion receipt must say `deletion_requested`. Anything
/// else throws [FormatException] or a json_serializable exception, which the
/// repository turns into `internal`.
library;

import 'package:json_annotation/json_annotation.dart';

import '../domain/account.dart';

part 'account_dtos.g.dart';

const _contract = JsonSerializable(
  createToJson: false,
  fieldRename: FieldRename.snake,
  checked: true,
);

final _timestamp = RegExp(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$');

DateTime _utc(String value) {
  if (!_timestamp.hasMatch(value)) {
    throw const FormatException('not a UTC second-precision timestamp');
  }
  return DateTime.parse(value);
}

/// The `POST /auth/register` body: `email`, `password` and, when given,
/// `display_name`.
Map<String, Object?> registerBody(Registration registration) => {
  'email': registration.email,
  'password': registration.password,
  'display_name': ?registration.displayName,
};

/// The `PATCH /auth/me` body: only the fields [update] changes.
Map<String, Object?> updateProfileBody(ProfileUpdate update) => {
  // A cleared name is sent as an explicit null, so this one is not `?`.
  if (update.displayName case final change?) 'display_name': change.value,
  'timezone_offset_minutes': ?update.timezoneOffsetMinutes,
};

/// The `DELETE /auth/me` body: the account's password (D6).
Map<String, Object?> deleteAccountBody(String password) => {
  'password': password,
};

/// `UserProfile` (K1).
@_contract
class UserProfileDto {
  const UserProfileDto({
    required this.id,
    required this.email,
    required this.displayName,
    required this.timezoneOffsetMinutes,
    required this.createdAt,
  });

  factory UserProfileDto.fromJson(Map<String, dynamic> json) =>
      _$UserProfileDtoFromJson(json);

  @JsonKey(required: true)
  final String id;
  @JsonKey(required: true)
  final String email;
  @JsonKey(required: true)
  final String? displayName;
  @JsonKey(required: true)
  final int timezoneOffsetMinutes;
  @JsonKey(required: true)
  final String createdAt;

  UserProfile toDomain() {
    if (timezoneOffsetMinutes < minTimezoneOffset ||
        timezoneOffsetMinutes > maxTimezoneOffset) {
      throw const FormatException('a time-zone offset out of range');
    }
    return UserProfile(
      id: id,
      email: email,
      displayName: displayName,
      timezoneOffsetMinutes: timezoneOffsetMinutes,
      createdAt: _utc(createdAt),
    );
  }
}

/// `{"data": UserProfile, "meta": {}}`.
@_contract
class UserProfileEnvelopeDto {
  const UserProfileEnvelopeDto({required this.data});

  factory UserProfileEnvelopeDto.fromJson(Map<String, dynamic> json) =>
      _$UserProfileEnvelopeDtoFromJson(json);

  @JsonKey(required: true)
  final UserProfileDto data;
}

/// The `DELETE /auth/me` receipt (D7).
@_contract
class DeletionRequestedDto {
  const DeletionRequestedDto({
    required this.status,
    required this.deletionRequestedAt,
    required this.purgeAfter,
  });

  factory DeletionRequestedDto.fromJson(Map<String, dynamic> json) =>
      _$DeletionRequestedDtoFromJson(json);

  @JsonKey(required: true)
  final String status;
  @JsonKey(required: true)
  final String deletionRequestedAt;
  @JsonKey(required: true)
  final String purgeAfter;

  DeletionReceipt toDomain() {
    if (status != 'deletion_requested') {
      throw const FormatException('not a deletion receipt');
    }
    return DeletionReceipt(
      requestedAt: _utc(deletionRequestedAt),
      purgeAfter: _utc(purgeAfter),
    );
  }
}

/// `{"data": DeletionRequested, "meta": {}}`.
@_contract
class DeletionRequestedEnvelopeDto {
  const DeletionRequestedEnvelopeDto({required this.data});

  factory DeletionRequestedEnvelopeDto.fromJson(Map<String, dynamic> json) =>
      _$DeletionRequestedEnvelopeDtoFromJson(json);

  @JsonKey(required: true)
  final DeletionRequestedDto data;
}
