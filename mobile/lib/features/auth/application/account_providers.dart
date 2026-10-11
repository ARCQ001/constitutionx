/// The account repository's provider — REQ-FE-001; ADR 0011 (K1).
///
/// Registration (this module) and the Profile screens use the one account
/// repository, over the app's one API client. Profile reaches it only through
/// this provider and the [AccountRepository] interface (REQ-MOD-002).
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/api_client.dart';
import '../data/account_remote_data_source.dart';
import '../data/account_repository_impl.dart';
import '../domain/account_repository.dart';

/// The active account repository: the API, over the app's one client.
final accountRepositoryProvider = Provider<AccountRepository>(
  (ref) => AccountRepositoryImpl(
    AccountRemoteDataSource(ref.watch(apiClientProvider)),
  ),
);
