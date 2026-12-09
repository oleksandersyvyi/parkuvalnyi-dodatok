import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, FlatList, RefreshControl, StyleSheet, Text, View } from 'react-native';

import { api } from '@/api/endpoints';
import type { Gate, GateRequest, GateRequestStatus } from '@/api/types';
import { Screen } from '@/components/Screen';
import { EmptyState, ErrorBanner, StatusText, type StatusTone } from '@/components/ui';
import { formatDateTime } from '@/format';
import { denialMessages, directionLabels, errorMessage, guestEntryLabel, requestStatusLabels } from '@/messages';
import { colors, space, type } from '@/theme';

const PAGE_SIZE = 20;

function statusTone(status: GateRequestStatus): StatusTone {
  if (status === 'opened') {
    return 'success';
  }
  if (status === 'pending' || status === 'sent') {
    return 'muted';
  }
  return 'danger';
}

function gateLabel(gate: Gate): string {
  return gate.direction === 'both' ? gate.name : directionLabels[gate.direction];
}

function HistoryRow({
  item,
  gateName,
  guestPlates,
}: {
  item: GateRequest;
  gateName: string;
  guestPlates: Record<string, string>;
}) {
  const reason = item.status === 'denied' && item.denial_reason ? denialMessages[item.denial_reason] : null;
  const guest = item.guest_pass_id ? guestEntryLabel(guestPlates[item.guest_pass_id]) : null;
  const parts = [
    formatDateTime(item.requested_at),
    guest ? gateName : null,
    item.source === 'camera' ? 'камера' : null,
    reason,
  ];
  const subtitle = parts.filter(Boolean).join(' · ');
  return (
    <View style={styles.row}>
      <View style={styles.rowText}>
        <Text style={styles.rowTitle} numberOfLines={1}>
          {guest ?? gateName}
        </Text>
        <Text style={styles.rowSubtitle} numberOfLines={2}>
          {subtitle}
        </Text>
      </View>
      <StatusText label={requestStatusLabels[item.status]} tone={statusTone(item.status)} />
    </View>
  );
}

export default function HistoryScreen() {
  const [items, setItems] = useState<GateRequest[]>([]);
  const [gateLabels, setGateLabels] = useState<Record<string, string>>({});
  const [guestPlates, setGuestPlates] = useState<Record<string, string>>({});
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

  const loadGuests = useCallback(async () => {
    const passes = await api.guestPasses().catch(() => null);
    if (passes) {
      setGuestPlates(Object.fromEntries(passes.map((pass) => [pass.id, pass.plate_number])));
    }
  }, []);

  const reload = useCallback(async () => {
    const current = ++generation.current;
    try {
      const [page] = await Promise.all([api.gateRequests(PAGE_SIZE, 0), loadGates(), loadGuests()]);
      if (current !== generation.current) {
        return;
      }
      setItems(page);
      setHasMore(page.length === PAGE_SIZE);
      setError(null);
    } catch (loadError) {
      setError(errorMessage(loadError));
    }
  }, [loadGates, loadGuests]);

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
        renderItem={({ item }) => (
          <HistoryRow item={item} gateName={gateLabels[item.gate_id] ?? 'Ворота'} guestPlates={guestPlates} />
        )}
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
            <EmptyState title="Поки порожньо" text="Тут буде видно, коли і які ворота ви відкривали." />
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
    height: StyleSheet.hairlineWidth,
    backgroundColor: colors.border,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.xs,
    paddingVertical: space.md,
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
