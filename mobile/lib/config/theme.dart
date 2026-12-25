import 'package:flutter/material.dart';

@immutable
class SkipTrafficColors extends ThemeExtension<SkipTrafficColors> {
  final Color electricTeal;
  final Color amberWarning;
  final Color greenFeasible;
  final Color redCongestion;
  final Color surfaceContainerLow;
  final Color surfaceContainer;
  final Color surfaceContainerHigh;
  final Color outlineVariant;
  final Color onSurfaceVariant;
  final Color warningContainer;
  final Color onWarningContainer;
  final Color successContainer;
  final Color onSuccessContainer;
  final Color errorContainer;
  final Color onErrorContainer;
  final Color secondaryContainer;
  final Color onSecondaryContainer;

  const SkipTrafficColors({
    required this.electricTeal,
    required this.amberWarning,
    required this.greenFeasible,
    required this.redCongestion,
    required this.surfaceContainerLow,
    required this.surfaceContainer,
    required this.surfaceContainerHigh,
    required this.outlineVariant,
    required this.onSurfaceVariant,
    required this.warningContainer,
    required this.onWarningContainer,
    required this.successContainer,
    required this.onSuccessContainer,
    required this.errorContainer,
    required this.onErrorContainer,
    required this.secondaryContainer,
    required this.onSecondaryContainer,
  });

  static const lightTokens = SkipTrafficColors(
    electricTeal: Color(0xFF0EA5E9),
    amberWarning: Color(0xFFF59E0B),
    greenFeasible: Color(0xFF10B981),
    redCongestion: Color(0xFFEF4444),
    surfaceContainerLow: Color(0xFFF8FAFC),
    surfaceContainer: Color(0xFFF1F5F9),
    surfaceContainerHigh: Color(0xFFE2E8F0),
    outlineVariant: Color(0xFFCBD5E1),
    onSurfaceVariant: Color(0xFF475569),
    warningContainer: Color(0xFFFEF3C7),
    onWarningContainer: Color(0xFF92400E),
    successContainer: Color(0xFFD1FAE5),
    onSuccessContainer: Color(0xFF065F46),
    errorContainer: Color(0xFFFEE2E2),
    onErrorContainer: Color(0xFF991B1B),
    secondaryContainer: Color(0xFFE0F2FE),
    onSecondaryContainer: Color(0xFF0369A1),
  );

  static const darkTokens = SkipTrafficColors(
    electricTeal: Color(0xFF0EA5E9),
    amberWarning: Color(0xFFF59E0B),
    greenFeasible: Color(0xFF10B981),
    redCongestion: Color(0xFFEF4444),
    surfaceContainerLow: Color(0xFF121212),
    surfaceContainer: Color(0xFF18181B),
    surfaceContainerHigh: Color(0xFF27272A),
    outlineVariant: Color(0xFF27272A),
    onSurfaceVariant: Color(0xFFA1A1AA),
    warningContainer: Color(0xFF451A03),
    onWarningContainer: Color(0xFFFDE68A),
    successContainer: Color(0xFF064E3B),
    onSuccessContainer: Color(0xFFA7F3D0),
    errorContainer: Color(0xFF450A0A),
    onErrorContainer: Color(0xFFFECACA),
    secondaryContainer: Color(0xFF0C4A6E),
    onSecondaryContainer: Color(0xFFBAE6FD),
  );

  @override
  SkipTrafficColors copyWith({
    Color? electricTeal,
    Color? amberWarning,
    Color? greenFeasible,
    Color? redCongestion,
    Color? surfaceContainerLow,
    Color? surfaceContainer,
    Color? surfaceContainerHigh,
    Color? outlineVariant,
    Color? onSurfaceVariant,
    Color? warningContainer,
    Color? onWarningContainer,
    Color? successContainer,
    Color? onSuccessContainer,
    Color? errorContainer,
    Color? onErrorContainer,
    Color? secondaryContainer,
    Color? onSecondaryContainer,
  }) {
    return SkipTrafficColors(
      electricTeal: electricTeal ?? this.electricTeal,
      amberWarning: amberWarning ?? this.amberWarning,
      greenFeasible: greenFeasible ?? this.greenFeasible,
      redCongestion: redCongestion ?? this.redCongestion,
      surfaceContainerLow: surfaceContainerLow ?? this.surfaceContainerLow,
      surfaceContainer: surfaceContainer ?? this.surfaceContainer,
      surfaceContainerHigh: surfaceContainerHigh ?? this.surfaceContainerHigh,
      outlineVariant: outlineVariant ?? this.outlineVariant,
      onSurfaceVariant: onSurfaceVariant ?? this.onSurfaceVariant,
      warningContainer: warningContainer ?? this.warningContainer,
      onWarningContainer: onWarningContainer ?? this.onWarningContainer,
      successContainer: successContainer ?? this.successContainer,
      onSuccessContainer: onSuccessContainer ?? this.onSuccessContainer,
      errorContainer: errorContainer ?? this.errorContainer,
      onErrorContainer: onErrorContainer ?? this.onErrorContainer,
      secondaryContainer: secondaryContainer ?? this.secondaryContainer,
      onSecondaryContainer: onSecondaryContainer ?? this.onSecondaryContainer,
    );
  }

  @override
  SkipTrafficColors lerp(ThemeExtension<SkipTrafficColors>? other, double t) {
    if (other is! SkipTrafficColors) return this;
    return SkipTrafficColors(
      electricTeal: Color.lerp(electricTeal, other.electricTeal, t)!,
      amberWarning: Color.lerp(amberWarning, other.amberWarning, t)!,
      greenFeasible: Color.lerp(greenFeasible, other.greenFeasible, t)!,
      redCongestion: Color.lerp(redCongestion, other.redCongestion, t)!,
      surfaceContainerLow: Color.lerp(surfaceContainerLow, other.surfaceContainerLow, t)!,
      surfaceContainer: Color.lerp(surfaceContainer, other.surfaceContainer, t)!,
      surfaceContainerHigh: Color.lerp(surfaceContainerHigh, other.surfaceContainerHigh, t)!,
      outlineVariant: Color.lerp(outlineVariant, other.outlineVariant, t)!,
      onSurfaceVariant: Color.lerp(onSurfaceVariant, other.onSurfaceVariant, t)!,
      warningContainer: Color.lerp(warningContainer, other.warningContainer, t)!,
      onWarningContainer: Color.lerp(onWarningContainer, other.onWarningContainer, t)!,
      successContainer: Color.lerp(successContainer, other.successContainer, t)!,
      onSuccessContainer: Color.lerp(onSuccessContainer, other.onSuccessContainer, t)!,
      errorContainer: Color.lerp(errorContainer, other.errorContainer, t)!,
      onErrorContainer: Color.lerp(onErrorContainer, other.onErrorContainer, t)!,
      secondaryContainer: Color.lerp(secondaryContainer, other.secondaryContainer, t)!,
      onSecondaryContainer: Color.lerp(onSecondaryContainer, other.onSecondaryContainer, t)!,
    );
  }
}

class SkipTrafficTheme {
  const SkipTrafficTheme._();

  static const Color feasibleColor = Color(0xFF10B981);
  static const Color stopsRequiredColor = Color(0xFFF59E0B);
  static const Color infeasibleColor = Color(0xFFEF4444);

  static SkipTrafficColors tokens(BuildContext context) {
    return Theme.of(context).extension<SkipTrafficColors>() ?? SkipTrafficColors.darkTokens;
  }

  static TextTheme _buildTextTheme(TextTheme base, Color onSurface) {
    return base.copyWith(
      headlineLarge: base.headlineLarge?.copyWith(
        fontSize: 24,
        fontWeight: FontWeight.w700,
        letterSpacing: -0.25,
        color: onSurface,
      ),
      headlineMedium: base.headlineMedium?.copyWith(
        fontSize: 20,
        fontWeight: FontWeight.w600,
        letterSpacing: -0.2,
        color: onSurface,
      ),
      titleMedium: base.titleMedium?.copyWith(
        fontSize: 16,
        fontWeight: FontWeight.w600,
        color: onSurface,
      ),
      bodyMedium: base.bodyMedium?.copyWith(
        fontSize: 14,
        fontWeight: FontWeight.w400,
        color: onSurface,
      ),
      bodySmall: base.bodySmall?.copyWith(
        fontSize: 12,
        fontWeight: FontWeight.w400,
        color: onSurface,
      ),
      labelLarge: base.labelLarge?.copyWith(
        fontSize: 14,
        fontWeight: FontWeight.w600,
        letterSpacing: 0.1,
      ),
      labelSmall: base.labelSmall?.copyWith(
        fontSize: 12,
        fontWeight: FontWeight.w600,
        letterSpacing: 0.2,
      ),
    );
  }

  static ThemeData light() {
    const tokens = SkipTrafficColors.lightTokens;
    const onBg = Color(0xFF0F172A);
    const scheme = ColorScheme.light(
      primary: Color(0xFF006591),
      onPrimary: Colors.white,
      primaryContainer: Color(0xFF0EA5E9),
      onPrimaryContainer: Color(0xFF003751),
      secondary: Color(0xFF3C627D),
      onSecondary: Colors.white,
      secondaryContainer: Color(0xFFE0F2FE),
      onSecondaryContainer: Color(0xFF0369A1),
      surface: Colors.white,
      onSurface: onBg,
      error: Color(0xFFDC2626),
      onError: Colors.white,
    );
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.light,
      colorScheme: scheme,
      scaffoldBackgroundColor: Colors.white,
      textTheme: _buildTextTheme(ThemeData.light().textTheme, onBg),
      extensions: const [tokens],
      appBarTheme: const AppBarTheme(
        backgroundColor: Colors.white,
        foregroundColor: onBg,
        elevation: 0,
        surfaceTintColor: Colors.transparent,
      ),
    );
  }

  static ThemeData dark() {
    const tokens = SkipTrafficColors.darkTokens;
    const onBg = Colors.white;
    const scheme = ColorScheme.dark(
      primary: Color(0xFF38BDF8),
      onPrimary: Color(0xFF00344D),
      primaryContainer: Color(0xFF0EA5E9),
      onPrimaryContainer: Color(0xFF002B40),
      secondary: Color(0xFF94A3B8),
      onSecondary: Color(0xFF0F172A),
      secondaryContainer: Color(0xFF0C4A6E),
      onSecondaryContainer: Color(0xFFBAE6FD),
      surface: Colors.black,
      onSurface: onBg,
      error: Color(0xFFF87171),
      onError: Color(0xFF450A0A),
    );
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      colorScheme: scheme,
      scaffoldBackgroundColor: Colors.black,
      textTheme: _buildTextTheme(ThemeData.dark().textTheme, onBg),
      extensions: const [tokens],
      appBarTheme: const AppBarTheme(
        backgroundColor: Colors.black,
        foregroundColor: onBg,
        elevation: 0,
        surfaceTintColor: Colors.transparent,
      ),
    );
  }
}
