import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../config/theme.dart';
import '../../../core/providers/app_providers.dart';

class AuthScreen extends ConsumerStatefulWidget {
  const AuthScreen({super.key});

  @override
  ConsumerState<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends ConsumerState<AuthScreen> {
  final _tokenController = TextEditingController();
  final _emailController = TextEditingController();
  String? _savedEmail;
  String? _statusMessage;

  @override
  void initState() {
    super.initState();
    _loadSession();
  }

  Future<void> _loadSession() async {
    final storage = ref.read(secureStorageProvider);
    final email = await storage.getUserEmail();
    if (mounted) {
      setState(() => _savedEmail = email);
    }
  }

  Future<void> _saveToken() async {
    final token = _tokenController.text.trim();
    if (token.isEmpty) {
      setState(() => _statusMessage = 'Enter a Supabase JWT access token.');
      return;
    }
    final storage = ref.read(secureStorageProvider);
    await storage.saveAccessToken(token);
    await storage.saveUserEmail(_emailController.text.trim());
    ref.invalidate(integrationsHealthProvider);
    setState(() {
      _savedEmail = _emailController.text.trim();
      _statusMessage = 'Session token stored securely.';
    });
  }

  Future<void> _clearSession() async {
    await ref.read(secureStorageProvider).clearSession();
    _tokenController.clear();
    setState(() {
      _savedEmail = null;
      _statusMessage = 'Signed out.';
    });
  }

  @override
  void dispose() {
    _tokenController.dispose();
    _emailController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    final healthAsync = ref.watch(integrationsHealthProvider);

    return Scaffold(
      appBar: AppBar(
        leading: IconButton(
          icon: const Icon(Icons.arrow_back),
          onPressed: () => context.canPop() ? context.pop() : context.go('/plan'),
        ),
        title: const Text('Account & Diagnostics'),
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(1),
          child: Divider(height: 1, color: tokens.outlineVariant),
        ),
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: tokens.surfaceContainerLow,
              borderRadius: BorderRadius.circular(18),
              border: Border.all(color: tokens.outlineVariant),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Supabase Session', style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 8),
                Text(
                  _savedEmail != null && _savedEmail!.isNotEmpty
                      ? 'Signed in as $_savedEmail'
                      : 'No JWT token stored (local dev mode if enabled on backend).',
                  style: TextStyle(color: tokens.onSurfaceVariant),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _emailController,
                  decoration: const InputDecoration(
                    labelText: 'Email',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _tokenController,
                  decoration: const InputDecoration(
                    labelText: 'Supabase Access Token (JWT)',
                    border: OutlineInputBorder(),
                  ),
                  obscureText: true,
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    FilledButton(onPressed: _saveToken, child: const Text('Save Token')),
                    const SizedBox(width: 8),
                    OutlinedButton(onPressed: _clearSession, child: const Text('Sign Out')),
                  ],
                ),
                if (_statusMessage != null) ...[
                  const SizedBox(height: 8),
                  Text(_statusMessage!, style: TextStyle(color: tokens.electricTeal)),
                ],
              ],
            ),
          ),
          const SizedBox(height: 16),
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: tokens.surfaceContainerLow,
              borderRadius: BorderRadius.circular(18),
              border: Border.all(color: tokens.outlineVariant),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text('Live Integration Health', style: Theme.of(context).textTheme.titleMedium),
                    IconButton(
                      icon: const Icon(Icons.refresh),
                      onPressed: () => ref.invalidate(integrationsHealthProvider),
                    ),
                  ],
                ),
                healthAsync.when(
                  loading: () => const Padding(
                    padding: EdgeInsets.all(16),
                    child: Center(child: CircularProgressIndicator()),
                  ),
                  error: (err, _) => Text(
                    'Backend unreachable: $err',
                    style: TextStyle(color: tokens.redCongestion),
                  ),
                  data: (data) {
                    final overall = (data['overall_status'] ?? 'unknown').toString();
                    final services = data['integrations'] as Map<String, dynamic>? ?? {};
                    return Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('Overall: $overall', style: Theme.of(context).textTheme.labelLarge),
                        const SizedBox(height: 8),
                        ...services.entries.map((entry) {
                          final value = entry.value as Map<String, dynamic>? ?? {};
                          final status = (value['status'] ?? 'unknown').toString();
                          final color = status == 'healthy'
                              ? tokens.greenFeasible
                              : (status == 'not_configured' ? tokens.amberWarning : tokens.redCongestion);
                          return ListTile(
                            dense: true,
                            contentPadding: EdgeInsets.zero,
                            title: Text(entry.key),
                            subtitle: Text(
                              (value['message'] ?? '').toString(),
                              style: TextStyle(fontSize: 12, color: tokens.onSurfaceVariant),
                            ),
                            trailing: Chip(
                              label: Text(status, style: const TextStyle(fontSize: 11)),
                              backgroundColor: color.withValues(alpha: 0.16),
                            ),
                          );
                        }),
                      ],
                    );
                  },
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
