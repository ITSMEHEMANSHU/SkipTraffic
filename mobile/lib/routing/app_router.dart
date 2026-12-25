import 'package:go_router/go_router.dart';

import '../features/authentication/presentation/auth_screen.dart';
import '../features/navigation/presentation/navigation_screen.dart';
import '../features/route_planning/presentation/place_search_screen.dart';
import '../features/route_planning/presentation/route_comparison_screen.dart';
import '../features/route_planning/presentation/route_planner_screen.dart';
import '../features/stations/presentation/stations_screen.dart';
import '../features/trip_history/presentation/trip_history_screen.dart';
import '../features/vehicles/presentation/vehicles_screen.dart';

final appRouter = GoRouter(
  initialLocation: '/plan',
  routes: [
    GoRoute(
      path: '/plan',
      builder: (context, state) => const RoutePlannerScreen(),
    ),
    GoRoute(
      path: '/search',
      builder: (context, state) {
        final extra = state.extra as Map<String, double>?;
        return PlaceSearchScreen(biasLat: extra?['lat'], biasLon: extra?['lon']);
      },
    ),
    GoRoute(
      path: '/vehicles',
      builder: (context, state) => const VehiclesScreen(),
    ),
    GoRoute(
      path: '/routes',
      builder: (context, state) => const RouteComparisonScreen(),
    ),
    GoRoute(
      path: '/navigate',
      builder: (context, state) => const NavigationScreen(),
    ),
    GoRoute(
      path: '/stations',
      builder: (context, state) => const StationsScreen(),
    ),
    GoRoute(
      path: '/history',
      builder: (context, state) => const TripHistoryScreen(),
    ),
    GoRoute(
      path: '/auth',
      builder: (context, state) => const AuthScreen(),
    ),
  ],
);
