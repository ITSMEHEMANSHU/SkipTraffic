import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'config/theme.dart';
import 'core/providers/app_providers.dart';
import 'routing/app_router.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const ProviderScope(child: SkipTrafficApp()));
}

class SkipTrafficApp extends ConsumerWidget {
  const SkipTrafficApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final themeMode = ref.watch(themeModeProvider);
    return MaterialApp.router(
      title: 'SkipTraffic',
      debugShowCheckedModeBanner: false,
      themeMode: themeMode,
      theme: SkipTrafficTheme.light(),
      darkTheme: SkipTrafficTheme.dark(),
      routerConfig: appRouter,
    );
  }
}
