import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../config/theme.dart';
import '../../../core/providers/app_providers.dart';
import '../../../data/models/models.dart';

/// Full-screen Google Maps–style destination search with Drift recent history,
/// proximity bias, 400 ms debounce, and stale-response cancellation.
class PlaceSearchScreen extends ConsumerStatefulWidget {
  final double? biasLat;
  final double? biasLon;

  const PlaceSearchScreen({super.key, this.biasLat, this.biasLon});

  @override
  ConsumerState<PlaceSearchScreen> createState() => _PlaceSearchScreenState();
}

class _PlaceSearchScreenState extends ConsumerState<PlaceSearchScreen> {
  final _ctrl = TextEditingController();
  Timer? _debounce;
  int _requestId = 0;
  bool _loading = false;
  String? _error;
  List<GeoPointModel> _results = [];
  List<GeoPointModel> _recents = [];

  @override
  void initState() {
    super.initState();
    _loadRecents();
  }

  Future<void> _loadRecents() async {
    try {
      final list = await ref.read(localDatabaseProvider).getRecentSearches(limit: 10);
      if (mounted) setState(() => _recents = list);
    } catch (_) {}
  }

  void _onChanged(String value) {
    _debounce?.cancel();
    final trimmed = value.trim();
    if (trimmed.length < 3) {
      _requestId++;
      setState(() {
        _results = [];
        _loading = false;
        _error = null;
      });
      return;
    }
    _debounce = Timer(const Duration(milliseconds: 400), () => _search(trimmed));
  }

  Future<void> _search(String query) async {
    final trimmed = query.trim();
    if (trimmed.length < 3) return;
    final reqId = ++_requestId;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final places = await ref.read(apiRepositoryProvider).geocodeSearch(
            trimmed,
            limit: 10,
            biasLat: widget.biasLat,
            biasLon: widget.biasLon,
          );
      if (mounted && reqId == _requestId) {
        setState(() {
          _results = places;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted && reqId == _requestId) {
        setState(() {
          _loading = false;
          _error = 'Search unavailable: $e';
        });
      }
    }
  }

  Future<void> _pick(GeoPointModel place) async {
    _debounce?.cancel();
    _requestId++;
    try {
      await ref.read(localDatabaseProvider).saveRecentSearch(place);
    } catch (_) {}
    if (mounted) context.pop(place);
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tokens = SkipTrafficTheme.tokens(context);
    final showingQuery = _ctrl.text.trim().length >= 3;
    final items = showingQuery ? _results : _recents;

    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 12, 12, 8),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                decoration: BoxDecoration(
                  color: tokens.surfaceContainerLow,
                  borderRadius: BorderRadius.circular(999),
                  border: Border.all(color: tokens.outlineVariant),
                ),
                child: Row(
                  children: [
                    IconButton(
                      icon: const Icon(Icons.arrow_back),
                      onPressed: () => context.pop(),
                    ),
                    Expanded(
                      child: TextField(
                        controller: _ctrl,
                        autofocus: true,
                        textInputAction: TextInputAction.search,
                        decoration: InputDecoration(
                          hintText: 'Search destination in Pune...',
                          hintStyle: TextStyle(color: tokens.onSurfaceVariant),
                          border: InputBorder.none,
                        ),
                        onChanged: _onChanged,
                        onSubmitted: _search,
                      ),
                    ),
                    if (_loading)
                      const Padding(
                        padding: EdgeInsets.only(right: 12),
                        child: SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        ),
                      )
                    else if (_ctrl.text.isNotEmpty)
                      IconButton(
                        icon: const Icon(Icons.close, size: 20),
                        onPressed: () {
                          _debounce?.cancel();
                          _requestId++;
                          setState(() {
                            _ctrl.clear();
                            _results = [];
                            _error = null;
                          });
                        },
                      ),
                  ],
                ),
              ),
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: Text(_error!, style: TextStyle(color: tokens.redCongestion, fontSize: 12)),
                ),
              ),
            if (!showingQuery && _recents.isNotEmpty)
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 8, 20, 4),
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    'Recent',
                    style: Theme.of(context)
                        .textTheme
                        .labelSmall
                        ?.copyWith(color: tokens.onSurfaceVariant),
                  ),
                ),
              ),
            Expanded(
              child: items.isEmpty
                  ? Center(
                      child: Text(
                        showingQuery
                            ? (_loading ? 'Searching Pune...' : 'No places found')
                            : 'Type at least 3 letters to search Pune',
                        style: TextStyle(color: tokens.onSurfaceVariant),
                      ),
                    )
                  : ListView.separated(
                      itemCount: items.length,
                      separatorBuilder: (_, _) => Divider(height: 1, indent: 68, color: tokens.outlineVariant),
                      itemBuilder: (context, idx) {
                        final place = items[idx];
                        return ListTile(
                          leading: CircleAvatar(
                            radius: 18,
                            backgroundColor: tokens.surfaceContainer,
                            child: Icon(
                              showingQuery ? Icons.place_outlined : Icons.history,
                              size: 18,
                              color: showingQuery ? tokens.electricTeal : tokens.onSurfaceVariant,
                            ),
                          ),
                          title: Text(
                            place.label ?? '${place.lat.toStringAsFixed(4)}, ${place.lon.toStringAsFixed(4)}',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontWeight: FontWeight.w600),
                          ),
                          subtitle: place.subtitle != null
                              ? Text(
                                  place.subtitle!,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: Theme.of(context)
                                      .textTheme
                                      .bodySmall
                                      ?.copyWith(color: tokens.onSurfaceVariant),
                                )
                              : null,
                          onTap: () => _pick(place),
                        );
                      },
                    ),
            ),
          ],
        ),
      ),
    );
  }
}
