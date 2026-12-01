import Ionicons from '@expo/vector-icons/Ionicons';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, FlatList, RefreshControl, StyleSheet, Text, View } from 'react-native';

import { api } from '@/api/endpoints';
import type { Gate, GateRequest, GateRequestStatus } from '@/api/types';
import { Screen } from '@/components/Screen';
import { Chip, EmptyState, ErrorBanner } from '@/components/ui';
import { formatDateTime } from '@/format';
import { denialMessages, directionLabels, errorMessage, requestStatusLabels } from '@/messages';
import { colors, radius, space, type } from '@/theme';

const PAGE_SIZE = 20;

type StatusVisual = {
  icon: keyof typeof Ionicons.glyphMap;
  color: string;
  background: string;
  tone: 'success' | 'danger' | 'muted';
};

function statusVisual(status: GateRequestStatus): StatusVisual {
  if (status === 'opened') {
    return { icon: 'checkmark', color: colors.success, background: colors.successSoft, tone: 'success' };
  }
  if (status === 'pending' || status === 'sent') {
    return { icon: 'time-outline', color: colors.textMuted, background: colors.surfaceRaised, tone: 'muted' };
  }
  return { icon: 'close', color: colors.danger, background: colors.dangerSoft, tone: 'danger' };
}

function gateLabel(gate: Gate): string {
  return gate.direction === 'both' ? gate.name : directionLabels[gate.direction];
}

function HistoryRow({ item, gateName }: { item: GateRequest; gateName: string }) {
  const visual = statusVisual(item.status);
  const reason = item.status === 'denied' && item.denial_reason ? denialMessages[item.denial_reason] : null;
  const parts = [formatDateTime(item.requested_at), item.source === 'camera' ? 'камера' : null, reason];
  const subtitle = parts.filter(Boolean).join(' · ');
  return (
    <View style={styles.row}>
      <View style={[styles.statusIcon, { backgroundColor: visual.background }]}>
        <Ionicons name={visual.icon} size={18} color={visual.color} />
      </View>
      <View style={styles.rowText}>
        <Text style={styles.rowTitle} numberOfLines={1}>
          {gateName}
        </Text>
        <Text style={styles.rowSubtitle} numberOfLines={2}>
          {subtitle}
        </Text>
      </View>
      <Chip label={requestStatusLabels[item.status]} tone={visual.tone} />
    </View>
  );
}

export default function HistoryScreen() {
  const [items, setItems] = useState<GateRequest[]>([]);
  const [gateLabels, setGateLabels] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const busy = useRef(false);
  const generation = useRef(0);

  const loadGates = useCallback(async () => {
    const gates = await api.gates().catch(() => null);
    if (gates) {
      setGateLabels(Object.fromEntries(gates.map((gate) => [gate.id, gateLabel(gate)])));
    }
  }, []);

  const reload = useCallback(async () => {
    const current = ++generation.current;
    try {
      const [page] = await Promise.all([api.gateRequests(PAGE_SIZE, 0), loadGates()]);
      if (current !== generation.current) {
        return;
      }
      setItems(page);
      setHasMore(page.length === PAGE_SIZE);
      setError(null);
    } catch (loadError) {
      setError(errorMessage(loadError));
    }
  }, [loadGates]);

  useEffect(() => {
    void reload().finally(() => setLoading(false));
  }, [reload]);

  const onRefresh = async () => {
    setRefreshing(true);
    await reload();
    setRefreshing(false);
  };

  const onEndReached = async () => {
    if (!hasMore || busy.current || loading || refreshing) {
      return;
    }
    busy.current = true;
    setLoadingMore(true);
    const current = generation.current;
    try {
      const page = await api.gateRequests(PAGE_SIZE, items.length);
      if (current !== generation.current) {
        return;
      }
      setHasMore(page.length === PAGE_SIZE);
      setItems((current) => {
        const known = new Set(current.map((item) => item.id));
        return [...current, ...page.filter((item) => !known.has(item.id))];
      });
    } catch (loadError) {
      setError(errorMessage(loadError));
    } finally {
      busy.current = false;
      setLoadingMore(false);
    }
  };

  return (
    <Screen title="Історія" back>
      <FlatList
        data={items}
        keyExtractor={(item) => item.id}
        renderItem={({ item }) => <HistoryRow item={item} gateName={gateLabels[item.gate_id] ?? 'Ворота'} />}
        ItemSeparatorComponent={Separator}
        contentContainerStyle={styles.content}
        showsVerticalScrollIndicator={false}
        onEndReached={() => void onEndReached()}
        onEndReachedThreshold={0.4}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={() => void onRefresh()} tintColor={colors.accent} />
        }
        ListHeaderComponent={
          error ? (
            <View style={styles.header}>
              <ErrorBanner message={error} />
            </View>
          ) : undefined
        }
        ListEmptyComponent={
          loading ? (
            <ActivityIndicator color={colors.accent} style={styles.loader} />
          ) : error ? undefined : (
            <EmptyState
              icon="time-outline"
              title="Ще немає відкриттів"
              text="Тут з’являться всі ваші запити на відкриття воріт"
            />
          )
        }
        ListFooterComponent={
          loadingMore ? <ActivityIndicator color={colors.accent} style={styles.footerLoader} /> : undefined
        }
      />
    </Screen>
  );
}

function Separator() {
  return <View style={styles.separator} />;
}

const styles = StyleSheet.create({
  content: {
    paddingHorizontal: space.lg,
    paddingTop: space.sm,
    paddingBottom: space.xxl,
    flexGrow: 1,
  },
  header: {
    marginBottom: space.md,
  },
  loader: {
    marginVertical: space.xxl,
  },
  footerLoader: {
    marginVertical: space.lg,
  },
  separator: {
    height: space.sm,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
  },
  statusIcon: {
    width: 38,
    height: 38,
    borderRadius: 19,
    alignItems: 'center',
    justifyContent: 'center',
  },
  rowText: {
    flex: 1,
    gap: 2,
  },
  rowTitle: {
    ...type.body,
    fontWeight: '600',
    color: colors.text,
  },
  rowSubtitle: {
    ...type.caption,
    color: colors.textMuted,
  },
});
