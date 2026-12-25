import 'package:flutter/material.dart';

import '../../config/theme.dart';
import '../../data/models/models.dart';

String vehicleAssetPath(String category) {
  switch (category) {
    case 'petrol_two_wheeler':
      return 'assets/images/petrol_bike.png';
    case 'electric_car':
      return 'assets/images/ev_car.png';
    case 'diesel_car':
    case 'petrol_car':
      return 'assets/images/petrol_car.png';
    case 'electric_two_wheeler':
    default:
      return 'assets/images/ev_scooter.png';
  }
}

String vehicleShortLabel(String category) {
  switch (category) {
    case 'petrol_two_wheeler':
      return 'Petrol Bike';
    case 'electric_car':
      return 'EV Car';
    case 'diesel_car':
      return 'Diesel Car';
    case 'petrol_car':
      return 'Petrol Car';
    case 'electric_two_wheeler':
    default:
      return 'E-Scooter';
  }
}

/// Formats energy level per user preference:
/// EV -> battery percentage (%), Petrol / Diesel -> litres (L).
String formatVehicleLevel(VehicleModel v) {
  if (v.powertrain == 'electric') {
    return '${v.levelPct.round()}%';
  }
  return '${v.currentLevel.toStringAsFixed(1)} L';
}

double computeEstimatedUsableKm(VehicleModel v) {
  if (v.estimatedUsableRangeKm != null) return v.estimatedUsableRangeKm!;
  final reserve = v.capacity * (v.reserveThresholdPct / 100.0);
  final usable = (v.currentLevel - reserve).clamp(0.0, v.capacity);
  if (v.powertrain == 'electric') {
    return v.efficiencyValue > 0 ? usable / v.efficiencyValue : 0.0;
  }
  return usable * v.efficiencyValue;
}

/// Crisp translucent Stitch surface WITHOUT BackdropFilter blur so Android keeps
/// smooth 60 FPS over the GPU MapLibre platform view.
class StitchGlassSurface extends StatelessWidget {
  final Widget child;
  final BorderRadius borderRadius;
  final EdgeInsetsGeometry? padding;
  final Color? borderColor;
  final double borderWidth;
  final Color? backgroundColor;

  const StitchGlassSurface({
    super.key,
    required this.child,
    this.borderRadius = const BorderRadius.all(Radius.circular(24)),
    this.padding,
    this.borderColor,
    this.borderWidth = 1.0,
    this.backgroundColor,
  });

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    final bg = backgroundColor ?? tokens.surfaceContainerLow.withValues(alpha: 0.94);
    return Container(
      padding: padding,
      decoration: BoxDecoration(
        color: bg,
        borderRadius: borderRadius,
        border: Border.all(
          color: borderColor ?? tokens.outlineVariant,
          width: borderWidth,
        ),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.24),
            blurRadius: 12,
            offset: const Offset(0, 4),
          ),
        ],
      ),
      child: child,
    );
  }
}

class VehicleThumb extends StatelessWidget {
  final String category;
  final double size;
  final double radius;

  const VehicleThumb({
    super.key,
    required this.category,
    this.size = 44,
    this.radius = 22,
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(radius),
      ),
      padding: EdgeInsets.all(size * 0.08),
      child: Image.asset(
        vehicleAssetPath(category),
        fit: BoxFit.contain,
      ),
    );
  }
}

class FeasibilityPill extends StatelessWidget {
  final String text;
  final String status; // feasible | feasible_with_stops | infeasible | warning

  const FeasibilityPill({
    super.key,
    required this.text,
    required this.status,
  });

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    final Color bg;
    final Color fg;
    switch (status) {
      case 'feasible':
      case 'feasible_with_stops':
        bg = tokens.successContainer;
        fg = tokens.onSuccessContainer;
      case 'warning':
        bg = tokens.warningContainer;
        fg = tokens.onWarningContainer;
      default:
        bg = tokens.errorContainer;
        fg = tokens.onErrorContainer;
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        text,
        style: Theme.of(context).textTheme.bodySmall?.copyWith(
              color: fg,
              fontWeight: FontWeight.w600,
            ),
      ),
    );
  }
}

class SpatialFloatingTag extends StatelessWidget {
  final IconData icon;
  final String label;
  final Color? iconColor;
  final Color? backgroundColor;
  final Color? borderColor;
  final Color? textColor;
  final VoidCallback? onTap;

  const SpatialFloatingTag({
    super.key,
    required this.icon,
    required this.label,
    this.iconColor,
    this.backgroundColor,
    this.borderColor,
    this.textColor,
    this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    final content = StitchGlassSurface(
      borderRadius: BorderRadius.circular(999),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      backgroundColor: backgroundColor ?? tokens.surfaceContainerLow.withValues(alpha: 0.96),
      borderColor: borderColor ?? tokens.electricTeal,
      borderWidth: 1.4,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 15, color: iconColor ?? tokens.electricTeal),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.labelSmall?.copyWith(
                    color: textColor ?? Theme.of(context).colorScheme.onSurface,
                  ),
            ),
          ),
        ],
      ),
    );

    if (onTap == null) return content;
    return GestureDetector(onTap: onTap, child: content);
  }
}
